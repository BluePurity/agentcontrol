"""Protected-tool configuration and decision types.

A tool is *protected* when it matches a local ``Protect`` entry (exact name or glob,
e.g. ``"payment_*"``) or the server-side tool registry marks it protected. Only
protected tools trigger a synchronous policy call; everything else is observed only.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from typing import Any

DECISION_ALLOW = "ALLOW"
DECISION_DENY = "DENY"
DECISION_WOULD_DENY = "WOULD_DENY"


@dataclass(frozen=True, slots=True)
class Protect:
    """Declare a protected tool.

    tool:      tool name or glob (``"execute_payment"``, ``"payment_*"``)
    action:    stable action name used in policies (default: the tool name)
    resource:  name of the tool argument holding the resource id (e.g. ``"invoice_id"``)
    """

    tool: str
    action: str | None = None
    resource: str | None = None

    @property
    def is_pattern(self) -> bool:
        return any(c in self.tool for c in "*?[")


@dataclass(frozen=True, slots=True)
class ProtectedTool:
    tool_name: str
    action: str
    resource_arg: str | None


@dataclass
class ProtectionConfig:
    local: list[Protect] = field(default_factory=list)
    remote: dict[str, dict[str, Any]] = field(
        default_factory=dict
    )  # tool -> {action, resource_arg}
    remote_patterns: list[str] = field(default_factory=list)
    remote_mode: str | None = None  # "enforce" | "observe" from server
    remote_loaded: bool = False

    @classmethod
    def from_user(cls, items: list[str | Protect] | None) -> ProtectionConfig:
        local = [p if isinstance(p, Protect) else Protect(tool=str(p)) for p in (items or [])]
        return cls(local=local)

    def update_remote(self, payload: dict[str, Any]) -> None:
        tools = payload.get("tools") or {}
        self.remote = {str(k): dict(v or {}) for k, v in tools.items()}
        self.remote_patterns = [str(p) for p in payload.get("patterns") or []]
        mode = payload.get("enforcement_mode")
        self.remote_mode = mode if mode in ("enforce", "observe") else None
        self.remote_loaded = True

    def match(self, tool_name: str) -> ProtectedTool | None:
        # Exact local declarations win, then local patterns, then server registry.
        for p in self.local:
            if not p.is_pattern and p.tool == tool_name:
                return self._merge(tool_name, p.action, p.resource)
        for p in self.local:
            if p.is_pattern and fnmatch.fnmatchcase(tool_name, p.tool):
                return self._merge(tool_name, p.action, p.resource)
        if tool_name in self.remote:
            r = self.remote[tool_name]
            return ProtectedTool(tool_name, r.get("action") or tool_name, r.get("resource_arg"))
        for pat in self.remote_patterns:
            if fnmatch.fnmatchcase(tool_name, pat):
                return ProtectedTool(tool_name, tool_name, None)
        return None

    def _merge(self, tool_name: str, action: str | None, resource: str | None) -> ProtectedTool:
        r = self.remote.get(tool_name, {})
        return ProtectedTool(
            tool_name,
            action or r.get("action") or tool_name,
            resource or r.get("resource_arg"),
        )


@dataclass(frozen=True, slots=True)
class Decision:
    decision: str  # ALLOW | DENY
    reason_code: str
    reason: str
    enforced: bool
    decision_id: str | None = None
    policy_id: str | None = None
    policy_version: int | None = None
    latency_ms: float | None = None

    @property
    def allowed(self) -> bool:
        return self.decision == DECISION_ALLOW

    def denial_response(self, tool_name: str) -> dict[str, Any]:
        """Structured response returned to the agent in place of the tool result."""
        return {
            "status": "denied",
            "error": "permission_denied",
            "tool": tool_name,
            "reason_code": self.reason_code,
            "message": f"AgentControl blocked this action: {self.reason}",
            "decision_id": self.decision_id,
        }
