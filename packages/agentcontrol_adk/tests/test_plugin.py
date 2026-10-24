"""AgentControlPlugin against real ADK runs (scripted model) and a fake AgentControl API.

Covers P02, P03, P04, P05, P07, P08, P09, P14, P15, P19.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from agentcontrol_adk import AgentControlPlugin
from agentcontrol_core import AgentControlClient, ClientOptions, EventTransport
from example_adk.app import PROTECTED_TOOLS, build_app
from example_adk.tools import CALLS, reset_counters
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

KEY = "ac_abcdefghijkl_" + "x" * 43

RULES = {  # (agent_path, action, resource) -> decision
    ("procurement_root/invoice_agent", "invoice.read", "INV-1042"): "ALLOW",
    ("procurement_root/invoice_agent", "payment.draft", "INV-1042"): "ALLOW",
}


class FakeApi:
    def __init__(
        self,
        *,
        mode: str = "enforce",
        policy_delay: float = 0.0,
        events_status: int = 202,
        events_down: bool = False,
    ) -> None:
        self.events: list[dict[str, Any]] = []
        self.discovery: list[dict[str, Any]] = []
        self.evaluations: list[dict[str, Any]] = []
        self.mode = mode
        self.policy_delay = policy_delay
        self.events_status = events_status
        self.events_down = events_down

    def sync_handler(self, req: httpx.Request) -> httpx.Response:
        if self.events_down:
            raise httpx.ConnectError("down")
        if self.events_status >= 300:
            return httpx.Response(self.events_status)
        batch = json.loads(req.content)["events"]
        self.events.extend(batch)
        return httpx.Response(202, json={"accepted": len(batch), "rejected": 0})

    async def async_handler(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        if req.url.path == "/v1/discovery/sync":
            self.discovery.append(body)
            return httpx.Response(
                200,
                json={"protection": {"tools": {}, "patterns": [], "enforcement_mode": self.mode}},
            )
        if req.url.path == "/v1/policy/evaluate":
            self.evaluations.append(body)
            if self.policy_delay:
                await asyncio.sleep(self.policy_delay)
            decision = RULES.get((body["agent_path"], body["action"], body["resource"]), "DENY")
            return httpx.Response(
                200,
                json={
                    "decision_id": "d1",
                    "decision": decision,
                    "mode": self.mode,
                    "policy_version": 1,
                    "reason_code": "EXPLICIT_ALLOW"
                    if decision == "ALLOW"
                    else "MISSING_PERMISSION",
                    "reason": "test",
                },
            )
        return httpx.Response(404)


def make_plugin(api: FakeApi, **opts: Any) -> AgentControlPlugin:
    transport = EventTransport(
        endpoint="http://api/v1/events/batch",
        headers={},
        flush_interval_s=0.02,
        max_retries=0,
        max_queue_size=opts.pop("max_queue_size", 1000),
        http_client=httpx.Client(transport=httpx.MockTransport(api.sync_handler)),
    )
    client = AgentControlClient(
        ClientOptions(api_key=KEY, api_url="http://api", protected_tools=PROTECTED_TOOLS, **opts),
        framework_name="google_adk",
        framework_version="test",
        transport=transport,
        async_http=httpx.AsyncClient(transport=httpx.MockTransport(api.async_handler)),
    )
    return AgentControlPlugin(client=client)


async def run_prompts(
    plugin: AgentControlPlugin, prompts: list[str], concurrent: bool = False
) -> list[dict]:
    app = _app_with(plugin)
    sessions = InMemorySessionService()
    runner = Runner(app=app, session_service=sessions)
    results: list[dict] = []

    async def one(prompt: str) -> dict:
        s = await sessions.create_session(app_name=app.name, user_id="u")
        out: dict = {}
        async for ev in runner.run_async(
            user_id="u",
            session_id=s.id,
            new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
        ):
            for p in (ev.content.parts if ev.content else []) or []:
                if p.function_response and p.function_response.name != "transfer_to_agent":
                    out = {"tool": p.function_response.name, **(p.function_response.response or {})}
        return out

    if concurrent:
        results = list(await asyncio.gather(*(one(p) for p in prompts)))
    else:
        for p in prompts:
            results.append(await one(p))
    await runner.close()
    return results


def _app_with(plugin: AgentControlPlugin):
    from example_adk.agents import build_root_agent
    from google.adk.apps import App

    return App(name="procurement_demo", root_agent=build_root_agent(), plugins=[plugin])


@pytest.fixture(autouse=True)
def _reset():
    reset_counters()


def of_type(events, t):
    return [e for e in events if e["event_type"] == t]


async def test_discovery_and_lifecycle_correlation():
    api = FakeApi()
    plugin = make_plugin(api)
    await run_prompts(plugin, ["audit_agent: read_audit_log INV-1042"])
    # P02: static discovery of root + 2 sub-agents with tools
    d = api.discovery[0]
    paths = {a["path"]: a for a in d["agents"]}
    assert set(paths) == {
        "procurement_root",
        "procurement_root/invoice_agent",
        "procurement_root/audit_agent",
    }
    assert paths["procurement_root/invoice_agent"]["parent_path"] == "procurement_root"
    assert "execute_payment" in paths["procurement_root/invoice_agent"]["tools"]
    assert d["source_name"] == "procurement_demo"
    # P03: every runtime event correlated to one trace/run, spans parented
    runtime = [e for e in api.events if e["event_type"] != "agent_discovered"]
    assert (
        len({e["trace_id"] for e in runtime}) == 1 and len({e["root_run_id"] for e in runtime}) == 1
    )
    types_seen = {e["event_type"] for e in runtime}
    assert {
        "run_started",
        "run_finished",
        "agent_started",
        "agent_finished",
        "agent_handoff",
        "model_started",
        "model_finished",
        "tool_requested",
        "tool_finished",
    } <= types_seen
    spans = {e["span_id"] for e in runtime if e.get("span_id")}
    for e in runtime:
        if e.get("parent_span_id"):
            assert e["parent_span_id"] in spans
    tool_fin = of_type(runtime, "tool_finished")[0]
    agent = next(
        e
        for e in of_type(runtime, "agent_started")
        if e["agent_path"] == "procurement_root/audit_agent"
    )
    assert tool_fin["parent_span_id"] == agent["span_id"] and tool_fin["status"] == "ok"
    handoff = of_type(runtime, "agent_handoff")[0]
    assert handoff["attributes"]["to_agent_path"] == "procurement_root/audit_agent"
    model = of_type(runtime, "model_finished")[0]
    assert model["input_tokens"] > 0 and model["output_tokens"] == 12
    # root agent transferred away: span closed at run end
    assert all(
        e["event_type"] != "agent_started"
        or any(f["span_id"] == e["span_id"] for f in of_type(runtime, "agent_finished"))
        for e in runtime
    )
    # unprotected tool: no policy call
    assert api.evaluations == []


async def test_allowed_and_denied_tools_enforce_mode():
    api = FakeApi()
    plugin = make_plugin(api)
    res = await run_prompts(
        plugin,
        [
            "invoice_agent: read_invoice INV-1042",  # P04
            "invoice_agent: execute_payment INV-1042",  # P05
            "invoice_agent: read_invoice INV-9999",  # P06
            "invoice_agent: payment_refund INV-1042",  # P19 (glob protected, unmapped)
        ],
    )
    assert res[0]["status"] == "ok"
    assert res[1]["status"] == "denied" and res[1]["reason_code"] == "MISSING_PERMISSION"
    assert res[2]["status"] == "denied" and res[3]["status"] == "denied"
    assert CALLS["execute_payment"] == 0 and CALLS["payment_refund"] == 0  # handlers never ran
    assert CALLS["read_invoice"] == 1
    denied = of_type(api.events, "tool_denied")
    assert {e["tool_name"] for e in denied} == {"execute_payment", "read_invoice", "payment_refund"}
    assert all(e["decision"] == "DENY" and e["status"] == "blocked" for e in denied)
    allowed = of_type(api.events, "tool_allowed")
    assert len(allowed) == 1 and allowed[0]["action"] == "invoice.read"
    # denied calls produce no tool_finished (the handler never ran)
    fin_spans = {e["span_id"] for e in of_type(api.events, "tool_finished")}
    assert not fin_spans & {e["span_id"] for e in denied}
    assert {e["action"] for e in api.evaluations} == {
        "invoice.read",
        "payment.execute",
        "payment_refund",
    }


async def test_observe_mode_records_would_deny_without_blocking():
    api = FakeApi(mode="observe")
    plugin = make_plugin(api)
    res = await run_prompts(plugin, ["invoice_agent: execute_payment INV-1042"])
    assert res[0]["status"] == "ok" and CALLS["execute_payment"] == 1  # P07: not blocked
    [d] = of_type(api.events, "tool_denied")
    assert (
        d["decision"] == "WOULD_DENY"
        and d["status"] == "not_blocked"
        and d["attributes"]["mode"] == "observe"
    )
    assert of_type(api.events, "tool_finished")[0]["status"] == "ok"


async def test_policy_timeout_fails_closed_but_unprotected_tools_continue():
    api = FakeApi(policy_delay=2.0)
    plugin = make_plugin(api, policy_timeout_s=0.1)
    res = await run_prompts(
        plugin,
        [
            "invoice_agent: execute_payment INV-1042",
            "invoice_agent: read_invoice INV-1042",
            "audit_agent: read_audit_log INV-1042",
        ],
    )
    assert res[0]["reason_code"] == "POLICY_TIMEOUT" and res[1]["reason_code"] == "POLICY_TIMEOUT"
    assert CALLS["execute_payment"] == 0 and CALLS["read_invoice"] == 0  # P08 fail closed
    assert res[2]["status"] == "ok" and CALLS["read_audit_log"] == 1  # non-protected continue


@pytest.mark.parametrize("outage", ["down", "503"])
async def test_telemetry_outage_does_not_break_agents(outage):
    api = FakeApi(events_down=outage == "down", events_status=503 if outage == "503" else 202)
    plugin = make_plugin(api, max_queue_size=20)
    res = await run_prompts(plugin, ["audit_agent: read_audit_log INV-1042"] * 3)
    assert all(r["status"] == "ok" for r in res) and CALLS["read_audit_log"] == 3  # P09
    plugin.client.flush(2)
    stats = plugin.client.transport.stats
    assert stats.sent == 0 and stats.dropped_send_failed + stats.dropped_queue_full > 0
    assert plugin.client.transport.queue_size <= 20


async def test_no_prompts_args_or_outputs_in_default_events():
    api = FakeApi()
    plugin = make_plugin(api)
    await run_prompts(
        plugin, ["invoice_agent: read_invoice INV-1042, create_payment_draft INV-1042"]
    )
    blob = json.dumps(api.events)
    for forbidden in ("INV-1042", "Acme", "1250", "DRAFT-", "read_invoice INV", "Completed.", KEY):
        assert forbidden not in blob, forbidden  # P14
    assert any("resource_hash" in e.get("attributes", {}) for e in api.events)


async def test_concurrent_runs_do_not_mix_identities_or_traces():
    api = FakeApi(policy_delay=0.05)  # force interleaving inside protected calls
    plugin = make_plugin(api)
    prompts = [
        "invoice_agent: read_invoice INV-1042, execute_payment INV-1042",
        "audit_agent: read_audit_log INV-1042, read_audit_log INV-9999",
    ] * 4
    await run_prompts(plugin, prompts, concurrent=True)
    runtime = [e for e in api.events if e["event_type"] != "agent_discovered"]
    by_trace: dict[str, list[dict]] = {}
    for e in runtime:
        by_trace.setdefault(e["trace_id"], []).append(e)
    assert len(by_trace) == 8  # P15
    for evs in by_trace.values():
        assert len({e["root_run_id"] for e in evs}) == 1
        tools = {e["tool_name"] for e in evs if e.get("tool_name")}
        paths = {e["agent_path"] for e in evs if e.get("tool_name")}
        if "read_audit_log" in tools:
            assert tools == {"read_audit_log"} and paths == {"procurement_root/audit_agent"}
        else:
            assert tools == {"read_invoice", "execute_payment"} and paths == {
                "procurement_root/invoice_agent"
            }
        spans = {e["span_id"] for e in evs if e.get("span_id")}
        assert all(e["parent_span_id"] in spans for e in evs if e.get("parent_span_id"))
    assert CALLS["execute_payment"] == 0 and CALLS["read_audit_log"] == 8


async def test_plugin_without_key_is_a_noop(monkeypatch):
    monkeypatch.delenv("AGENTCONTROL_API_KEY", raising=False)
    res = await run_prompts(
        AgentControlPlugin(protected_tools=PROTECTED_TOOLS),
        ["invoice_agent: execute_payment INV-1042"],
    )
    assert res[0]["status"] == "ok" and CALLS["execute_payment"] == 1  # P01: app unchanged


def test_build_app_default_wiring(monkeypatch):
    monkeypatch.delenv("AGENTCONTROL_API_KEY", raising=False)
    app = build_app()
    assert app.plugins and isinstance(app.plugins[0], AgentControlPlugin)
