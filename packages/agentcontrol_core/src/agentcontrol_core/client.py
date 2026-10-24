"""AgentControlClient: framework-neutral facade used by framework integrations."""

from __future__ import annotations

import asyncio
import logging
import os
import random
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import httpx

from .events import ALWAYS_KEEP, Event
from .ids import monotonic_ms
from .policy import (
    DECISION_ALLOW,
    DECISION_DENY,
    Decision,
    Protect,
    ProtectedTool,
    ProtectionConfig,
)
from .transport import EventTransport
from .version import SDK_VERSION

log = logging.getLogger("agentcontrol")

DEFAULT_API_URL = "http://localhost:8000"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class ClientOptions:
    api_key: str | None = None
    api_url: str | None = None
    protected_tools: list[str | Protect] | None = None
    enforcement_mode: str | None = None  # None -> server controlled
    capture_content: bool = False
    sample_rate: float = 1.0
    policy_timeout_s: float = 0.75
    max_queue_size: int = 1000
    max_batch_size: int = 100
    flush_interval_s: float = 1.0
    request_timeout_s: float = 2.0
    enabled: bool | None = None

    def resolved(self) -> ClientOptions:
        o = ClientOptions(**self.__dict__)
        o.api_key = o.api_key or os.environ.get("AGENTCONTROL_API_KEY")
        o.api_url = (o.api_url or os.environ.get("AGENTCONTROL_API_URL") or DEFAULT_API_URL).rstrip(
            "/"
        )
        if o.enforcement_mode is None:
            o.enforcement_mode = os.environ.get("AGENTCONTROL_ENFORCEMENT_MODE") or None
        if o.enforcement_mode not in (None, "enforce", "observe"):
            raise ValueError("enforcement_mode must be 'enforce', 'observe' or None")
        if o.enabled is None:
            o.enabled = _env_bool("AGENTCONTROL_ENABLED", True)
        if not 0.0 <= o.sample_rate <= 1.0:
            raise ValueError("sample_rate must be within [0, 1]")
        return o


