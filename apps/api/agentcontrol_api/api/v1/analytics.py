"""Analytics + traces. Time-bounded, tenant-scoped, paginated, dedup'd reads."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...analytics.queries import Scope
from ...analytics.store import decode_cursor, encode_cursor
from ...deps import get_session, get_state, project_ctx
from ...models import (
    Agent,
    Environment,
    Installation,
    Policy,
    PolicyDecision,
    Project,
    SdkCredential,
    SecurityEvent,
    Tool,
)
from ...security.principals import ProjectContext
from ...services.insights import Facts, build_insights, row_health
from ...state import AppState
from .serialize import iso

router = APIRouter(prefix="/v1/projects/{project_id}", tags=["analytics"])

RANGES = {"1h": timedelta(hours=1), "24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}


async def scope_dep(
    range: str | None = Query(default=None, pattern="^(1h|24h|7d|30d)$"),  # noqa: A002
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    environment_id: uuid.UUID | None = None,
    ctx: ProjectContext = Depends(project_ctx),
    state: AppState = Depends(get_state),
    session: AsyncSession = Depends(get_session),
) -> Scope:
    now = datetime.now(UTC)
    end = (to or now).astimezone(UTC) if (to or now).tzinfo else (to or now).replace(tzinfo=UTC)
    if from_ is not None:
        start = from_.astimezone(UTC) if from_.tzinfo else from_.replace(tzinfo=UTC)
    else:
        start = end - RANGES[range or "24h"]
    if start >= end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "from must be before to")
    max_back = timedelta(days=state.settings.max_lookback_days)
    if end - start > max_back or now - start > max_back + timedelta(days=1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"window exceeds max lookback of {state.settings.max_lookback_days} days")
    if environment_id is not None:
        env = await session.get(Environment, environment_id)
        if env is None or env.project_id != ctx.project_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "environment not found")
    return Scope(organization_id=str(ctx.organization_id), project_id=str(ctx.project_id), start=start, end=end,
                 environment_id=str(environment_id) if environment_id else None)


def _window(scope: Scope) -> dict:
    return {"from": iso(scope.start), "to": iso(scope.end), "environment_id": scope.environment_id}


def _n(v: object) -> float:
    return float(v) if v is not None else 0.0


@router.get("/analytics/overview")
async def overview(scope: Scope = Depends(scope_dep), state: AppState = Depends(get_state)) -> dict:
    b = state.store.builder
    totals = (await state.store.fetch(b.overview(scope)))[0]
    lat_rows = await state.store.fetch(b.latency(scope))
    unit = "hour" if scope.end - scope.start <= timedelta(hours=48) else "day"
    series = await state.store.fetch(b.timeseries(scope, unit))
    runs = int(_n(totals.get("runs")))
    for k in ("runs", "failed_runs", "active_agents", "tool_calls", "tool_allowed", "denials", "would_denials",
              "errors", "model_calls", "input_tokens", "output_tokens", "model_calls_without_usage", "events"):
        totals[k] = int(_n(totals.get(k)))
    totals["error_rate"] = round(totals["failed_runs"] / runs, 4) if runs else 0.0
    totals["token_usage_available"] = totals["model_calls"] > totals["model_calls_without_usage"]
    latency = {r["event_type"].removesuffix("_finished"): {"count": int(r["n"]), "p50_ms": r["p50"], "p95_ms": r["p95"]}
               for r in lat_rows}
    return {"window": _window(scope), "bucket": unit, "totals": totals, "latency": latency, "timeseries": series}


@router.get("/analytics/agents")
async def agent_analytics(scope: Scope = Depends(scope_dep), state: AppState = Depends(get_state),
                          session: AsyncSession = Depends(get_session)) -> dict:
    rows = await state.store.fetch(state.store.builder.agents(scope))
    uids = [r["agent_uid"] for r in rows]
    reg = {a.agent_uid: a for a in (await session.execute(select(Agent).where(
        Agent.project_id == uuid.UUID(scope.project_id), Agent.agent_uid.in_(uids)))).scalars()} if uids else {}
    for r in rows:
        a = reg.get(r["agent_uid"])
        r["agent_id"] = str(a.id) if a else None
        r["display_name"] = a.display_name if a else r.get("agent_path")
        r["status"] = a.status if a else "unregistered"
        r["health"] = row_health(r, calls_key="tool_calls")
    return {"window": _window(scope), "agents": rows}


@router.get("/analytics/tools")
async def tool_analytics(scope: Scope = Depends(scope_dep), state: AppState = Depends(get_state)) -> dict:
    rows = await state.store.fetch(state.store.builder.tools(scope))
    for r in rows:
        r["health"] = row_health(r, calls_key="calls")
    return {"window": _window(scope), "tools": rows}


@router.get("/analytics/events")
async def events(
    scope: Scope = Depends(scope_dep),
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    event_type: str | None = Query(default=None, max_length=32),
    agent_uid: str | None = Query(default=None, max_length=64),
    decision: str | None = Query(default=None, pattern="^(ALLOW|DENY|WOULD_DENY)$"),
    trace_id: str | None = Query(default=None, max_length=64),
    tool_name: str | None = Query(default=None, max_length=128),
    state: AppState = Depends(get_state),
) -> dict:
    filters = {k: v for k, v in {"event_type": event_type, "agent_uid": agent_uid, "decision": decision,
                                 "trace_id": trace_id, "tool_name": tool_name}.items() if v}
    try:
        cur = decode_cursor(cursor) if cursor else None
    except Exception:  # noqa: BLE001
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid cursor") from None
    rows = await state.store.fetch(state.store.builder.events(scope, filters=filters, cursor=cur, limit=limit))
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(rows[-1]["event_timestamp"], rows[-1]["event_id"])
    return {"window": _window(scope), "items": rows, "next_cursor": next_cursor}


@router.get("/analytics/runs")
async def runs(scope: Scope = Depends(scope_dep), limit: int = Query(default=50, ge=1, le=200),
               state: AppState = Depends(get_state)) -> dict:
    return {"window": _window(scope), "runs": await state.store.fetch(state.store.builder.runs(scope, limit))}


@router.get("/traces/{trace_id}")
async def trace(trace_id: str, scope: Scope = Depends(scope_dep), state: AppState = Depends(get_state)) -> dict:
    if len(trace_id) > 64 or not trace_id.replace("-", "").isalnum():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid trace id")
    rows = await state.store.fetch(state.store.builder.trace(scope, trace_id))
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "trace not found in window")
    return {"window": _window(scope), "trace_id": trace_id, "events": rows}


@router.get("/insights")
async def insights(
    range: str | None = Query(default=None, pattern="^(1h|24h|7d|30d)$"),  # noqa: A002
    scope: Scope = Depends(scope_dep),
    state: AppState = Depends(get_state),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Ranked findings: what needs fixing, what needs attention, what's healthy."""
    from sqlalchemy import func

    pid = uuid.UUID(scope.project_id)
    b = state.store.builder
    totals = (await state.store.fetch(b.overview(scope)))[0]
    runs = int(totals.get("runs") or 0)
    for k in ("runs", "failed_runs", "denials", "would_denials", "model_calls", "model_calls_without_usage"):
        totals[k] = int(totals.get(k) or 0)
    totals["error_rate"] = round(totals["failed_runs"] / runs, 4) if runs else 0.0
    totals["token_usage_available"] = totals["model_calls"] > totals["model_calls_without_usage"]
    denials = await state.store.fetch(b.denial_breakdown(scope))
    drops = (await state.store.fetch(b.sdk_drops(scope)))[0]

    project = await session.get(Project, pid)
    envs = (await session.execute(select(Environment).where(Environment.project_id == pid))).scalars().all()
    tools = (await session.execute(select(Tool).where(Tool.project_id == pid))).scalars().all()
    policies = (await session.execute(select(Policy).where(Policy.project_id == pid))).scalars().all()
    keys = (await session.execute(select(SdkCredential).where(SdkCredential.project_id == pid))).scalars().all()
    agent_q = select(Agent.display_name, Agent.status).where(Agent.project_id == pid)
    if scope.environment_id:
        agent_q = agent_q.where(Agent.environment_id == uuid.UUID(scope.environment_id))
    agents = (await session.execute(agent_q)).all()
    sdk_protected = set((await session.execute(select(PolicyDecision.tool_key).distinct().where(
        PolicyDecision.project_id == pid, PolicyDecision.created_at >= scope.start - timedelta(days=30)))).scalars())
    sec = dict((await session.execute(select(SecurityEvent.kind, func.count()).where(
        SecurityEvent.project_id == pid, SecurityEvent.created_at >= scope.start,
        SecurityEvent.created_at < scope.end).group_by(SecurityEvent.kind))).all())
    last_q = select(func.max(Installation.last_seen_at)).where(Installation.project_id == pid)
    if scope.environment_id:
        last_q = last_q.where(Installation.environment_id == uuid.UUID(scope.environment_id))
    last_event = (await session.execute(last_q)).scalar_one()

    facts = Facts(
        now=datetime.now(UTC), window_label=range or "24h", totals=totals, denials=denials, sdk_drops=drops,
        environments=[{"id": str(e.id), "name": e.name, "enforcement_mode": e.enforcement_mode} for e in envs],
        environment_id=scope.environment_id,
        tools=[{"tool_key": x.tool_key, "protected": x.protected, "action": x.action} for x in tools],
        protected_patterns=list(project.protected_tool_patterns or []) if project else [],
        sdk_protected_tools=sdk_protected,
        policies=[{"action": p.action, "effect": p.effect, "enabled": p.enabled} for p in policies],
        keys=[{"name": k.name, "status": k.status, "expires_at": k.expires_at, "last_used_at": k.last_used_at,
               "created_at": k.created_at} for k in keys],
        security_counts={k: int(v) for k, v in sec.items()},
        agents=[{"display_name": a.display_name, "status": a.status} for a in agents],
        last_event_at=last_event,
    )
    return {"window": _window(scope), **build_insights(facts)}
