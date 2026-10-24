"""Server-side event contract (schema_version 1). Strict: unknown fields are rejected."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from agentcontrol_core.events import EVENT_TYPES
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Label = Annotated[str, StringConstraints(max_length=128, pattern=r"^[A-Za-z0-9_.\-:/ ]+$")]
Path = Annotated[str, StringConstraints(max_length=512, pattern=r"^[A-Za-z0-9_.\-:/ ]+$")]
Ident = Annotated[str, StringConstraints(max_length=128, pattern=r"^[A-Za-z0-9_.\-:]+$")]
Short = Annotated[str, StringConstraints(max_length=64)]

EventType = Literal[tuple(sorted(EVENT_TYPES))]  # type: ignore[valid-type]

# Tenant fields a client might send; always discarded and replaced server-side.
SERVER_OWNED_FIELDS = frozenset(
    {"organization_id", "project_id", "environment_id", "installation_id", "ingested_at",
     "agent_uid", "parent_agent_uid", "estimated_cost_usd"}
)


class IngestEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_id: Annotated[str, StringConstraints(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9\-]+$")]
    schema_version: Literal[1]
    event_timestamp: datetime
    source_type: Literal["internal_sdk"]
    source_name: Label = "default"
    framework_name: Annotated[str, StringConstraints(max_length=40)] | None = None
    framework_version: Annotated[str, StringConstraints(max_length=40)] | None = None
    sdk_version: Annotated[str, StringConstraints(max_length=40)] | None = None
    event_type: EventType
    agent_path: Path | None = None
    parent_agent_path: Path | None = None
    root_run_id: Ident | None = None
    session_id_hash: Short | None = None
    trace_id: Short | None = None
    span_id: Short | None = None
    parent_span_id: Short | None = None
    tool_name: Label | None = None
    action: Label | None = None
    decision: Literal["ALLOW", "DENY", "WOULD_DENY"] | None = None
    reason_code: Annotated[str, StringConstraints(max_length=48, pattern=r"^[A-Z0-9_]+$")] | None = None
    status: Annotated[str, StringConstraints(max_length=32, pattern=r"^[a-z_]+$")] | None = None
    model_name: Label | None = None
    duration_ms: Annotated[float, Field(ge=0, le=86_400_000)] | None = None
    input_tokens: Annotated[int, Field(ge=0, le=1_000_000_000)] | None = None
    output_tokens: Annotated[int, Field(ge=0, le=1_000_000_000)] | None = None
    error_type: Label | None = None
    attributes: dict[str, Any] = Field(default_factory=dict, max_length=32)


class EventBatch(BaseModel):
    events: list[dict[str, Any]] = Field(min_length=1)


class RejectedEvent(BaseModel):
    index: int
    event_id: str | None = None
    code: str
    detail: str | None = None


class IngestResult(BaseModel):
    accepted: int
    rejected: int
    errors: list[RejectedEvent] = Field(default_factory=list)
