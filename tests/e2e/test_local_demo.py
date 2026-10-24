"""End-to-end, local mode: real uvicorn API + Postgres + real ADK demo + SDK over HTTP.

Proves the Phase 1 success statement locally: discovery, tracing, policy enforcement
(denied protected tool never executes), analytics through the dedup pipeline, and the
dashboard API showing correlated activity.
"""

from __future__ import annotations

import asyncio
import os
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_api(settings):
    from agentcontrol_api.main import create_app

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


async def _run_demo(api_url: str, key: str, prompts: list[str]) -> list[dict]:
    from example_adk.app import build_app
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    app = build_app(api_url=api_url, api_key=key)
    sessions = InMemorySessionService()
    runner = Runner(app=app, session_service=sessions)
    out = []
    for prompt in prompts:
        s = await sessions.create_session(app_name=app.name, user_id="u")
        last: dict = {}
        async for ev in runner.run_async(user_id="u", session_id=s.id,
                                         new_message=types.Content(role="user", parts=[types.Part(text=prompt)])):
            for p in (ev.content.parts if ev.content else []) or []:
                if p.function_response and p.function_response.name != "transfer_to_agent":
                    last = p.function_response.response or {}
        out.append(last)
    await runner.close()  # flushes telemetry (bounded)
    return out


async def test_end_to_end_local_demo(live_api, monkeypatch):
    from example_adk.tools import CALLS, reset_counters
    from seed_demo import seed

    monkeypatch.delenv("AGENTCONTROL_ENFORCEMENT_MODE", raising=False)
    reset_counters()
    creds = await seed(live_api)
    results = await _run_demo(live_api, creds["api_key"], [
        "invoice_agent: read_invoice INV-1042",
        "invoice_agent: create_payment_draft INV-1042",
        "invoice_agent: execute_payment INV-1042",
        "invoice_agent: read_invoice INV-9999",
        "invoice_agent: payment_refund INV-1042",
        "audit_agent: read_audit_log INV-1042",
    ])
    statuses = [r.get("status") for r in results]
    assert statuses == ["ok", "ok", "denied", "denied", "denied", "ok"], results
    assert results[2]["reason_code"] == "EXPLICIT_DENY"
    assert CALLS["execute_payment"] == 0 and CALLS["payment_refund"] == 0  # never executed
    assert CALLS["read_invoice"] == 1

    h = {"Authorization": f"Bearer {creds['token']}"}
    pid = creds["project_id"]
    async with httpx.AsyncClient(base_url=live_api, headers=h, timeout=10) as c:
        decisions = (await c.get(f"/v1/projects/{pid}/decisions")).json()["items"]
        assert sorted(d["decision"] for d in decisions) == ["ALLOW", "ALLOW", "DENY", "DENY", "DENY"]
        ov = None
        for _ in range(40):  # telemetry is async; wait for the final flush to land
            ov = (await c.get(f"/v1/projects/{pid}/analytics/overview?range=1h")).json()
            if ov["totals"]["runs"] == 6 and ov["totals"]["denials"] == 3:
                break
            await asyncio.sleep(0.25)
        t = ov["totals"]
        assert t["runs"] == 6 and t["denials"] == 3 and t["tool_allowed"] == 2 and t["tool_calls"] == 6
        assert t["active_agents"] == 3 and t["model_calls"] > 0 and t["input_tokens"] > 0
        agents = (await c.get(f"/v1/projects/{pid}/agents")).json()
        assert {a["display_name"] for a in agents["agents"]} == {"procurement_root", "invoice_agent", "audit_agent"}
        assert any(r["relation_type"] == "runtime_handoff" for r in agents["relationships"])
        runs = (await c.get(f"/v1/projects/{pid}/analytics/runs?range=1h")).json()["runs"]
        denied_run = next(r for r in runs if r["denials"] == 1)
        trace = (await c.get(f"/v1/projects/{pid}/traces/{denied_run['trace_id']}?range=1h")).json()["events"]
        kinds = [e["event_type"] for e in trace]
        assert kinds[0] == "run_started" and kinds[-1] == "run_finished" and "tool_denied" in kinds
        assert "tool_finished" not in [e["event_type"] for e in trace if e.get("decision") == "DENY"]
        assert len({e["root_run_id"] for e in trace}) == 1
        tools = {x["tool_key"] for x in (await c.get(f"/v1/projects/{pid}/tools")).json()}
        assert {"read_invoice", "execute_payment", "payment_refund", "read_audit_log"} <= tools
    os.environ.pop("AGENTCONTROL_API_KEY", None)
