"""Validated SDK event -> analytics row (BigQuery ``agent_events_v1`` shape)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from agentcontrol_core.redact import redact_text
from pydantic import ValidationError

from ..config import Settings
from ..identity import agent_uid, installation_id
from ..schemas.events import SERVER_OWNED_FIELDS, IngestEvent, RejectedEvent
from ..security.principals import SdkPrincipal

# Allowlisted metadata keys and their types. Anything else is dropped.
ALLOWED_ATTRIBUTES: dict[str, type | tuple[type, ...]] = {
    "agent_type": str, "tool_count": int, "via_agent_path": str, "to_agent_path": str,
    "relation": str, "closed_by": str, "scope": str, "finish_reason": str, "cached_tokens": int,
    "tool_type": str, "protected": bool, "mode": str, "policy_latency_ms": (int, float),
    "resource_hash": str, "resource_type": str, "policy_id": str, "policy_version": int,
    "decision_id": str, "dropped_queue_full": int, "dropped_send_failed": int,
    "rejected_by_server": int,
}
CONTENT_ATTRIBUTES = {"content_preview": str}


def sanitize_attributes(raw: dict[str, Any], *, allow_content: bool, max_bytes: int) -> dict[str, Any]:
    allowed = {**ALLOWED_ATTRIBUTES, **(CONTENT_ATTRIBUTES if allow_content else {})}
    out: dict[str, Any] = {}
    dropped = 0
    for key, value in raw.items():
        expected = allowed.get(key)
        if expected is None or value is None:
            dropped += 1
            continue
        if expected is int and isinstance(value, bool):
            dropped += 1
            continue
        if not isinstance(value, expected):
            dropped += 1
            continue
        if isinstance(value, str):
            value = redact_text(value, 512 if key in CONTENT_ATTRIBUTES else 256)
        out[key] = value
    if dropped:
        out["attributes_dropped"] = dropped
    if len(json.dumps(out, separators=(",", ":"))) > max_bytes:
        out = {"attributes_truncated": True}
    return out


def estimate_cost(settings: Settings, model: str | None, tin: int | None, tout: int | None) -> Decimal | None:
    if not model or (tin is None and tout is None):
        return None
    price = settings.model_pricing_usd_per_1m.get(model)
    if price is None:
        return None
    cost = (Decimal(tin or 0) * Decimal(str(price[0])) + Decimal(tout or 0) * Decimal(str(price[1]))) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.000000001"))


def build_rows(
    raw_events: list[dict[str, Any]],
    principal: SdkPrincipal,
    settings: Settings,
    *,
    allow_content: bool,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[RejectedEvent]]:
    now = now or datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    rejected: list[RejectedEvent] = []
    oldest = now - timedelta(seconds=settings.clock_skew_past_s)
    newest = now + timedelta(seconds=settings.clock_skew_future_s)
    for idx, raw in enumerate(raw_events):
        if not isinstance(raw, dict):
            rejected.append(RejectedEvent(index=idx, code="not_an_object"))
            continue
        if len(json.dumps(raw, separators=(",", ":"), default=str)) > settings.max_event_bytes:
            rejected.append(RejectedEvent(index=idx, event_id=_safe_id(raw), code="event_too_large"))
            continue
        cleaned = {k: v for k, v in raw.items() if k not in SERVER_OWNED_FIELDS}
        try:
            ev = IngestEvent.model_validate(cleaned)
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(p) for p in first.get("loc", ()))
            rejected.append(RejectedEvent(index=idx, event_id=_safe_id(raw), code="invalid_event",
                                          detail=f"{loc}: {first.get('type')}"[:200]))
            continue
        ts = ev.event_timestamp
        if ts.tzinfo is None:
            rejected.append(RejectedEvent(index=idx, event_id=ev.event_id, code="timestamp_not_utc"))
            continue
        ts = ts.astimezone(UTC)
        if ts < oldest or ts > newest:
            rejected.append(RejectedEvent(index=idx, event_id=ev.event_id, code="timestamp_out_of_range"))
            continue
        inst = installation_id(principal.environment_id, ev.source_name)
        rows.append({
            "event_id": ev.event_id,
            "schema_version": ev.schema_version,
            "event_timestamp": ts,
            "ingested_at": now,
            "organization_id": str(principal.organization_id),
            "project_id": str(principal.project_id),
            "environment_id": str(principal.environment_id),
            "installation_id": str(inst),
            "source_type": ev.source_type,
            "framework_name": ev.framework_name,
            "framework_version": ev.framework_version,
            "sdk_version": ev.sdk_version,
            "agent_uid": agent_uid(principal.project_id, principal.environment_id, inst, ev.agent_path)
            if ev.agent_path else None,
            "parent_agent_uid": agent_uid(principal.project_id, principal.environment_id, inst, ev.parent_agent_path)
            if ev.parent_agent_path else None,
            "root_run_id": ev.root_run_id,
            "session_id_hash": ev.session_id_hash,
            "trace_id": ev.trace_id,
            "span_id": ev.span_id,
            "parent_span_id": ev.parent_span_id,
            "event_type": ev.event_type,
            "tool_name": ev.tool_name,
            "action": ev.action,
            "decision": ev.decision,
            "reason_code": ev.reason_code,
            "status": ev.status,
            "model_name": ev.model_name,
            "duration_ms": ev.duration_ms,
            "input_tokens": ev.input_tokens,
            "output_tokens": ev.output_tokens,
            "estimated_cost_usd": estimate_cost(settings, ev.model_name, ev.input_tokens, ev.output_tokens),
            "error_type": ev.error_type,
            "attributes_json": _with_paths(
                sanitize_attributes(ev.attributes, allow_content=allow_content,
                                    max_bytes=settings.max_attribute_bytes), ev),
        })
    return rows, rejected


def _with_paths(attrs: dict[str, Any], ev: IngestEvent) -> dict[str, Any]:
    # Keep the human-readable path alongside the uid for dashboard display.
    if ev.agent_path:
        attrs["agent_path"] = ev.agent_path
    if ev.source_name:
        attrs["source_name"] = ev.source_name
    return attrs


def _safe_id(raw: dict[str, Any]) -> str | None:
    v = raw.get("event_id")
    return v[:64] if isinstance(v, str) else None


def row_to_json(row: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe form for Pub/Sub transport."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, datetime):
            out[k] = v.astimezone(UTC).isoformat().replace("+00:00", "Z")
        elif isinstance(v, Decimal):
            out[k] = str(v)
        else:
            out[k] = v
    return out


def row_from_json(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for k in ("event_timestamp", "ingested_at"):
        if isinstance(out.get(k), str):
            out[k] = datetime.fromisoformat(out[k].replace("Z", "+00:00"))
    if isinstance(out.get("estimated_cost_usd"), str):
        out["estimated_cost_usd"] = Decimal(out["estimated_cost_usd"])
    return out
