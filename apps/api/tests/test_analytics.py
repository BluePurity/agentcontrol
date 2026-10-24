"""P10 (dedup), P11 (window metrics + isolation), pagination and traces."""

from __future__ import annotations

from agentcontrol_api.analytics.rows import build_rows
from agentcontrol_api.analytics.sinks import PostgresSink
from agentcontrol_api.security.principals import SdkPrincipal
from helpers import ago, wire


async def _principal(app, t) -> SdkPrincipal:
    import uuid
    return SdkPrincipal(key_id=uuid.UUID(t.key_id), key_prefix="x", organization_id=uuid.UUID(t.org_id),
                        project_id=uuid.UUID(t.project_id), environment_id=uuid.UUID(t.env_id),
                        environment_name="dev", scopes=frozenset(), status="active", expires_at=None)


def run_events(run: str, start, *, denied: bool = False, error: bool = False):
    from datetime import timedelta
    trace = f"tr-{run}"
    tick = iter(range(100))

    class _Ts:  # each event 1ms after the previous one, like a real run
        def __get__(self, *_):
            return start + timedelta(milliseconds=next(tick))
    ns = type("NS", (), {"ts": _Ts()})()
    evs = [
        wire("run_started", ts=ns.ts, root_run_id=run, trace_id=trace, agent_path="root", span_id="s0"),
        wire("agent_started", ts=ns.ts, root_run_id=run, trace_id=trace, agent_path="root/inv", span_id="s1",
             parent_span_id="s0"),
        wire("model_finished", ts=ns.ts, root_run_id=run, trace_id=trace, agent_path="root/inv", duration_ms=100,
             input_tokens=10, output_tokens=5, model_name="m"),
        wire("tool_requested", ts=ns.ts, root_run_id=run, trace_id=trace, agent_path="root/inv", tool_name="pay"),
    ]
    if denied:
        evs.append(wire("tool_denied", ts=ns.ts, root_run_id=run, trace_id=trace, agent_path="root/inv",
                        tool_name="pay", decision="DENY", reason_code="EXPLICIT_DENY"))
    if error:
        evs.append(wire("error", ts=ns.ts, root_run_id=run, trace_id=trace, error_type="ValueError"))
    evs.append(wire("run_finished", ts=ns.ts, root_run_id=run, trace_id=trace, duration_ms=250,
                    status="error" if error else "ok"))
    return evs


async def test_dedup_counts_one_event_id_despite_redelivery(app, client, tenant_factory, settings):
    t = await tenant_factory()
    evs = run_events("r1", ago(hours=1), denied=True)
    rows, rejected = build_rows(evs, await _principal(app, t), settings, allow_content=False)
    assert not rejected
    sink = PostgresSink(app.state.ac.db.sessionmaker)
    for _ in range(3):  # simulated Pub/Sub redelivery -> duplicate raw rows
        await sink.write(rows)
    async with app.state.ac.db.engine.connect() as conn:
        from sqlalchemy import text
        raw = (await conn.execute(text("select count(*) from analytics_events"))).scalar_one()
    assert raw == 3 * len(evs)
    ov = (await client.get(f"/v1/projects/{t.project_id}/analytics/overview", headers=t.headers)).json()
    assert ov["totals"]["events"] == len(evs)
    assert ov["totals"]["runs"] == 1 and ov["totals"]["denials"] == 1 and ov["totals"]["tool_calls"] == 1
    assert ov["totals"]["input_tokens"] == 10


async def test_windows_and_isolation(client, tenant_factory):
    a = await tenant_factory("a@a.example.com", org="A")
    b = await tenant_factory("b@b.example.com", org="B")
    batch = run_events("recent1", ago(hours=2), denied=True) + run_events("recent2", ago(hours=3), error=True) \
        + run_events("old", ago(days=3))
    r = await client.post("/v1/events/batch", headers=a.sdk, json={"events": batch})
    assert r.json()["accepted"] == len(batch)
    await client.post("/v1/events/batch", headers=b.sdk, json={"events": run_events("b1", ago(hours=1))})
    base = f"/v1/projects/{a.project_id}/analytics"
    d1 = (await client.get(f"{base}/overview?range=24h", headers=a.headers)).json()
    d7 = (await client.get(f"{base}/overview?range=7d", headers=a.headers)).json()
    assert d1["totals"]["runs"] == 2 and d7["totals"]["runs"] == 3
    assert d1["totals"]["failed_runs"] == 1 and d1["totals"]["error_rate"] == 0.5
    assert d1["totals"]["denials"] == 1 and d1["bucket"] == "hour" and d7["bucket"] == "day"
    assert d1["latency"]["run"]["p50_ms"] == 250
    assert sum(p["runs"] for p in d7["timeseries"]) >= 3
    db = (await client.get(f"/v1/projects/{b.project_id}/analytics/overview?range=7d", headers=b.headers)).json()
    assert db["totals"]["runs"] == 1
    agents = (await client.get(f"{base}/agents?range=7d", headers=a.headers)).json()["agents"]
    assert {x["agent_path"] for x in agents} == {"root", "root/inv"}
    tools = (await client.get(f"{base}/tools?range=7d", headers=a.headers)).json()["tools"]
    assert tools[0]["tool_name"] == "pay" and tools[0]["calls"] == 3 and tools[0]["denials"] == 1
    runs = (await client.get(f"{base}/runs?range=7d", headers=a.headers)).json()["runs"]
    assert len(runs) == 3 and {r["status"] for r in runs} == {"ok", "error"}


async def test_event_pagination_filters_and_trace(client, tenant_factory):
    t = await tenant_factory()
    batch = run_events("r1", ago(minutes=30), denied=True) + run_events("r2", ago(minutes=20))
    await client.post("/v1/events/batch", headers=t.sdk, json={"events": batch})
    base = f"/v1/projects/{t.project_id}/analytics/events"
    seen, cursor = [], None
    while True:
        url = f"{base}?limit=4" + (f"&cursor={cursor}" if cursor else "")
        page = (await client.get(url, headers=t.headers)).json()
        seen += [e["event_id"] for e in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(batch) == len(set(seen))
    denied = (await client.get(f"{base}?event_type=tool_denied", headers=t.headers)).json()["items"]
    assert len(denied) == 1 and denied[0]["decision"] == "DENY"
    tr = (await client.get(f"/v1/projects/{t.project_id}/traces/tr-r1", headers=t.headers)).json()
    assert tr["events"][0]["event_type"] == "run_started" and len(tr["events"]) == 6
    assert (await client.get(f"/v1/projects/{t.project_id}/traces/nope", headers=t.headers)).status_code == 404


async def test_window_validation(client, tenant_factory):
    t = await tenant_factory()
    base = f"/v1/projects/{t.project_id}/analytics/overview"
    assert (await client.get(f"{base}?range=1y", headers=t.headers)).status_code == 422
    assert (await client.get(f"{base}?from=2020-01-01T00:00:00Z", headers=t.headers)).status_code == 422
    assert (await client.get(f"{base}?from=2030-01-02T00:00:00Z&to=2030-01-01T00:00:00Z",
                             headers=t.headers)).status_code == 422
    assert (await client.get(f"{base}?cursor=x", headers=t.headers)).status_code == 200
    assert (await client.get(f"/v1/projects/{t.project_id}/analytics/events?cursor=%%%",
                             headers=t.headers)).status_code == 400
    empty = (await client.get(base, headers=t.headers)).json()
    assert empty["totals"]["runs"] == 0 and empty["totals"]["last_event_at"] is None
