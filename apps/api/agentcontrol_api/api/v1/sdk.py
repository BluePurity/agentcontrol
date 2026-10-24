"""SDK-facing endpoints. Authenticated by project keys; tenant ids come from the key only."""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...analytics.rows import build_rows
from ...deps import get_session, get_state, sdk_principal
from ...identity import agent_uid as derive_uid
from ...identity import installation_id as derive_installation
from ...models import Agent, Environment, Installation, Policy, PolicyDecision, Project
from ...schemas.events import IngestResult
from ...schemas.sdk import DiscoverySync, EvaluateRequest, EvaluateResponse
from ...security.keys import SCOPE_INGEST, SCOPE_POLICY
from ...security.principals import SdkPrincipal
from ...services import registry
from ...services.audit import security_event
from ...services.policy_engine import Rule, evaluate
from ...state import AppState

router = APIRouter(prefix="/v1", tags=["sdk"])
log = logging.getLogger(__name__)

_PROJECT_FLAGS: dict[uuid.UUID, tuple[float, bool]] = {}


async def _allow_content(session: AsyncSession, project_id: uuid.UUID) -> bool:
    hit = _PROJECT_FLAGS.get(project_id)
    if hit and time.monotonic() - hit[0] < 30:
        return hit[1]
    value = bool((await session.execute(select(Project.allow_content_capture)
                                         .where(Project.id == project_id))).scalar_one_or_none())
    _PROJECT_FLAGS[project_id] = (time.monotonic(), value)
    return value


@router.post("/events/batch", response_model=IngestResult, status_code=status.HTTP_202_ACCEPTED)
async def ingest_events(
    request: Request,
    principal: SdkPrincipal = Depends(sdk_principal(SCOPE_INGEST)),
    state: AppState = Depends(get_state),
    session: AsyncSession = Depends(get_session),
) -> JSONResponse:
    raw = await request.body()
    if len(raw) > state.settings.max_request_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "batch too large")
    try:
        body = json.loads(raw)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body must be JSON") from None
    events = body.get("events") if isinstance(body, dict) else None
    if not isinstance(events, list) or not events:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body must be {\"events\": [...]} with at least one event")
    if len(events) > state.settings.max_events_per_batch:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            f"max {state.settings.max_events_per_batch} events per batch")

    rows, rejected = build_rows(events, principal, state.settings,
                                allow_content=await _allow_content(session, principal.project_id))
    if rows:
        try:
            await state.bus.publish(rows, organization_id=str(principal.organization_id),
                                    project_id=str(principal.project_id))
        except Exception:
            log.exception("event publish failed")
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "event pipeline unavailable",
                                headers={"Retry-After": "2"}) from None
        await _post_ingest(state, session, principal, rows)

    result = IngestResult(accepted=len(rows), rejected=len(rejected), errors=rejected[:50])
    code = status.HTTP_202_ACCEPTED if rows else status.HTTP_422_UNPROCESSABLE_ENTITY
    return JSONResponse(result.model_dump(), status_code=code)


async def _post_ingest(state: AppState, session: AsyncSession, p: SdkPrincipal, rows: list[dict]) -> None:
    """Cheap, throttled registry side effects: installation heartbeat + runtime handoffs."""
    try:
        insts = {r["installation_id"] for r in rows}
        for inst in insts:
            if state.key_cache.should_touch(f"inst:{inst}", 30):
                await session.execute(update(Installation).where(Installation.id == uuid.UUID(inst))
                                      .values(last_seen_at=datetime.now(UTC)))
        pairs: set[tuple[str, str]] = set()
        for r in rows:
            if r["event_type"] != "agent_handoff" or not r.get("agent_uid"):
                continue
            to_path = (r.get("attributes_json") or {}).get("to_agent_path")
            if not to_path:
                continue
            to_uid = derive_uid(p.project_id, p.environment_id, r["installation_id"], to_path)
            key = (str(p.project_id), r["agent_uid"], to_uid)
            if key not in state.handoffs_seen:
                pairs.add((r["agent_uid"], to_uid))
                state.handoffs_seen.add(key)
                if len(state.handoffs_seen) > 100_000:
                    state.handoffs_seen.clear()
        await session.commit()
        await registry.record_handoffs(session, p, pairs)
    except Exception:  # registry hints must never fail ingestion
        log.exception("post-ingest registry update failed")
        await session.rollback()


