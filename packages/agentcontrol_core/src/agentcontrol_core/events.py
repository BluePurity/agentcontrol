"""Versioned event envelope (schema_version=1). See docs/event-schema.md."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .ids import utc_now_iso, uuid7
from .version import SCHEMA_VERSION, SDK_VERSION

EVENT_TYPES = frozenset(
    {
        "agent_discovered",
        "run_started",
        "run_finished",
        "agent_started",
        "agent_finished",
        "agent_handoff",
        "model_started",
        "model_finished",
        "tool_requested",
        "tool_allowed",
        "tool_denied",
        "tool_finished",
        "error",
        "sdk_health",
    }
)

# Event types that are never sampled out.
ALWAYS_KEEP = frozenset({"agent_discovered", "tool_denied", "error", "sdk_health"})


@dataclass(slots=True)
class Event:
    event_type: str
    agent_path: str | None = None
    parent_agent_path: str | None = None
    root_run_id: str | None = None
    session_id_hash: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    tool_name: str | None = None
    action: str | None = None
    decision: str | None = None
    reason_code: str | None = None
    status: str | None = None
    model_name: str | None = None
    duration_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error_type: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=uuid7)
    event_timestamp: str = field(default_factory=utc_now_iso)

    def to_wire(
        self, *, framework_name: str, framework_version: str | None, source_name: str
    ) -> dict[str, Any]:
        if self.event_type not in EVENT_TYPES:
            raise ValueError(f"unknown event_type {self.event_type!r}")
        body: dict[str, Any] = {
            "event_id": self.event_id,
            "schema_version": SCHEMA_VERSION,
            "event_timestamp": self.event_timestamp,
            "source_type": "internal_sdk",
            "source_name": source_name,
            "framework_name": framework_name,
            "framework_version": framework_version,
            "sdk_version": SDK_VERSION,
        }
        for key in (
            "event_type",
            "agent_path",
            "parent_agent_path",
            "root_run_id",
            "session_id_hash",
            "trace_id",
            "span_id",
            "parent_span_id",
            "tool_name",
            "action",
            "decision",
            "reason_code",
            "status",
            "model_name",
            "duration_ms",
            "input_tokens",
            "output_tokens",
            "error_type",
        ):
            value = getattr(self, key)
            if value is not None:
                body[key] = value
        if self.attributes:
            body["attributes"] = self.attributes
        return body
