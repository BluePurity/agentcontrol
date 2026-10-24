"""Agent / tool registry: discovery upserts and protection config.

Discovery never grants permissions: agents land in ``observed`` status, tools land
unprotected unless an admin (or a protected pattern) says otherwise.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..identity import agent_uid as derive_uid
from ..identity import installation_id as derive_installation
from ..models import Agent, AgentRelationship, AgentTool, Environment, Installation, Project, Tool
from ..schemas.sdk import DiscoverySync
from ..security.principals import SdkPrincipal


async def upsert_installation(session: AsyncSession, p: SdkPrincipal, source_name: str,
                              framework_name: str | None = None, framework_version: str | None = None,
                              sdk_version: str | None = None) -> uuid.UUID:
    inst_id = derive_installation(p.environment_id, source_name)
    now = datetime.now(UTC)
    stmt = pg_insert(Installation).values(
        id=inst_id, organization_id=p.organization_id, project_id=p.project_id, environment_id=p.environment_id,
        source_name=source_name, framework_name=framework_name, framework_version=framework_version,
        sdk_version=sdk_version, last_seen_at=now,
    ).on_conflict_do_update(
        index_elements=[Installation.id],
        set_={"last_seen_at": now, "framework_version": framework_version, "sdk_version": sdk_version},
    )
    await session.execute(stmt)
    return inst_id


async def sync_discovery(session: AsyncSession, p: SdkPrincipal, body: DiscoverySync) -> dict[str, Any]:
    now = datetime.now(UTC)
    inst = await upsert_installation(session, p, body.source_name, body.framework_name,
                                     body.framework_version, body.sdk_version)
    path_to_id: dict[str, uuid.UUID] = {}

    agents = sorted(body.agents, key=lambda a: a.path)
    if agents:
        values = [{
            "organization_id": p.organization_id, "project_id": p.project_id, "environment_id": p.environment_id,
            "installation_id": inst, "agent_uid": derive_uid(p.project_id, p.environment_id, inst, a.path),
            "agent_path": a.path, "display_name": a.name, "framework": body.framework_name,
            "agent_type": a.agent_type, "model": a.model, "first_seen_at": now, "last_seen_at": now,
        } for a in agents]
        stmt = pg_insert(Agent).values(values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_agent_project_uid",
            set_={"last_seen_at": now, "agent_type": stmt.excluded.agent_type, "model": stmt.excluded.model,
                  "display_name": stmt.excluded.display_name},
        ).returning(Agent.id, Agent.agent_path)
        for row in (await session.execute(stmt)).all():
            path_to_id[row.agent_path] = row.id

    # parents referenced but not in this batch
    missing = {a.parent_path for a in agents if a.parent_path and a.parent_path not in path_to_id}
    if missing:
        uids = {derive_uid(p.project_id, p.environment_id, inst, m): m for m in missing}
        res = await session.execute(select(Agent.id, Agent.agent_uid).where(
            Agent.project_id == p.project_id, Agent.agent_uid.in_(list(uids))))
        for row in res.all():
            path_to_id[uids[row.agent_uid]] = row.id

    rels = sorted({(path_to_id[a.parent_path], path_to_id[a.path]) for a in agents
                   if a.parent_path and a.parent_path in path_to_id and a.path in path_to_id})
    if rels:
        stmt = pg_insert(AgentRelationship).values([
            {"organization_id": p.organization_id, "parent_agent_id": parent, "child_agent_id": child,
             "relation_type": "configured_sub_agent", "evidence_source": "static_discovery", "last_seen_at": now}
            for parent, child in rels
        ]).on_conflict_do_update(constraint="uq_rel", set_={"last_seen_at": now})
        await session.execute(stmt)

    tool_names = sorted({t.name for t in body.tools} | {t for a in agents for t in a.tools})
    tool_ids: dict[str, uuid.UUID] = {}
    if tool_names:
        kinds = {t.name: t.kind for t in body.tools}
        stmt = pg_insert(Tool).values([
            {"organization_id": p.organization_id, "project_id": p.project_id, "tool_key": n,
             "display_name": n, "kind": kinds.get(n), "discovered_at": now, "last_seen_at": now} for n in tool_names
        ])
        stmt = stmt.on_conflict_do_update(constraint="uq_tool_project_key",
                                          set_={"last_seen_at": now}).returning(Tool.id, Tool.tool_key)
        tool_ids = {r.tool_key: r.id for r in (await session.execute(stmt)).all()}

    links = sorted({(path_to_id[a.path], tool_ids[t]) for a in agents for t in a.tools
                    if a.path in path_to_id and t in tool_ids})
    if links:
        await session.execute(pg_insert(AgentTool).values(
            [{"agent_id": a, "tool_id": t} for a, t in links]).on_conflict_do_nothing())

    protection = await protection_config(session, p)
    await session.commit()
    return {"installation_id": str(inst), "agents": len(path_to_id), "tools": len(tool_ids),
            "protection": protection}


async def protection_config(session: AsyncSession, p: SdkPrincipal) -> dict[str, Any]:
    tools = await session.execute(select(Tool.tool_key, Tool.action, Tool.resource_arg).where(
        Tool.project_id == p.project_id, Tool.protected.is_(True)))
    proj = await session.get(Project, p.project_id)
    env = await session.get(Environment, p.environment_id)
    return {
        "tools": {r.tool_key: {"action": r.action or r.tool_key, "resource_arg": r.resource_arg} for r in tools},
        "patterns": list(proj.protected_tool_patterns or []) if proj else [],
        "enforcement_mode": env.enforcement_mode if env else "enforce",
        "policy_version": proj.policy_version if proj else 0,
    }


async def record_handoffs(session: AsyncSession, p: SdkPrincipal, pairs: set[tuple[str, str]]) -> None:
    """Upsert runtime handoff relationships (evidence: runtime events, *observed*)."""
    if not pairs:
        return
    uids = sorted({u for pair in pairs for u in pair})
    res = await session.execute(select(Agent.id, Agent.agent_uid).where(
        Agent.project_id == p.project_id, Agent.agent_uid.in_(uids)))
    ids = {r.agent_uid: r.id for r in res.all()}
    now = datetime.now(UTC)
    values = [{"organization_id": p.organization_id, "parent_agent_id": ids[a], "child_agent_id": ids[b],
               "relation_type": "runtime_handoff", "evidence_source": "runtime_event", "last_seen_at": now}
              for a, b in sorted(pairs) if a in ids and b in ids and a != b]
    if values:
        await session.execute(pg_insert(AgentRelationship).values(values).on_conflict_do_update(
            constraint="uq_rel", set_={"last_seen_at": now}))
        await session.commit()
