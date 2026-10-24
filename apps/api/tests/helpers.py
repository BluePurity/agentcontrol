from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from agentcontrol_core.events import Event


def wire(event_type: str = "tool_requested", *, source_name: str = "app", ts: datetime | None = None,
         **kw: Any) -> dict[str, Any]:
    ev = Event(event_type=event_type, **kw)
    if ts is not None:
        ev.event_timestamp = ts.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return ev.to_wire(framework_name="google_adk", framework_version="2.13.0", source_name=source_name)


def ago(**kw: float) -> datetime:
    return datetime.now(UTC) - timedelta(**kw)


async def discover(client, tenant, agents: list[dict], tools: list[dict] | None = None, source: str = "app"):
    r = await client.post("/v1/discovery/sync", headers=tenant.sdk, json={
        "source_name": source, "framework_name": "google_adk", "agents": agents, "tools": tools or []})
    assert r.status_code == 200, r.text
    return r.json()


DEMO_AGENTS = [
    {"path": "root", "name": "root", "agent_type": "LlmAgent", "tools": []},
    {"path": "root/invoice_agent", "name": "invoice_agent", "parent_path": "root",
     "tools": ["read_invoice", "execute_payment"]},
    {"path": "root/audit_agent", "name": "audit_agent", "parent_path": "root", "tools": ["read_audit_log"]},
]


async def agent_ids(client, tenant) -> dict[str, str]:
    r = await client.get(f"/v1/projects/{tenant.project_id}/agents", headers=tenant.headers)
    return {a["display_name"]: a["id"] for a in r.json()["agents"]}


async def evaluate(client, tenant, agent_path: str, action: str, resource: str | None = None,
                   tool: str | None = None, source: str = "app"):
    return await client.post("/v1/policy/evaluate", headers=tenant.sdk, json={
        "request_id": "r1", "source_name": source, "agent_path": agent_path, "tool_name": tool or action,
        "action": action, "resource": resource})
