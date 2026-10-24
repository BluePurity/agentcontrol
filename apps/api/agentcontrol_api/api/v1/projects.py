"""Project-scoped dashboard endpoints: settings, environments, keys, registry, security."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...deps import get_session, get_state, project_ctx, project_editor
from ...models import (
    Agent,
    AgentRelationship,
    AgentTool,
    AuditLog,
    Environment,
    Installation,
    Policy,
    PolicyDecision,
    Project,
    SdkCredential,
    SecurityEvent,
    Tool,
    User,
)
from ...schemas.dashboard import (
    AgentPatch,
    EnvironmentCreate,
    EnvironmentPatch,
    KeyCreate,
    ProjectPatch,
    ToolPatch,
)
from ...security.keys import generate_key
from ...security.principals import ProjectContext
from ...services.audit import audit
from ...state import AppState
from .serialize import dump_agent, dump_env, dump_key, dump_policy, dump_project, dump_tool, iso

router = APIRouter(prefix="/v1/projects/{project_id}", tags=["projects"])


async def _env(session: AsyncSession, ctx: ProjectContext, env_id: uuid.UUID) -> Environment:
    env = await session.get(Environment, env_id)
    if env is None or env.project_id != ctx.project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "environment not found")
    return env


# ------------------------------------------------------------------ project ----------
@router.get("")
async def get_project(ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session)) -> dict:
    project = await session.get(Project, ctx.project_id)
    envs = (await session.execute(select(Environment).where(Environment.project_id == ctx.project_id)
                                  .order_by(Environment.created_at))).scalars().all()
    return dump_project(project, list(envs), ctx.role)  # type: ignore[arg-type]


@router.patch("")
async def patch_project(body: ProjectPatch, ctx: ProjectContext = Depends(project_editor),
                        session: AsyncSession = Depends(get_session)) -> dict:
    project = await session.get(Project, ctx.project_id)
    assert project is not None
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(project, k, v)
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action="project.update", target_type="project", target_id=project.id, details=changes)
    await session.commit()
    return await get_project(ctx, session)


@router.get("/onboarding")
async def onboarding(ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session)) -> dict:
    keys = (await session.execute(select(func.count()).select_from(SdkCredential).where(
        SdkCredential.project_id == ctx.project_id, SdkCredential.status == "active"))).scalar_one()
    inst = (await session.execute(select(func.max(Installation.last_seen_at)).where(
        Installation.project_id == ctx.project_id))).scalar_one()
    agents = (await session.execute(select(func.count()).select_from(Agent).where(
        Agent.project_id == ctx.project_id))).scalar_one()
    policies = (await session.execute(select(func.count()).select_from(Policy).where(
        Policy.project_id == ctx.project_id))).scalar_one()
    return {"has_key": keys > 0, "has_agents": agents > 0, "has_policies": policies > 0,
            "last_event_at": iso(inst), "agents": agents}


# ------------------------------------------------------------------ environments -----
@router.get("/environments")
async def list_envs(ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session)) -> list:
    envs = (await session.execute(select(Environment).where(Environment.project_id == ctx.project_id)
                                  .order_by(Environment.created_at))).scalars().all()
    return [dump_env(e) for e in envs]


@router.post("/environments", status_code=status.HTTP_201_CREATED)
async def create_env(body: EnvironmentCreate, ctx: ProjectContext = Depends(project_editor),
                     session: AsyncSession = Depends(get_session)) -> dict:
    env = Environment(organization_id=ctx.organization_id, project_id=ctx.project_id, name=body.name,
                      enforcement_mode=body.enforcement_mode)
    session.add(env)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "environment exists") from None
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action="environment.create", target_type="environment", target_id=env.id, details={"name": body.name})
    await session.commit()
    return dump_env(env)


@router.patch("/environments/{env_id}")
async def patch_env(env_id: uuid.UUID, body: EnvironmentPatch, ctx: ProjectContext = Depends(project_editor),
                    session: AsyncSession = Depends(get_session)) -> dict:
    env = await _env(session, ctx, env_id)
    before = env.enforcement_mode
    env.enforcement_mode = body.enforcement_mode
    project = await session.get(Project, ctx.project_id)
    assert project is not None
    project.policy_version += 1
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action="environment.mode", target_type="environment", target_id=env.id,
          details={"from": before, "to": body.enforcement_mode})
    await session.commit()
    return dump_env(env)


# ------------------------------------------------------------------ keys -------------
@router.get("/keys")
async def list_keys(ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session)) -> list:
    rows = (await session.execute(select(SdkCredential, Environment.name)
                                  .join(Environment, Environment.id == SdkCredential.environment_id)
                                  .where(SdkCredential.project_id == ctx.project_id)
                                  .order_by(SdkCredential.created_at.desc()))).all()
    return [dump_key(k, n) for k, n in rows]


@router.post("/keys", status_code=status.HTTP_201_CREATED)
async def create_key(body: KeyCreate, ctx: ProjectContext = Depends(project_editor),
                     state: AppState = Depends(get_state), session: AsyncSession = Depends(get_session)) -> dict:
    env = await _env(session, ctx, body.environment_id)
    gen = generate_key(state.settings.key_pepper)
    cred = SdkCredential(
        organization_id=ctx.organization_id, project_id=ctx.project_id, environment_id=env.id, name=body.name,
        key_prefix=gen.prefix, key_hash=gen.hash, scopes=sorted(set(body.scopes)), created_by=ctx.user.id,
        expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None,
    )
    session.add(cred)
    await session.flush()
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action="key.create", target_type="sdk_key", target_id=cred.id,
          details={"prefix": gen.prefix, "environment": env.name, "scopes": cred.scopes})
    await session.commit()
    out = dump_key(cred, env.name)
    out["api_key"] = gen.plaintext  # shown exactly once
    return out


@router.post("/keys/{key_id}/revoke")
async def revoke_key(key_id: uuid.UUID, ctx: ProjectContext = Depends(project_editor),
                     state: AppState = Depends(get_state), session: AsyncSession = Depends(get_session)) -> dict:
    cred = await session.get(SdkCredential, key_id)
    if cred is None or cred.project_id != ctx.project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "key not found")
    if cred.status != "revoked":
        cred.status = "revoked"
        cred.revoked_at = datetime.now(UTC)
        audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
              action="key.revoke", target_type="sdk_key", target_id=cred.id, details={"prefix": cred.key_prefix})
        await session.commit()
    state.key_cache.invalidate(cred.key_prefix)  # other instances converge within KEY_CACHE_TTL_S
    return dump_key(cred)


# ------------------------------------------------------------------ agents -----------
@router.get("/agents")
async def list_agents(environment_id: uuid.UUID | None = None, ctx: ProjectContext = Depends(project_ctx),
                      session: AsyncSession = Depends(get_session)) -> dict:
    q = select(Agent).where(Agent.project_id == ctx.project_id, Agent.organization_id == ctx.organization_id)
    if environment_id:
        q = q.where(Agent.environment_id == environment_id)
    agents = (await session.execute(q.order_by(Agent.agent_path))).scalars().all()
    ids = [a.id for a in agents]
    rels = (await session.execute(select(AgentRelationship).where(
        AgentRelationship.child_agent_id.in_(ids)))).scalars().all() if ids else []
    tool_counts = dict((await session.execute(
        select(AgentTool.agent_id, func.count()).where(AgentTool.agent_id.in_(ids)).group_by(AgentTool.agent_id)
    )).all()) if ids else {}
    out = []
    for a in agents:
        d = dump_agent(a)
        d["tool_count"] = tool_counts.get(a.id, 0)
        out.append(d)
    return {"agents": out, "relationships": [
        {"parent_agent_id": str(r.parent_agent_id), "child_agent_id": str(r.child_agent_id),
         "relation_type": r.relation_type, "evidence_source": r.evidence_source,
         "last_seen_at": iso(r.last_seen_at)} for r in rels]}


async def _agent(session: AsyncSession, ctx: ProjectContext, agent_id: uuid.UUID) -> Agent:
    a = await session.get(Agent, agent_id)
    if a is None or a.project_id != ctx.project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "agent not found")
    return a


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: uuid.UUID, ctx: ProjectContext = Depends(project_ctx),
                    session: AsyncSession = Depends(get_session)) -> dict:
    a = await _agent(session, ctx, agent_id)
    rels = (await session.execute(select(AgentRelationship, Agent).join(
        Agent, or_(Agent.id == AgentRelationship.parent_agent_id, Agent.id == AgentRelationship.child_agent_id))
        .where(or_(AgentRelationship.parent_agent_id == a.id, AgentRelationship.child_agent_id == a.id),
               Agent.id != a.id))).all()
    tools = (await session.execute(select(Tool).join(AgentTool, AgentTool.tool_id == Tool.id)
                                   .where(AgentTool.agent_id == a.id).order_by(Tool.tool_key))).scalars().all()
    policies = (await session.execute(select(Policy).where(
        Policy.project_id == ctx.project_id, or_(Policy.agent_id == a.id, Policy.agent_id.is_(None)))
        .order_by(Policy.priority, Policy.created_at))).scalars().all()
    decisions = (await session.execute(select(PolicyDecision).where(
        PolicyDecision.project_id == ctx.project_id, PolicyDecision.agent_id == a.id)
        .order_by(PolicyDecision.created_at.desc()).limit(50))).scalars().all()
    return {
        "agent": dump_agent(a),
        "parents": [{**dump_agent(o), "relation_type": r.relation_type, "evidence_source": r.evidence_source}
                    for r, o in rels if r.child_agent_id == a.id],
        "children": [{**dump_agent(o), "relation_type": r.relation_type, "evidence_source": r.evidence_source}
                     for r, o in rels if r.parent_agent_id == a.id],
        "tools": [dump_tool(t) for t in tools],
        "policies": [dump_policy(p) for p in policies],
        "recent_decisions": [_dump_decision(d) for d in decisions],
    }


@router.patch("/agents/{agent_id}")
async def patch_agent(agent_id: uuid.UUID, body: AgentPatch, ctx: ProjectContext = Depends(project_editor),
                      session: AsyncSession = Depends(get_session)) -> dict:
    a = await _agent(session, ctx, agent_id)
    before = a.status
    a.status = body.status
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action="agent.status", target_type="agent", target_id=a.id, details={"from": before, "to": body.status})
    await session.commit()
    return dump_agent(a)


# ------------------------------------------------------------------ tools ------------
@router.get("/tools")
async def list_tools(ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session)) -> list:
    tools = (await session.execute(select(Tool).where(Tool.project_id == ctx.project_id)
                                   .order_by(Tool.tool_key))).scalars().all()
    usage = dict((await session.execute(select(AgentTool.tool_id, func.count()).where(
        AgentTool.tool_id.in_([t.id for t in tools])).group_by(AgentTool.tool_id))).all()) if tools else {}
    # Tools the SDK protects in app code (Protect(...) / globs) show up as policy decisions.
    in_sdk = set((await session.execute(select(PolicyDecision.tool_key).distinct().where(
        PolicyDecision.project_id == ctx.project_id,
        PolicyDecision.created_at >= datetime.now(UTC) - timedelta(days=30)))).scalars())
    return [{**dump_tool(t), "agent_count": usage.get(t.id, 0), "protected_in_sdk": t.tool_key in in_sdk}
            for t in tools]


@router.patch("/tools/{tool_id}")
async def patch_tool(tool_id: uuid.UUID, body: ToolPatch, ctx: ProjectContext = Depends(project_editor),
                     session: AsyncSession = Depends(get_session)) -> dict:
    t = await session.get(Tool, tool_id)
    if t is None or t.project_id != ctx.project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "tool not found")
    changes = body.model_dump(exclude_none=True, exclude={"clear_resource_arg"})
    for k, v in changes.items():
        setattr(t, k, v)
    if body.clear_resource_arg:
        t.resource_arg = None
    project = await session.get(Project, ctx.project_id)
    assert project is not None
    project.policy_version += 1
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action="tool.update", target_type="tool", target_id=t.id, details=changes)
    await session.commit()
    return dump_tool(t)


# ------------------------------------------------------------------ security ---------
def _dump_decision(d: PolicyDecision) -> dict:
    return {"id": str(d.id), "request_id": d.request_id, "agent_id": str(d.agent_id) if d.agent_id else None,
            "agent_uid": d.agent_uid, "agent_path": d.agent_path, "tool_key": d.tool_key, "action": d.action,
            "resource_key_hash": d.resource_key_hash, "decision": d.decision, "reason_code": d.reason_code,
            "policy_id": str(d.policy_id) if d.policy_id else None, "policy_version": d.policy_version,
            "mode": d.mode, "enforced": d.mode == "enforce", "trace_id": d.trace_id,
            "environment_id": str(d.environment_id), "created_at": iso(d.created_at)}


@router.get("/decisions")
async def list_decisions(
    decision: str | None = Query(default=None, pattern="^(ALLOW|DENY)$"),
    mode: str | None = Query(default=None, pattern="^(enforce|observe)$"),
    environment_id: uuid.UUID | None = None,
    before: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session),
) -> dict:
    q = select(PolicyDecision).where(PolicyDecision.project_id == ctx.project_id,
                                     PolicyDecision.organization_id == ctx.organization_id)
    if decision:
        q = q.where(PolicyDecision.decision == decision)
    if mode:  # observe-mode DENY == "would deny"
        q = q.where(PolicyDecision.mode == mode)
    if environment_id:
        q = q.where(PolicyDecision.environment_id == environment_id)
    if before:
        q = q.where(PolicyDecision.created_at < before)
    rows = (await session.execute(q.order_by(PolicyDecision.created_at.desc()).limit(limit + 1))).scalars().all()
    items = [_dump_decision(d) for d in rows[:limit]]
    return {"items": items, "next_before": items[-1]["created_at"] if len(rows) > limit else None}


@router.get("/security-events")
async def list_security_events(limit: int = Query(default=100, ge=1, le=500),
                               ctx: ProjectContext = Depends(project_ctx),
                               session: AsyncSession = Depends(get_session)) -> list:
    rows = (await session.execute(select(SecurityEvent).where(SecurityEvent.project_id == ctx.project_id,
                                                              SecurityEvent.organization_id == ctx.organization_id)
                                  .order_by(SecurityEvent.created_at.desc()).limit(limit))).scalars().all()
    return [{"id": str(r.id), "kind": r.kind, "key_prefix": f"ac_{r.key_prefix}_…" if r.key_prefix else None,
             "details": r.details, "created_at": iso(r.created_at)} for r in rows]


@router.get("/audit-log")
async def list_audit(limit: int = Query(default=100, ge=1, le=500), ctx: ProjectContext = Depends(project_ctx),
                     session: AsyncSession = Depends(get_session)) -> list:
    rows = (await session.execute(select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.actor_user_id)
                                  .where(AuditLog.organization_id == ctx.organization_id,
                                         AuditLog.project_id == ctx.project_id)
                                  .order_by(AuditLog.created_at.desc()).limit(limit))).all()
    return [{"id": str(r.id), "action": r.action, "target_type": r.target_type, "target_id": r.target_id,
             "actor": email, "details": r.details, "created_at": iso(r.created_at)} for r, email in rows]
