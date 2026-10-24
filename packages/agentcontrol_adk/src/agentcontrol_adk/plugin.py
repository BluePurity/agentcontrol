"""Google ADK plugin: discovery, tracing and protected-tool enforcement.

Usage::

    from agentcontrol_adk import AgentControlPlugin
    app = App(name="my_app", root_agent=root_agent, plugins=[AgentControlPlugin()])

Configuration comes from ``AGENTCONTROL_API_KEY`` / ``AGENTCONTROL_API_URL``. The API
key is bound to one project + environment, so nothing else is required. Protected
tools, action mappings and enforce/observe mode can be managed from the dashboard;
``protected_tools=[...]`` adds local declarations on top.

All run state is keyed by ADK invocation id and agent node path (never a global
"current agent"), so concurrent runs in one process cannot mix identities or traces.
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from agentcontrol_core import AgentControlClient, ClientOptions, Event, Protect
from agentcontrol_core.ids import monotonic_ms, span_id, trace_id
from agentcontrol_core.policy import DECISION_DENY, DECISION_WOULD_DENY
from agentcontrol_core.redact import hash_id, redact_text, sanitize_label
from google.adk.plugins.base_plugin import BasePlugin

from .discovery import discover_tree

log = logging.getLogger("agentcontrol")

_INSTANCE_SUFFIX = re.compile(r"@\d+$")
_INTERNAL_TOOLS = frozenset({"transfer_to_agent"})
_MAX_TRACKED_RUNS = 10_000

_ADK_VERSION: str | None
try:  # pragma: no cover - trivial
    from google.adk.version import __version__ as _ADK_VERSION
except Exception:  # noqa: BLE001
    _ADK_VERSION = None


@dataclass
class _Span:
    span_id: str
    start_ms: float
    agent_path: str | None = None
    parent_span_id: str | None = None
    tool_name: str | None = None
    action: str | None = None
    blocked: bool = False


@dataclass
class _RunState:
    trace_id: str
    run_span: _Span
    root_run_id: str
    session_id_hash: str | None
    sampled: bool
    agent_spans: dict[str, _Span] = field(default_factory=dict)  # node_path -> span
    model_spans: dict[str, _Span] = field(default_factory=dict)  # node_path -> span
    tool_spans: dict[str, _Span] = field(default_factory=dict)  # function_call_id -> span
    last_agent_path: str | None = None
    status: str = "ok"


class AgentControlPlugin(BasePlugin):
    """Drop-in ADK plugin. Every argument is optional."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_url: str | None = None,
        protected_tools: list[str | Protect] | None = None,
        enforcement_mode: str | None = None,
        capture_content: bool = False,
        sample_rate: float = 1.0,
        policy_timeout_s: float = 0.75,
        name: str = "agentcontrol",
        client: AgentControlClient | None = None,
        **advanced: Any,
    ) -> None:
        super().__init__(name=name)
        self.client = client or AgentControlClient(
            ClientOptions(
                api_key=api_key,
                api_url=api_url,
                protected_tools=protected_tools,
                enforcement_mode=enforcement_mode,
                capture_content=capture_content,
                sample_rate=sample_rate,
                policy_timeout_s=policy_timeout_s,
                **advanced,
            ),
            framework_name="google_adk",
            framework_version=_ADK_VERSION,
        )
        self._runs: OrderedDict[str, _RunState] = OrderedDict()
        self._paths_by_name: dict[str, str] = {}
        self._parent_by_path: dict[str, str | None] = {}
        self._discovered = False
        self._discovery_task_lock: asyncio.Lock | None = None
        if self.client.active:
            atexit.register(self.client.close, 2.0)

    # ------------------------------------------------------------------ helpers ------
    @property
    def _on(self) -> bool:
        return self.client.active

    def _run(self, invocation_id: str | None) -> _RunState | None:
        return self._runs.get(invocation_id or "")

    def _agent_path_for(self, agent_name: str | None, node_path: str | None = None) -> str:
        if agent_name and agent_name in self._paths_by_name:
            return self._paths_by_name[agent_name]
        if node_path:
            return "/".join(_INSTANCE_SUFFIX.sub("", seg) for seg in node_path.split("/") if seg)
        return sanitize_label(agent_name or "unknown")

    def _emit(self, run: _RunState | None, event: Event) -> None:
        if run is not None:
            event.trace_id = event.trace_id or run.trace_id
            event.root_run_id = event.root_run_id or run.root_run_id
            event.session_id_hash = event.session_id_hash or run.session_id_hash
        self.client.emit(event, sampled=run.sampled if run else True)

    @staticmethod
    def _node_path(ctx: Any) -> str | None:
        try:
            value = ctx.node_path
        except Exception:  # noqa: BLE001
            return None
        return str(value) if value else None

    def _agent_span(self, run: _RunState, node_path: str | None, agent_path: str) -> _Span | None:
        if node_path:
            path = node_path
            while path:
                if path in run.agent_spans:
                    return run.agent_spans[path]
                path = path.rpartition("/")[0]
        for span in reversed(list(run.agent_spans.values())):
            if span.agent_path == agent_path:
                return span
        return None

    # --------------------------------------------------------------- discovery -------
    async def _ensure_discovery(self, root_agent: Any, app_name: str | None) -> None:
        if self._discovered or not self._on:
            return
        if self._discovery_task_lock is None:
            self._discovery_task_lock = asyncio.Lock()
        async with self._discovery_task_lock:
            if self._discovered:
                return
            if app_name:
                self.client.source_name = sanitize_label(app_name, 64)
            agents, tools = discover_tree(root_agent)
            for a in agents:
                self._paths_by_name.setdefault(a["name"], a["path"])
                self._parent_by_path[a["path"]] = a.get("parent_path")
            ok = await self.client.sync_discovery(agents=agents, tools=tools)
            if ok:
                self._discovered = True
                for a in agents:
                    self.client.emit(
                        Event(
                            event_type="agent_discovered",
                            agent_path=a["path"],
                            parent_agent_path=a.get("parent_path"),
                            status="observed",
                            attributes={
                                "agent_type": a["agent_type"],
                                "tool_count": len(a["tools"]),
                            },
                        )
                    )

    async def _ensure_agent_registered(self, agent_path: str, agent_name: str) -> None:
        if self.client.is_agent_known(agent_path):
            return
        parent = self._parent_by_path.get(agent_path)
        await self.client.sync_discovery(
            agents=[
                {
                    "path": agent_path,
                    "name": agent_name,
                    "parent_path": parent,
                    "agent_type": "runtime",
                    "tools": [],
                }
            ],
            tools=[],
        )

    # ------------------------------------------------------------------ run ----------
    async def before_run_callback(self, *, invocation_context: Any) -> None:
        if not self._on:
            return None
        try:
            await self._ensure_discovery(
                invocation_context.agent, getattr(invocation_context, "app_name", None)
            )
            inv_id = invocation_context.invocation_id
            session = getattr(invocation_context, "session", None)
            run = _RunState(
                trace_id=trace_id(),
                run_span=_Span(span_id=span_id(), start_ms=monotonic_ms()),
                root_run_id=inv_id,
                session_id_hash=hash_id(session.id, "session") if session is not None else None,
                sampled=self.client.should_sample(),
            )
            self._runs[inv_id] = run
            while len(self._runs) > _MAX_TRACKED_RUNS:
                self._runs.popitem(last=False)
            root_path = self._agent_path_for(getattr(invocation_context.agent, "name", None))
            self._emit(
                run,
                Event(
                    event_type="run_started",
                    agent_path=root_path,
                    span_id=run.run_span.span_id,
                    status="running",
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol before_run failed", exc_info=True)
        return None

    async def after_run_callback(self, *, invocation_context: Any) -> None:
        if self._on:
            self._finish_run(invocation_context.invocation_id, None)
        return None

    async def on_run_error_callback(self, *, invocation_context: Any, error: Exception) -> None:
        if self._on:
            self._finish_run(invocation_context.invocation_id, error)
        return None

    def _finish_run(self, invocation_id: str, error: BaseException | None) -> None:
        try:
            run = self._runs.pop(invocation_id, None)
            if run is None:
                return
            now = monotonic_ms()
            # ADK does not call after_agent for an agent that transferred control away;
            # close any spans still open so traces are complete.
            for span in run.agent_spans.values():
                self._emit(
                    run,
                    Event(
                        event_type="agent_finished",
                        agent_path=span.agent_path,
                        span_id=span.span_id,
                        parent_span_id=span.parent_span_id,
                        duration_ms=round(now - span.start_ms, 3),
                        status="error" if error else "completed",
                        attributes={"closed_by": "run_end"},
                    ),
                )
            if error is not None:
                run.status = "error"
                self._emit(
                    run,
                    Event(
                        event_type="error",
                        span_id=run.run_span.span_id,
                        error_type=type(error).__name__,
                        status="error",
                        attributes={"scope": "run"},
                    ),
                )
            self._emit(
                run,
                Event(
                    event_type="run_finished",
                    span_id=run.run_span.span_id,
                    duration_ms=round(now - run.run_span.start_ms, 3),
                    status=run.status,
                ),
            )
            self.client.flush(0)  # nudge the sender; never block the run
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol finish_run failed", exc_info=True)

    async def on_event_callback(self, *, invocation_context: Any, event: Any) -> None:
        if not self._on:
            return None
        try:
            target = getattr(getattr(event, "actions", None), "transfer_to_agent", None)
            if target:
                run = self._run(invocation_context.invocation_id)
                src = self._agent_path_for(getattr(event, "author", None))
                self._emit(
                    run,
                    Event(
                        event_type="agent_handoff",
                        agent_path=src,
                        attributes={
                            "to_agent_path": self._agent_path_for(str(target)),
                            "relation": "runtime_transfer",
                        },
                    ),
                )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol on_event failed", exc_info=True)
        return None

    # ------------------------------------------------------------------ agent --------
    async def before_agent_callback(self, *, agent: Any, callback_context: Any) -> None:
        if not self._on:
            return None
        try:
            run = self._run(callback_context.invocation_id)
            if run is None:
                return None
            node_path = self._node_path(callback_context) or agent.name
            agent_path = self._agent_path_for(agent.name, node_path)
            parent_node = node_path.rpartition("/")[0]
            parent_span = run.agent_spans.get(parent_node) if parent_node else None
            span = _Span(
                span_id=span_id(),
                start_ms=monotonic_ms(),
                agent_path=agent_path,
                parent_span_id=(parent_span or run.run_span).span_id,
            )
            run.agent_spans[node_path] = span
            parent_static = self._parent_by_path.get(agent_path)
            self._emit(
                run,
                Event(
                    event_type="agent_started",
                    agent_path=agent_path,
                    parent_agent_path=parent_static,
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    status="running",
                    attributes={"via_agent_path": run.last_agent_path}
                    if run.last_agent_path
                    else {},
                ),
            )
            run.last_agent_path = agent_path
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol before_agent failed", exc_info=True)
        return None

    async def after_agent_callback(self, *, agent: Any, callback_context: Any) -> None:
        if self._on:
            self._end_agent(agent, callback_context, None)
        return None

    async def on_agent_error_callback(
        self, *, agent: Any, callback_context: Any, error: Exception
    ) -> None:
        if self._on:
            self._end_agent(agent, callback_context, error)
        return None

    def _end_agent(self, agent: Any, ctx: Any, error: BaseException | None) -> None:
        try:
            run = self._run(ctx.invocation_id)
            if run is None:
                return
            node_path = self._node_path(ctx) or agent.name
            span = run.agent_spans.pop(node_path, None)
            if span is None:
                return
            if error is not None:
                run.status = "error"
                self._emit(
                    run,
                    Event(
                        event_type="error",
                        agent_path=span.agent_path,
                        span_id=span.span_id,
                        error_type=type(error).__name__,
                        status="error",
                        attributes={"scope": "agent"},
                    ),
                )
            self._emit(
                run,
                Event(
                    event_type="agent_finished",
                    agent_path=span.agent_path,
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    duration_ms=round(monotonic_ms() - span.start_ms, 3),
                    status="error" if error else "completed",
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol end_agent failed", exc_info=True)

    # ------------------------------------------------------------------ model --------
    async def before_model_callback(self, *, callback_context: Any, llm_request: Any) -> None:
        if not self._on:
            return None
        try:
            run = self._run(callback_context.invocation_id)
            if run is None:
                return None
            node_path = self._node_path(callback_context) or callback_context.agent_name
            agent_path = self._agent_path_for(callback_context.agent_name, node_path)
            parent = self._agent_span(run, node_path, agent_path)
            span = _Span(
                span_id=span_id(),
                start_ms=monotonic_ms(),
                agent_path=agent_path,
                parent_span_id=(parent or run.run_span).span_id,
            )
            run.model_spans[node_path] = span
            self._emit(
                run,
                Event(
                    event_type="model_started",
                    agent_path=agent_path,
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    model_name=_model_name(llm_request),
                    status="running",
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol before_model failed", exc_info=True)
        return None

    async def after_model_callback(self, *, callback_context: Any, llm_response: Any) -> None:
        if not self._on or getattr(llm_response, "partial", False):
            return None
        try:
            run = self._run(callback_context.invocation_id)
            if run is None:
                return None
            node_path = self._node_path(callback_context) or callback_context.agent_name
            span = run.model_spans.pop(node_path, None)
            if span is None:
                return None
            usage = getattr(llm_response, "usage_metadata", None)
            attrs: dict[str, Any] = {}
            finish = getattr(llm_response, "finish_reason", None)
            if finish is not None:
                attrs["finish_reason"] = str(getattr(finish, "value", finish))[:64]
            if usage is not None and getattr(usage, "cached_content_token_count", None):
                attrs["cached_tokens"] = int(usage.cached_content_token_count)
            if self.client.options.capture_content:
                preview = _content_text(getattr(llm_response, "content", None))
                if preview:
                    attrs["content_preview"] = redact_text(preview, 512)
            error_code = getattr(llm_response, "error_code", None)
            self._emit(
                run,
                Event(
                    event_type="model_finished",
                    agent_path=span.agent_path,
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    duration_ms=round(monotonic_ms() - span.start_ms, 3),
                    model_name=getattr(llm_response, "model_version", None) or None,
                    input_tokens=getattr(usage, "prompt_token_count", None) if usage else None,
                    output_tokens=getattr(usage, "candidates_token_count", None) if usage else None,
                    status="error" if error_code else "ok",
                    error_type=str(error_code)[:64] if error_code else None,
                    attributes=attrs,
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol after_model failed", exc_info=True)
        return None

    async def on_model_error_callback(
        self, *, callback_context: Any, llm_request: Any, error: Exception
    ) -> None:
        if not self._on:
            return None
        try:
            run = self._run(callback_context.invocation_id)
            if run is None:
                return None
            node_path = self._node_path(callback_context) or callback_context.agent_name
            span = run.model_spans.pop(node_path, None)
            agent_path = self._agent_path_for(callback_context.agent_name, node_path)
            self._emit(
                run,
                Event(
                    event_type="error",
                    agent_path=agent_path,
                    span_id=span.span_id if span else None,
                    parent_span_id=span.parent_span_id if span else None,
                    model_name=_model_name(llm_request),
                    error_type=type(error).__name__,
                    status="error",
                    duration_ms=round(monotonic_ms() - span.start_ms, 3) if span else None,
                    attributes={"scope": "model"},
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol model_error failed", exc_info=True)
        return None

    # ------------------------------------------------------------------ tools --------
    async def before_tool_callback(
        self, *, tool: Any, tool_args: dict[str, Any], tool_context: Any
    ) -> dict[str, Any] | None:
        if not self._on:
            return None
        tool_name = sanitize_label(getattr(tool, "name", "unknown"))
        if tool_name in _INTERNAL_TOOLS:
            return None
        run = self._run(tool_context.invocation_id)
        node_path = self._node_path(tool_context) or tool_context.agent_name
        agent_path = self._agent_path_for(tool_context.agent_name, node_path)
        call_id = tool_context.function_call_id or span_id()
        parent = self._agent_span(run, node_path, agent_path) if run else None
        span = _Span(
            span_id=span_id(),
            start_ms=monotonic_ms(),
            agent_path=agent_path,
            parent_span_id=(parent or (run.run_span if run else None) or _Span("", 0)).span_id
            or None,
            tool_name=tool_name,
        )
        if run is not None:
            run.tool_spans[call_id] = span

        protected = None
        try:
            protected = self.client.protected(tool_name)
            self._emit(
                run,
                Event(
                    event_type="tool_requested",
                    agent_path=agent_path,
                    tool_name=tool_name,
                    action=protected.action if protected else None,
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    status="requested",
                    attributes={
                        "tool_type": type(tool).__name__[:64],
                        "protected": protected is not None,
                    },
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol tool_requested failed", exc_info=True)
        if protected is None:
            return None

        # ---- protected path: synchronous, bounded, fail-closed --------------------
        span.action = protected.action
        resource = None
        if (
            protected.resource_arg
            and isinstance(tool_args, dict)
            and protected.resource_arg in tool_args
        ):
            resource = str(tool_args[protected.resource_arg])[:256]
        try:
            await self._ensure_agent_registered(agent_path, tool_context.agent_name)
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol runtime registration failed", exc_info=True)
        decision = await self.client.evaluate(
            agent_path=agent_path,
            tool=protected,
            resource=resource,
            request_id=call_id,
            trace_id=run.trace_id if run else None,
        )
        attrs: dict[str, Any] = {
            "mode": "enforce" if decision.enforced else "observe",
            "policy_latency_ms": round(decision.latency_ms or 0, 3),
        }
        if resource is not None:
            attrs["resource_hash"] = hash_id(resource, "resource")
        if decision.policy_id:
            attrs["policy_id"] = decision.policy_id
        if decision.policy_version is not None:
            attrs["policy_version"] = decision.policy_version
        if decision.decision_id:
            attrs["decision_id"] = decision.decision_id

        if decision.allowed:
            self._emit(
                run,
                Event(
                    event_type="tool_allowed",
                    agent_path=agent_path,
                    tool_name=tool_name,
                    action=protected.action,
                    decision=decision.decision,
                    reason_code=decision.reason_code,
                    status="allowed",
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    attributes=attrs,
                ),
            )
            return None
        if decision.enforced:
            span.blocked = True
            self._emit(
                run,
                Event(
                    event_type="tool_denied",
                    agent_path=agent_path,
                    tool_name=tool_name,
                    action=protected.action,
                    decision=DECISION_DENY,
                    reason_code=decision.reason_code,
                    status="blocked",
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    duration_ms=round(monotonic_ms() - span.start_ms, 3),
                    attributes=attrs,
                ),
            )
            return decision.denial_response(tool_name)
        # observe mode: record that it *would* have been denied; do not block.
        self._emit(
            run,
            Event(
                event_type="tool_denied",
                agent_path=agent_path,
                tool_name=tool_name,
                action=protected.action,
                decision=DECISION_WOULD_DENY,
                reason_code=decision.reason_code,
                status="not_blocked",
                span_id=span.span_id,
                parent_span_id=span.parent_span_id,
                attributes=attrs,
            ),
        )
        return None

    async def after_tool_callback(
        self, *, tool: Any, tool_args: dict[str, Any], tool_context: Any, result: Any
    ) -> None:
        if self._on:
            self._end_tool(tool, tool_context, result, None)
        return None

    async def on_tool_error_callback(
        self, *, tool: Any, tool_args: dict[str, Any], tool_context: Any, error: Exception
    ) -> None:
        if self._on:
            self._end_tool(tool, tool_context, None, error)
        return None

    def _end_tool(self, tool: Any, ctx: Any, result: Any, error: BaseException | None) -> None:
        try:
            tool_name = sanitize_label(getattr(tool, "name", "unknown"))
            if tool_name in _INTERNAL_TOOLS:
                return
            run = self._run(ctx.invocation_id)
            if run is None:
                return
            span = run.tool_spans.pop(ctx.function_call_id or "", None)
            if span is None or span.blocked:
                return  # denial already recorded; handler never ran
            attrs: dict[str, Any] = {}
            status = "ok"
            if error is not None:
                status = "cancelled" if isinstance(error, asyncio.CancelledError) else "error"
            elif isinstance(result, dict) and (
                result.get("error") or result.get("status") == "error"
            ):
                status = "error_result"
            if self.client.options.capture_content and result is not None and error is None:
                attrs["content_preview"] = redact_text(str(result), 512)
            duration = round(monotonic_ms() - span.start_ms, 3)
            if error is not None:
                self._emit(
                    run,
                    Event(
                        event_type="error",
                        agent_path=span.agent_path,
                        tool_name=tool_name,
                        action=span.action,
                        span_id=span.span_id,
                        parent_span_id=span.parent_span_id,
                        error_type=type(error).__name__,
                        status=status,
                        attributes={"scope": "tool"},
                    ),
                )
            self._emit(
                run,
                Event(
                    event_type="tool_finished",
                    agent_path=span.agent_path,
                    tool_name=tool_name,
                    action=span.action,
                    span_id=span.span_id,
                    parent_span_id=span.parent_span_id,
                    duration_ms=duration,
                    status=status,
                    error_type=type(error).__name__ if error else None,
                    attributes=attrs,
                ),
            )
        except Exception:  # noqa: BLE001
            log.debug("agentcontrol end_tool failed", exc_info=True)

    # ------------------------------------------------------------------ lifecycle ----
    async def close(self) -> None:
        await self.client.aclose(timeout_s=3.0)


def _model_name(llm_request: Any) -> str | None:
    model = getattr(llm_request, "model", None)
    return sanitize_label(model, 128) if model else None


def _content_text(content: Any) -> str:
    parts = getattr(content, "parts", None) or []
    return " ".join(p.text for p in parts if getattr(p, "text", None))
