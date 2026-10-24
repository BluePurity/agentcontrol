"""Request dependencies: DB session, dashboard user, SDK principal, project scoping."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Environment, Membership, Project, SdkCredential, User
from .security.identity import IdentityError
from .security.keys import parse_key, verify_secret
from .security.principals import CurrentUser, ProjectContext, SdkPrincipal
from .services.audit import security_event
from .state import AppState

log = logging.getLogger(__name__)

ROLE_RANK = {"viewer": 0, "admin": 1, "owner": 2}


def get_state(request: Request) -> AppState:
    return request.app.state.ac  # type: ignore[no-any-return]


async def get_session(state: AppState = Depends(get_state)) -> AsyncIterator[AsyncSession]:
    async with state.db.sessionmaker() as s:
        yield s


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def _unauthorized(detail: str = "unauthorized") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- dashboard users -----
async def current_user(request: Request, state: AppState = Depends(get_state),
                       session: AsyncSession = Depends(get_session)) -> CurrentUser:
    token = _bearer(request)
    if not token:
        raise _unauthorized()
    try:
        ident = state.verifier.verify(token)
    except IdentityError:
        raise _unauthorized("invalid token") from None
    user = (await session.execute(select(User).where(User.external_subject == ident.subject))).scalar_one_or_none()
    now = datetime.now(UTC)
    if user is None:
        # Link a pre-invited user (created by email) only when the IdP verified the e-mail.
        user = (await session.execute(select(User).where(User.email == ident.email))).scalar_one_or_none()
        if user is not None and (user.external_subject is not None or not ident.email_verified):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "email already bound to another identity")
        if user is None:
            user = User(email=ident.email, display_name=ident.name)
            session.add(user)
        user.external_subject = ident.subject
        user.last_login_at = now
        await session.commit()
    elif user.last_login_at is None or now - user.last_login_at > timedelta(minutes=10):
        user.last_login_at = now
        await session.commit()
    request.state.user_id = str(user.id)
    return CurrentUser(id=user.id, email=user.email)


async def _membership_role(session: AsyncSession, user_id: uuid.UUID, org_id: uuid.UUID) -> str | None:
    return (await session.execute(select(Membership.role).where(
        Membership.user_id == user_id, Membership.organization_id == org_id))).scalar_one_or_none()


async def org_role(org_id: uuid.UUID, user: CurrentUser = Depends(current_user),
                   session: AsyncSession = Depends(get_session)) -> tuple[CurrentUser, str]:
    role = await _membership_role(session, user.id, org_id)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
    return user, role


async def project_ctx(project_id: uuid.UUID, user: CurrentUser = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> ProjectContext:
    row = (await session.execute(
        select(Project.organization_id, Membership.role)
        .join(Membership, Membership.organization_id == Project.organization_id)
        .where(Project.id == project_id, Membership.user_id == user.id)
    )).one_or_none()
    if row is None:  # 404 (not 403) so project ids cannot be probed across tenants
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return ProjectContext(user=user, organization_id=row.organization_id, project_id=project_id, role=row.role)


async def project_editor(ctx: ProjectContext = Depends(project_ctx)) -> ProjectContext:
    if not ctx.can_edit:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "requires owner or admin role")
    return ctx


def require_org_role(min_role: str) -> Callable[..., Awaitable[tuple[CurrentUser, str]]]:
    async def dep(pair: tuple[CurrentUser, str] = Depends(org_role)) -> tuple[CurrentUser, str]:
        if ROLE_RANK[pair[1]] < ROLE_RANK[min_role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires {min_role} role")
        return pair
    return dep


# ---------------------------------------------------------------- SDK principals ------
def sdk_principal(scope: str) -> Callable[..., Awaitable[SdkPrincipal]]:
    async def dep(request: Request, state: AppState = Depends(get_state),
                  session: AsyncSession = Depends(get_session)) -> SdkPrincipal:
        token = _bearer(request)
        parsed = parse_key(token) if token else None
        if parsed is None:
            raise _unauthorized("invalid api key")
        prefix, secret = parsed
        cached = state.key_cache.get(prefix)
        if cached is None:
            row = (await session.execute(
                select(SdkCredential, Environment.name)
                .join(Environment, Environment.id == SdkCredential.environment_id)
                .where(SdkCredential.key_prefix == prefix)
            )).one_or_none()
            if row is None:
                await _auth_failure(state, session, "invalid_key", prefix, None)
                raise _unauthorized("invalid api key")
            cred, env_name = row
            principal = SdkPrincipal(
                key_id=cred.id, key_prefix=prefix, organization_id=cred.organization_id,
                project_id=cred.project_id, environment_id=cred.environment_id, environment_name=env_name,
                scopes=frozenset(cred.scopes), status=cred.status, expires_at=cred.expires_at,
            )
            state.key_cache.put(prefix, principal, cred.key_hash)
            cached = (principal, cred.key_hash)
        principal, key_hash = cached
        if not verify_secret(secret, key_hash, state.settings.key_pepper):
            await _auth_failure(state, session, "invalid_key_secret", prefix, principal)
            raise _unauthorized("invalid api key")
        if principal.status != "active":
            await _auth_failure(state, session, "revoked_key_used", prefix, principal)
            raise _unauthorized("api key revoked")
        if principal.expires_at is not None and principal.expires_at <= datetime.now(UTC):
            await _auth_failure(state, session, "expired_key_used", prefix, principal)
            raise _unauthorized("api key expired")
        if scope not in principal.scopes:
            await _auth_failure(state, session, "scope_denied", prefix, principal, {"scope": scope})
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"api key lacks scope {scope}")
        if not state.limiter.allow(prefix):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "rate limited", headers={"Retry-After": "1"})
        if state.key_cache.should_touch(prefix):
            await session.execute(update(SdkCredential).where(SdkCredential.id == principal.key_id)
                                  .values(last_used_at=datetime.now(UTC)))
            await session.commit()
        request.state.key_prefix = prefix
        return principal
    return dep


async def _auth_failure(state: AppState, session: AsyncSession, kind: str, prefix: str,
                        principal: SdkPrincipal | None, details: dict[str, str] | None = None) -> None:
    log.warning("sdk auth failure kind=%s prefix=%s", kind, prefix)
    if not state.auth_fail_limiter.allow(f"{kind}:{prefix}"):
        return  # don't let an attacker flood the security log
    security_event(session, kind=kind, key_prefix=prefix,
                   organization_id=principal.organization_id if principal else None,
                   project_id=principal.project_id if principal else None, details=details)
    await session.commit()