@router.post("/discovery/sync")
async def discovery_sync(
    body: DiscoverySync,
    principal: SdkPrincipal = Depends(sdk_principal(SCOPE_INGEST)),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await registry.sync_discovery(session, principal, body)


@router.get("/sdk/config")
async def sdk_config(
    principal: SdkPrincipal = Depends(sdk_principal(SCOPE_INGEST)),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return {"environment": principal.environment_name,
            "protection": await registry.protection_config(session, principal)}


@router.post("/policy/evaluate", response_model=EvaluateResponse)
async def policy_evaluate(
    body: EvaluateRequest,
    principal: SdkPrincipal = Depends(sdk_principal(SCOPE_POLICY)),
    state: AppState = Depends(get_state),
    session: AsyncSession = Depends(get_session),
) -> EvaluateResponse:
    inst = derive_installation(principal.environment_id, body.source_name)
    uid = derive_uid(principal.project_id, principal.environment_id, inst, body.agent_path)
    agent = (await session.execute(select(Agent.id, Agent.status).where(
        Agent.project_id == principal.project_id, Agent.agent_uid == uid))).one_or_none()
    env_mode = (await session.execute(select(Environment.enforcement_mode).where(
        Environment.id == principal.environment_id))).scalar_one()
    policy_version = (await session.execute(select(Project.policy_version).where(
        Project.id == principal.project_id))).scalar_one()
    rows = (await session.execute(select(Policy).where(
        Policy.project_id == principal.project_id,
        Policy.organization_id == principal.organization_id,
        Policy.enabled.is_(True),
        Policy.action == body.action,
        or_(Policy.environment_id.is_(None), Policy.environment_id == principal.environment_id),
    ))).scalars().all()
    rules = [Rule(id=r.id, agent_id=r.agent_id, action=r.action, tool_key=r.tool_key,
                  resource_pattern=r.resource_pattern, effect=r.effect, priority=r.priority) for r in rows]
    outcome = evaluate(rules, agent_id=agent.id if agent else None, agent_status=agent.status if agent else None,
                       action=body.action, tool_key=body.tool_name, resource=body.resource)
    effective_mode = body.mode or env_mode
    decision_id = uuid.uuid4()
    resource_hash = (hashlib.sha256(f"{principal.project_id}:{body.resource}".encode()).hexdigest()[:32]
                     if body.resource is not None else None)
    session.add(PolicyDecision(
        id=decision_id, organization_id=principal.organization_id, project_id=principal.project_id,
        environment_id=principal.environment_id, request_id=body.request_id,
        agent_id=agent.id if agent else None, agent_uid=uid, agent_path=body.agent_path,
        tool_key=body.tool_name, action=body.action, resource_key_hash=resource_hash,
        decision=outcome.decision, reason_code=outcome.reason_code, policy_id=outcome.policy_id,
        policy_version=policy_version, mode=effective_mode, trace_id=body.trace_id,
    ))
    if outcome.reason_code == "UNKNOWN_AGENT" and state.auth_fail_limiter.allow(f"unknown_agent:{uid}"):
        security_event(session, kind="unknown_agent", organization_id=principal.organization_id,
                       project_id=principal.project_id, key_prefix=principal.key_prefix,
                       details={"agent_path": body.agent_path, "action": body.action})
    await session.commit()
    return EvaluateResponse(
        decision_id=str(decision_id), decision=outcome.decision,  # type: ignore[arg-type]
        reason_code=outcome.reason_code, reason=outcome.reason,
        policy_id=str(outcome.policy_id) if outcome.policy_id else None, policy_version=policy_version,
        mode=env_mode,  # type: ignore[arg-type]
        expires_at=(datetime.now(UTC) + timedelta(seconds=state.settings.policy_decision_ttl_s))
        .isoformat().replace("+00:00", "Z"),
    )
