"""Policy engine semantics + /v1/policy/evaluate (P02, P06, P19) + revisioning."""

from __future__ import annotations

import uuid

import pytest
from agentcontrol_api.services.policy_engine import Rule, evaluate, glob_match, validate_pattern
from helpers import DEMO_AGENTS, agent_ids, discover
from helpers import evaluate as evaluate_api

A = uuid.uuid4()


def rule(**kw):
    return Rule(id=kw.pop("id", uuid.uuid4()), agent_id=kw.pop("agent_id", A), action=kw.pop("action", "pay"),
                tool_key=kw.pop("tool_key", None), resource_pattern=kw.pop("resource_pattern", None),
                effect=kw.pop("effect", "allow"), priority=kw.pop("priority", 100))


def ev(rules, **kw):
    params = {"agent_id": A, "agent_status": "observed", "action": "pay", "tool_key": "pay", "resource": None}
    params.update(kw)
    return evaluate(rules, **params)


def test_engine_default_deny_and_explicit_allow():
    assert ev([]).reason_code == "MISSING_PERMISSION"
    assert ev([rule()]).decision == "ALLOW"
    assert ev([rule(agent_id=uuid.uuid4())]).decision == "DENY"  # other agent's rule
    assert ev([rule(agent_id=None)]).decision == "ALLOW"           # any-agent rule


def test_engine_deny_overrides_allow_regardless_of_priority():
    out = ev([rule(priority=1), rule(effect="deny", priority=999)])
    assert out.decision == "DENY" and out.reason_code == "EXPLICIT_DENY"


def test_engine_unknown_and_blocked_agents():
    assert ev([rule(agent_id=None)], agent_id=None).reason_code == "UNKNOWN_AGENT"
    assert ev([rule()], agent_status="blocked").reason_code == "AGENT_BLOCKED"


def test_engine_resource_patterns():
    r = [rule(resource_pattern="INV-1042")]
    assert ev(r, resource="INV-1042").decision == "ALLOW"
    assert ev(r, resource="INV-9999").decision == "DENY"
    assert ev(r, resource=None).decision == "DENY"  # pattern rules need a resource
    assert ev([rule(resource_pattern="INV-10*")], resource="INV-1042").decision == "ALLOW"
    assert ev([rule(tool_key="other")]).decision == "DENY"


@pytest.mark.parametrize(("pattern", "value", "ok"), [
    ("*", "anything", True), ("INV-?042", "INV-1042", True), ("a.b", "axb", False),
    ("(.*)+", "aaaa", False), ("[abc]", "a", False), ("x*y", "x\ny", True),
])
def test_glob_is_literal_except_star_and_question(pattern, value, ok):
    assert glob_match(pattern, value) is ok


def test_pattern_validation():
    with pytest.raises(ValueError):
        validate_pattern("x" * 300)
    with pytest.raises(ValueError):
        validate_pattern("a\x00b")


async def test_discovery_registers_without_granting(client, tenant_factory):
    t = await tenant_factory()
    out = await discover(client, t, DEMO_AGENTS, [{"name": "read_invoice", "kind": "function"}])
    assert out["agents"] == 3 and out["protection"]["enforcement_mode"] == "enforce"
    agents = (await client.get(f"/v1/projects/{t.project_id}/agents", headers=t.headers)).json()
    assert {a["status"] for a in agents["agents"]} == {"observed"}
    assert all(a["verified"] is False for a in agents["agents"])
    assert len([r for r in agents["relationships"] if r["relation_type"] == "configured_sub_agent"]) == 2
    tools = (await client.get(f"/v1/projects/{t.project_id}/tools", headers=t.headers)).json()
    assert {x["tool_key"] for x in tools} == {"read_invoice", "execute_payment", "read_audit_log"}
    assert not any(x["protected"] for x in tools)
    # P02: discovered agent has no permissions
    r = await evaluate_api(client, t, "root/invoice_agent", "invoice.read", "INV-1042")
    assert r.json()["decision"] == "DENY" and r.json()["reason_code"] == "MISSING_PERMISSION"
    # idempotent re-sync
    assert (await discover(client, t, DEMO_AGENTS))["agents"] == 3


