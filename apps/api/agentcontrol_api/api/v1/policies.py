"""Policy CRUD with revisioning. Every change bumps the project policy_version and stores
a snapshot in policy_revisions (author + timestamp)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...deps import get_session, project_ctx, project_editor
from ...models import Agent, Environment, Policy, PolicyRevision, Project, User
from ...schemas.dashboard import PolicyCreate, PolicyPatch
from ...security.principals import ProjectContext
from ...services.audit import audit
from .serialize import dump_policy, iso

router = APIRouter(prefix="/v1/projects/{project_id}/policies", tags=["policies"])


async def _validate_refs(session: AsyncSession, ctx: ProjectContext, env_id: uuid.UUID | None,
                         agent_id: uuid.UUID | None) -> None:
    if env_id is not None:
        env = await session.get(Environment, env_id)
        if env is None or env.project_id != ctx.project_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "environment not in project")
    if agent_id is not None:
        agent = await session.get(Agent, agent_id)
        if agent is None or agent.project_id != ctx.project_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "agent not in project")


async def _record(session: AsyncSession, ctx: ProjectContext, policy: Policy, change: str) -> int:
    project = (await session.execute(select(Project).where(Project.id == ctx.project_id)
                                     .with_for_update())).scalar_one()
    project.policy_version += 1
    session.add(PolicyRevision(organization_id=ctx.organization_id, project_id=ctx.project_id, policy_id=policy.id,
                               version=policy.version, project_policy_version=project.policy_version,
                               change_type=change, snapshot=dump_policy(policy), changed_by=ctx.user.id))
    audit(session, organization_id=ctx.organization_id, project_id=ctx.project_id, actor_user_id=ctx.user.id,
          action=f"policy.{change}", target_type="policy", target_id=policy.id,
          details={"action": policy.action, "effect": policy.effect, "version": policy.version})
    return project.policy_version


@router.get("")
async def list_policies(ctx: ProjectContext = Depends(project_ctx), session: AsyncSession = Depends(get_session)) -> dict:
    rows = (await session.execute(select(Policy).where(Policy.project_id == ctx.project_id,
                                                       Policy.organization_id == ctx.organization_id)
                                  .order_by(Policy.action, Policy.priority, Policy.created_at))).scalars().all()
    version = (await session.execute(select(Project.policy_version).where(Project.id == ctx.project_id))).scalar_one()
    return {"policy_version": version, "policies": [dump_policy(p) for p in rows]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_policy(body: PolicyCreate, ctx: ProjectContext = Depends(project_editor),
                        session: AsyncSession = Depends(get_session)) -> dict:
    await _validate_refs(session, ctx, body.environment_id, body.agent_id)
    policy = Policy(organization_id=ctx.organization_id, project_id=ctx.project_id, created_by=ctx.user.id,
                    updated_by=ctx.user.id, version=1, **body.model_dump())
    session.add(policy)
    await session.flush()
    pv = await _record(session, ctx, policy, "create")
    await session.commit()
    return {**dump_policy(policy), "policy_version": pv}


async def _get(session: AsyncSession, ctx: ProjectContext, policy_id: uuid.UUID) -> Policy:
    p = await session.get(Policy, policy_id)
    if p is None or p.project_id != ctx.project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy not found")
    return p


@router.patch("/{policy_id}")
async def update_policy(policy_id: uuid.UUID, body: PolicyPatch, ctx: ProjectContext = Depends(project_editor),
                        session: AsyncSession = Depends(get_session)) -> dict:
    p = await _get(session, ctx, policy_id)
    if body.expected_version is not None and body.expected_version != p.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "policy changed since it was loaded; reload and retry")
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    await _validate_refs(session, ctx, changes.get("environment_id"), changes.get("agent_id"))
    for k, v in changes.items():
        setattr(p, k, v)
    p.version += 1
    p.updated_by = ctx.user.id
    p.updated_at = datetime.now(UTC)
    pv = await _record(session, ctx, p, "update")
    await session.commit()
    return {**dump_policy(p), "policy_version": pv}


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(policy_id: uuid.UUID, ctx: ProjectContext = Depends(project_editor),
                        session: AsyncSession = Depends(get_session)) -> None:
    p = await _get(session, ctx, policy_id)
    await _record(session, ctx, p, "delete")
    await session.delete(p)
    await session.commit()


@router.get("/{policy_id}/revisions")
async def revisions(policy_id: uuid.UUID, ctx: ProjectContext = Depends(project_ctx),
                    session: AsyncSession = Depends(get_session)) -> list:
    rows = (await session.execute(select(PolicyRevision, User.email).outerjoin(
        User, User.id == PolicyRevision.changed_by).where(
        PolicyRevision.project_id == ctx.project_id, PolicyRevision.policy_id == policy_id)
        .order_by(PolicyRevision.created_at.desc()))).all()
    return [{"version": r.version, "project_policy_version": r.project_policy_version, "change_type": r.change_type,
             "snapshot": r.snapshot, "changed_by": str(r.changed_by) if r.changed_by else None,
             "changed_by_email": email, "created_at": iso(r.created_at)} for r, email in rows]