class AgentControlClient:
    """Thread-safe, loop-agnostic client.

    * ``emit``     — non-blocking, enqueues an event.
    * ``evaluate`` — async, bounded-time, fail-closed policy decision.
    * ``sync_discovery`` — async, registers agents/tools; returns protection config.
    """

    def __init__(
        self,
        options: ClientOptions | None = None,
        *,
        framework_name: str,
        framework_version: str | None = None,
        transport: EventTransport | None = None,
        async_http: httpx.AsyncClient | None = None,
    ) -> None:
        self.options = (options or ClientOptions()).resolved()
        self.framework_name = framework_name
        self.framework_version = framework_version
        self.source_name = "default"
        self.protection = ProtectionConfig.from_user(self.options.protected_tools)
        self.active = bool(self.options.enabled and self.options.api_key)
        self._async_http = async_http
        self._async_http_loop: asyncio.AbstractEventLoop | None = None
        self._known_agents: set[str] = set()
        self._discovery_lock = threading.Lock()
        self._last_health_emit = 0.0
        if not self.options.enabled:
            log.info("AgentControl disabled via AGENTCONTROL_ENABLED; running uninstrumented")
        elif not self.options.api_key:
            log.warning(
                "AgentControl: no API key (set AGENTCONTROL_API_KEY); telemetry and policy are disabled"
            )
        self._headers = {
            "Authorization": f"Bearer {self.options.api_key or ''}",
            "User-Agent": f"agentcontrol-python/{SDK_VERSION} {framework_name}/{framework_version}",
        }
        self.transport = transport
        if self.active and self.transport is None:
            self.transport = EventTransport(
                endpoint=f"{self.options.api_url}/v1/events/batch",
                headers=self._headers,
                max_queue_size=self.options.max_queue_size,
                max_batch_size=self.options.max_batch_size,
                flush_interval_s=self.options.flush_interval_s,
                request_timeout_s=self.options.request_timeout_s,
                on_batch_sent=self._maybe_emit_health,
            )

    # ---- events ---------------------------------------------------------------------
    def should_sample(self) -> bool:
        return self.options.sample_rate >= 1.0 or random.random() < self.options.sample_rate

    def emit(self, event: Event, *, sampled: bool = True) -> None:
        if not self.active or self.transport is None:
            return
        if not sampled and event.event_type not in ALWAYS_KEEP:
            return
        try:
            wire = event.to_wire(
                framework_name=self.framework_name,
                framework_version=self.framework_version,
                source_name=self.source_name,
            )
        except Exception:  # noqa: BLE001 - never raise into agent code
            log.debug("agentcontrol: failed to serialise event", exc_info=True)
            return
        self.transport.enqueue(wire)

    def _maybe_emit_health(self) -> None:
        if self.transport is None:
            return
        stats = self.transport.stats
        dropped = stats.dropped_queue_full + stats.dropped_send_failed
        now = time.monotonic()
        if dropped and now - self._last_health_emit > 60:
            self._last_health_emit = now
            self.emit(
                Event(
                    event_type="sdk_health",
                    status="degraded",
                    attributes={
                        "dropped_queue_full": stats.dropped_queue_full,
                        "dropped_send_failed": stats.dropped_send_failed,
                        "rejected_by_server": stats.rejected_by_server,
                    },
                )
            )

    # ---- http (async, per-loop client) ----------------------------------------------
    def _http(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._async_http is not None and (self._async_http_loop in (None, loop)):
            self._async_http_loop = loop
            return self._async_http
        self._async_http = httpx.AsyncClient(timeout=self.options.request_timeout_s)
        self._async_http_loop = loop
        return self._async_http

    # ---- discovery ------------------------------------------------------------------
    async def sync_discovery(
        self,
        *,
        agents: Iterable[dict[str, Any]],
        tools: Iterable[dict[str, Any]],
        timeout_s: float = 2.0,
    ) -> bool:
        """Register agents/tools (observed state). Returns True on success."""
        if not self.active:
            return False
        agents, tools = list(agents), list(tools)
        body = {
            "source_name": self.source_name,
            "framework_name": self.framework_name,
            "framework_version": self.framework_version,
            "sdk_version": SDK_VERSION,
            "agents": agents,
            "tools": tools,
        }
        try:
            resp = await asyncio.wait_for(
                self._http().post(
                    f"{self.options.api_url}/v1/discovery/sync", json=body, headers=self._headers
                ),
                timeout_s,
            )
            if resp.status_code != 200:
                log.warning("AgentControl discovery sync failed: HTTP %s", resp.status_code)
                return False
            self.protection.update_remote(resp.json().get("protection") or {})
        except (TimeoutError, httpx.HTTPError, ValueError) as exc:
            log.warning("AgentControl discovery sync failed: %s", type(exc).__name__)
            return False
        with self._discovery_lock:
            self._known_agents.update(a["path"] for a in agents)
        return True

    def is_agent_known(self, path: str) -> bool:
        return path in self._known_agents

    # ---- policy ---------------------------------------------------------------------
    def protected(self, tool_name: str) -> ProtectedTool | None:
        if not self.active:
            return None
        return self.protection.match(tool_name)

    def effective_mode(self) -> str:
        # Local override wins (useful for staged rollout); otherwise server; otherwise
        # fail-closed default "enforce".
        return self.options.enforcement_mode or self.protection.remote_mode or "enforce"

    async def evaluate(
        self,
        *,
        agent_path: str,
        tool: ProtectedTool,
        resource: str | None,
        request_id: str,
        trace_id: str | None,
    ) -> Decision:
        body = {
            "request_id": request_id,
            "source_name": self.source_name,
            "agent_path": agent_path,
            "tool_name": tool.tool_name,
            "action": tool.action,
            "resource": resource,
            "trace_id": trace_id,
            "mode": self.options.enforcement_mode,
        }
        start = monotonic_ms()
        try:
            resp = await asyncio.wait_for(
                self._http().post(
                    f"{self.options.api_url}/v1/policy/evaluate", json=body, headers=self._headers
                ),
                self.options.policy_timeout_s,
            )
            latency = monotonic_ms() - start
            if resp.status_code != 200:
                code = (
                    "POLICY_AUTH_FAILED" if resp.status_code in (401, 403) else "POLICY_UNAVAILABLE"
                )
                return self._fail_closed(
                    code, f"policy service returned HTTP {resp.status_code}", latency
                )
            data = resp.json()
            decision = DECISION_ALLOW if data.get("decision") == DECISION_ALLOW else DECISION_DENY
            server_mode = data.get("mode")
            if server_mode in ("enforce", "observe"):
                self.protection.remote_mode = server_mode
            return Decision(
                decision=decision,
                reason_code=str(data.get("reason_code") or "UNKNOWN"),
                reason=str(data.get("reason") or ""),
                enforced=self.effective_mode() == "enforce",
                decision_id=data.get("decision_id"),
                policy_id=data.get("policy_id"),
                policy_version=data.get("policy_version"),
                latency_ms=latency,
            )
        except TimeoutError:
            return self._fail_closed(
                "POLICY_TIMEOUT", "policy decision timed out", monotonic_ms() - start
            )
        except (httpx.HTTPError, ValueError) as exc:
            return self._fail_closed(
                "POLICY_UNAVAILABLE", type(exc).__name__, monotonic_ms() - start
            )

    def _fail_closed(self, code: str, reason: str, latency: float) -> Decision:
        log.warning("AgentControl policy check failed closed: %s (%s)", code, reason)
        return Decision(
            decision=DECISION_DENY,
            reason_code=code,
            reason="authorization could not be established; protected action blocked",
            enforced=self.effective_mode() == "enforce",
            latency_ms=latency,
        )

    # ---- lifecycle ------------------------------------------------------------------
    def flush(self, timeout_s: float = 5.0) -> bool:
        if self.transport is None:
            return True
        return self.transport.flush(timeout_s)

    async def aclose(self, timeout_s: float = 5.0) -> None:
        if self.transport is not None:
            await asyncio.to_thread(self.transport.close, timeout_s)
        if self._async_http is not None:
            try:
                await self._async_http.aclose()
            except RuntimeError:
                pass

    def close(self, timeout_s: float = 5.0) -> None:
        if self.transport is not None:
            self.transport.close(timeout_s)