async def test_demo_rules_end_to_end(client, tenant_factory):
    t = await tenant_factory()
    await discover(client, t, DEMO_AGENTS)
    ids = await agent_ids(client, t)
    base = f"/v1/projects/{t.project_id}/policies"
    for body in (
        {"agent_id": ids["invoice_agent"], "action": "invoice.read", "resource_pattern": "INV-1042", "effect": "allow"},
        {"agent_id": ids["invoice_agent"], "action": "payment.execute", "resource_pattern": "*", "effect": "deny"},
        {"agent_id": None, "action": "payment.execute", "effect": "allow"},
    ):
        assert (await client.post(base, headers=t.headers, json=body)).status_code == 201
    ok = (await evaluate_api(client, t, "root/invoice_agent", "invoice.read", "INV-1042")).json()
    assert ok["decision"] == "ALLOW" and ok["policy_id"] and ok["policy_version"] == 3 and ok["mode"] == "enforce"
    # P06 out of scope
    assert (await evaluate_api(client, t, "root/invoice_agent", "invoice.read", "INV-9999")).json()["decision"] == "DENY"
    # explicit deny beats the any-agent allow
    pay = (await evaluate_api(client, t, "root/invoice_agent", "payment.execute", "INV-1042")).json()
    assert pay["decision"] == "DENY" and pay["reason_code"] == "EXPLICIT_DENY"
    # audit agent only has the any-agent allow
    assert (await evaluate_api(client, t, "root/audit_agent", "payment.execute", "INV-1")).json()["decision"] == "ALLOW"
    # P19: unmapped tool in protected namespace -> action defaults to tool name -> no rule -> deny
    refund = (await evaluate_api(client, t, "root/invoice_agent", "payment_refund", "INV-1042")).json()
    assert refund["decision"] == "DENY" and refund["reason_code"] == "MISSING_PERMISSION"
    # unregistered agent and other installation (source) cannot borrow identity
    assert (await evaluate_api(client, t, "root/ghost", "invoice.read", "INV-1042")).json()["reason_code"] == "UNKNOWN_AGENT"
    other = await evaluate_api(client, t, "root/invoice_agent", "invoice.read", "INV-1042", source="other_app")
    assert other.json()["reason_code"] == "UNKNOWN_AGENT"
    decisions = (await client.get(f"/v1/projects/{t.project_id}/decisions", headers=t.headers)).json()["items"]
    observe = (await client.get(f"/v1/projects/{t.project_id}/decisions?mode=observe", headers=t.headers)).json()
    assert observe["items"] == []
    assert len(decisions) == 7
    await evaluate_api(client, t, "root/invoice_agent", "payment.execute", "INV-1", tool="execute_payment")
    tools = (await client.get(f"/v1/projects/{t.project_id}/tools", headers=t.headers)).json()
    assert {x["tool_key"] for x in tools if x["protected_in_sdk"]} == {"execute_payment"} and all(d["resource_key_hash"] != "INV-1042" for d in decisions)
    sec = (await client.get(f"/v1/projects/{t.project_id}/security-events", headers=t.headers)).json()
    assert any(e["kind"] == "unknown_agent" for e in sec)


async def test_blocking_an_agent_denies_everything(client, tenant_factory):
    t = await tenant_factory()
    await discover(client, t, DEMO_AGENTS)
    ids = await agent_ids(client, t)
    await client.post(f"/v1/projects/{t.project_id}/policies", headers=t.headers,
                      json={"agent_id": None, "action": "invoice.read", "effect": "allow"})
    r = await client.patch(f"/v1/projects/{t.project_id}/agents/{ids['invoice_agent']}", headers=t.headers,
                           json={"status": "blocked"})
    assert r.status_code == 200
    out = (await evaluate_api(client, t, "root/invoice_agent", "invoice.read")).json()
    assert out["reason_code"] == "AGENT_BLOCKED"


