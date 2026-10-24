"""Auth bootstrap, organizations, memberships, projects."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...deps import current_user, get_session, get_state, require_org_role
from ...models import Environment, Membership, Organization, Project, User
from ...schemas.dashboard import DevLogin, MemberAdd, MemberUpdate, OrgCreate, ProjectCreate
from ...security.identity import DevIdentityVerifier
from ...security.principals import CurrentUser
from ...services.audit import audit
from ...state import AppState
from .serialize import dump_project

router = APIRouter(prefix="/v1", tags=["organizations"])


@router.post("/auth/dev-login", tags=["auth"])
async def dev_login(body: DevLogin, state: AppState = Depends(get_state)) -> dict:
    """Local/dev only: mint a dashboard token for an e-mail. Disabled with AUTH_MODE=firebase."""
    if state.settings.auth_mode != "dev" or not isinstance(state.verifier, DevIdentityVerifier):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return {"token": state.verifier.mint(str(body.email)), "token_type": "Bearer"}


@router.get("/me", tags=["auth"])
async def me(user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)) -> dict:
    rows = (await session.execute(
        select(Organization.id, Organization.name, Membership.role)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id).order_by(Organization.created_at)
    )).all()
    return {"user": {"id": str(user.id), "email": user.email},
            "organizations": [{"id": str(r.id), "name": r.name, "role": r.role} for r in rows]}


@router.get("/organizations")
async def list_orgs(user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)) -> list:
    return (await me(user, session))["organizations"]


@router.post("/organizations", status_code=status.HTTP_201_CREATED)
async def create_org(body: OrgCreate, user: CurrentUser = Depends(current_user),
                     session: AsyncSession = Depends(get_session)) -> dict:
    count = (await session.execute(select(func.count()).select_from(Membership)
                                   .where(Membership.user_id == user.id, Membership.role == "owner"))).scalar_one()
    if count >= 20:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "organization limit reached")
    org = Organization(name=body.name)
    session.add(org)
    await session.flush()
    session.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
    audit(session, organization_id=org.id, actor_user_id=user.id, action="organization.create",
          target_type="organization", target_id=org.id)
    await session.commit()
    return {"id": str(org.id), "name": org.name, "role": "owner"}


@router.get("/organizations/{org_id}/members")
async def list_members(org_id: uuid.UUID, pair: tuple = Depends(require_org_role("viewer")),
                       session: AsyncSession = Depends(get_session)) -> list:
    rows = (await session.execute(
        select(User.id, User.email, User.external_subject, Membership.role, Membership.created_at)
        .join(Membership, Membership.user_id == User.id).where(Membership.organization_id == org_id)
        .order_by(User.email))).all()
    return [{"user_id": str(r.id), "email": r.email, "role": r.role, "pending": r.external_subject is None,
             "added_at": r.created_at.isoformat()} for r in rows]


@router.post("/organizations/{org_id}/members", status_code=status.HTTP_201_CREATED)
async def add_member(org_id: uuid.UUID, body: MemberAdd, pair: tuple = Depends(require_org_role("admin")),
                     session: AsyncSession = Depends(get_session)) -> dict:
    actor, actor_role = pair
    if body.role == "owner" and actor_role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only owners can add owners")
    email = str(body.email).lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email)  # pending until first verified sign-in
        session.add(user)
        await session.flush()
    session.add(Membership(user_id=user.id, organization_id=org_id, role=body.role))
    audit(session, organization_id=org_id, actor_user_id=actor.id, action="member.add", target_type="user",
          target_id=user.id, details={"role": body.role})
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "already a member") from None
    return {"user_id": str(user.id), "email": email, "role": body.role}


@router.patch("/organizations/{org_id}/members/{user_id}")
async def update_member(org_id: uuid.UUID, user_id: uuid.UUID, body: MemberUpdate,
                        pair: tuple = Depends(require_org_role("owner")),
                        session: AsyncSession = Depends(get_session)) -> dict:
    m = await session.get(Membership, (user_id, org_id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    if m.role == "owner" and body.role != "owner":
        await _ensure_another_owner(session, org_id, user_id)
    m.role = body.role
    audit(session, organization_id=org_id, actor_user_id=pair[0].id, action="member.update", target_type="user",
          target_id=user_id, details={"role": body.role})
    await session.commit()
    return {"user_id": str(user_id), "role": body.role}


@router.delete("/organizations/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(org_id: uuid.UUID, user_id: uuid.UUID, pair: tuple = Depends(require_org_role("admin")),
                        session: AsyncSession = Depends(get_session)) -> None:
    m = await session.get(Membership, (user_id, org_id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    if m.role == "owner":
        if pair[1] != "owner":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "only owners can remove owners")
        await _ensure_another_owner(session, org_id, user_id)
    await session.delete(m)
    audit(session, organization_id=org_id, actor_user_id=pair[0].id, action="member.remove", target_type="user",
          target_id=user_id)
    await session.commit()


async def _ensure_another_owner(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> None:
    owners = (await session.execute(select(func.count()).select_from(Membership).where(
        Membership.organization_id == org_id, Membership.role == "owner", Membership.user_id != user_id))).scalar_one()
    if owners == 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "organization must keep at least one owner")


@router.get("/organizations/{org_id}/projects")
async def list_projects(org_id: uuid.UUID, pair: tuple = Depends(require_org_role("viewer")),
                        session: AsyncSession = Depends(get_session)) -> list:
    projects = (await session.execute(select(Project).where(Project.organization_id == org_id)
                                      .order_by(Project.created_at))).scalars().all()
    envs = (await session.execute(select(Environment).where(Environment.organization_id == org_id)
                                  .order_by(Environment.created_at))).scalars().all()
    return [dump_project(p, [e for e in envs if e.project_id == p.id], pair[1]) for p in projects]


@router.post("/organizations/{org_id}/projects", status_code=status.HTTP_201_CREATED)
async def create_project(org_id: uuid.UUID, body: ProjectCreate, pair: tuple = Depends(require_org_role("admin")),
                         session: AsyncSession = Depends(get_session)) -> dict:
    project = Project(organization_id=org_id, name=body.name, protected_tool_patterns=[])
    session.add(project)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "project name already exists") from None
    envs = [Environment(organization_id=org_id, project_id=project.id, name=n) for n in dict.fromkeys(body.environments)]
    session.add_all(envs)
    audit(session, organization_id=org_id, project_id=project.id, actor_user_id=pair[0].id,
          action="project.create", target_type="project", target_id=project.id)
    await session.commit()
    return dump_project(project, envs, pair[1])