async def test_environment_scoped_rules_and_mode(client, tenant_factory):
    t = await tenant_factory()
    await discover(client, t, DEMO_AGENTS)
    other_env = (await client.post(f"/v1/projects/{t.project_id}/environments", headers=t.headers,
                                   json={"name": "staging"})).json()
    await client.post(f"/v1/projects/{t.project_id}/policies", headers=t.headers,
                      json={"environment_id": other_env["id"], "action": "invoice.read", "effect": "allow"})
    assert (await evaluate_api(client, t, "root/invoice_agent", "invoice.read")).json()["decision"] == "DENY"
    await client.patch(f"/v1/projects/{t.project_id}/environments/{t.env_id}", headers=t.headers,
                       json={"enforcement_mode": "observe"})
    out = (await evaluate_api(client, t, "root/invoice_agent", "invoice.read")).json()
    assert out["decision"] == "DENY" and out["mode"] == "observe"


async def test_policy_revisions_and_optimistic_concurrency(client, tenant_factory):
    t = await tenant_factory()
    base = f"/v1/projects/{t.project_id}/policies"
    p = (await client.post(base, headers=t.headers, json={"action": "a", "effect": "allow"})).json()
    r = await client.patch(f"{base}/{p['id']}", headers=t.headers, json={"effect": "deny", "expected_version": 1})
    assert r.status_code == 200 and r.json()["version"] == 2
    stale = await client.patch(f"{base}/{p['id']}", headers=t.headers, json={"enabled": False, "expected_version": 1})
    assert stale.status_code == 409
    assert (await client.delete(f"{base}/{p['id']}", headers=t.headers)).status_code == 204
    revs = (await client.get(f"{base}/{p['id']}/revisions", headers=t.headers)).json()
    assert [r["change_type"] for r in revs] == ["delete", "update", "create"]
    assert all(r["changed_by"] for r in revs)
    assert (await client.get(base, headers=t.headers)).json()["policy_version"] == 3
    bad = await client.post(base, headers=t.headers, json={"action": "a", "effect": "allow", "resource_pattern": "x" * 400})
    assert bad.status_code == 422


async def test_policy_refs_must_be_in_project(client, tenant_factory):
    a = await tenant_factory("a@a.example.com", org="A")
    b = await tenant_factory("b@b.example.com", org="B")
    await discover(client, b, DEMO_AGENTS)
    b_agent = (await agent_ids(client, b))["invoice_agent"]
    r = await client.post(f"/v1/projects/{a.project_id}/policies", headers=a.headers,
                          json={"agent_id": b_agent, "action": "x", "effect": "allow"})
    assert r.status_code == 422


async def test_protected_tool_config_flows_to_sdk(client, tenant_factory):
    t = await tenant_factory()
    await discover(client, t, DEMO_AGENTS)
    tools = {x["tool_key"]: x for x in (await client.get(f"/v1/projects/{t.project_id}/tools", headers=t.headers)).json()}
    r = await client.patch(f"/v1/projects/{t.project_id}/tools/{tools['execute_payment']['id']}", headers=t.headers,
                           json={"protected": True, "action": "payment.execute", "resource_arg": "invoice_id"})
    assert r.status_code == 200
    await client.patch(f"/v1/projects/{t.project_id}", headers=t.headers, json={"protected_tool_patterns": ["payment_*"]})
    cfg = (await client.get("/v1/sdk/config", headers=t.sdk)).json()["protection"]
    assert cfg["tools"] == {"execute_payment": {"action": "payment.execute", "resource_arg": "invoice_id"}}
    assert cfg["patterns"] == ["payment_*"]
