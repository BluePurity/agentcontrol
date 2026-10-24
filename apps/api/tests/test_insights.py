"""Insights rules (pure) + /insights endpoint."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agentcontrol_api.services.insights import Facts, build_insights, row_health
from helpers import DEMO_AGENTS, agent_ids, ago, discover, wire

NOW = datetime(2026, 10, 24, 12, tzinfo=UTC)


def facts(**kw) -> Facts:
    base = dict(now=NOW, window_label="24h", totals={"runs": 10, "failed_runs": 0, "error_rate": 0.0},
                denials=[], sdk_drops={}, environments=[{"id": "e", "name": "dev", "enforcement_mode": "enforce"}],
                environment_id=None, tools=[], protected_patterns=[], sdk_protected_tools=set(),
                policies=[{"action": "x", "effect": "allow", "enabled": True}], keys=[], security_counts={},
                agents=[{"display_name": "a", "status": "observed"}], last_event_at=NOW - timedelta(minutes=5))
    base.update(kw)
    return Facts(**base)


def ids(result) -> list[str]:
    return [f["id"] for f in result["findings"]]


def test_healthy_project_has_passing_checks():
    r = build_insights(facts())
    assert r["status"] == "healthy" and r["headline"] == "All systems healthy" and r["findings"] == []
    assert r["checks"] and all(c["status"] == "pass" for c in r["checks"])


def test_critical_findings_rank_first():
    r = build_insights(facts(
        totals={"runs": 20, "failed_runs": 5, "error_rate": 0.25, "would_denials": 3},
        security_counts={"revoked_key_used": 2},
        denials=[{"decision": "DENY", "reason_code": "POLICY_TIMEOUT", "tool_name": "pay", "agent_path": "a", "n": 4},
                 {"decision": "WOULD_DENY", "reason_code": "MISSING_PERMISSION", "tool_name": "pay",
                  "agent_path": "a", "n": 3}]))
    assert r["status"] == "critical" and r["counts"]["critical"] == 3
    assert r["headline"] == "3 issues need fixing"
    assert build_insights(facts(security_counts={"revoked_key_used": 1}))["headline"] == "1 issue needs fixing"
    assert next(f for f in r["findings"] if f["id"] == "key_misuse")["action"]["href"] == "/security?tab=alerts"
    assert ids(r)[:3] == ["high_error_rate", "policy_unreachable", "key_misuse"]  # critical, by count
    assert "would_deny" in ids(r)
    assert next(f for f in r["findings"] if f["id"] == "would_deny")["items"] == ["a → pay"]


def test_policy_hygiene_rules():
    r = build_insights(facts(
        tools=[{"tool_key": "execute_payment", "protected": True, "action": "payment.execute"},
               {"tool_key": "delete_user", "protected": False, "action": None},
               {"tool_key": "send_email", "protected": False, "action": None},
               {"tool_key": "payment_refund", "protected": False, "action": None},
               {"tool_key": "issue_refund_sdk", "protected": False, "action": None},
               {"tool_key": "read_invoice", "protected": False, "action": None}],
        protected_patterns=["payment_*"], sdk_protected_tools={"issue_refund_sdk"}))
    found = {f["id"]: f for f in r["findings"]}
    assert found["protected_no_allow"]["items"] == ["execute_payment"]
    # pattern-protected and SDK-protected tools are not flagged; read_invoice isn't risky
    assert found["risky_unprotected"]["items"] == ["delete_user", "send_email"]
    assert r["status"] == "warning"


def test_setup_and_data_rules():
    assert ids(build_insights(facts(agents=[], last_event_at=None, policies=[]))) == ["connect_first_agent"]
    r = build_insights(facts(policies=[], last_event_at=NOW - timedelta(hours=30),
                             sdk_drops={"dropped_queue_full": 7},
                             environments=[{"id": "e", "name": "dev", "enforcement_mode": "observe"}],
                             keys=[{"name": "old", "status": "active", "expires_at": NOW + timedelta(days=3),
                                    "last_used_at": None, "created_at": NOW - timedelta(days=30)}]))
    assert {"no_policies", "ingestion_stalled", "telemetry_drops", "observe_mode", "keys_expiring",
            "unused_keys"} <= set(ids(r))
    assert next(f for f in r["findings"] if f["id"] == "ingestion_stalled")["title"] == "No events for 30h"


def test_repeated_missing_permission_vs_normal_blocking():
    many = [{"decision": "DENY", "reason_code": "MISSING_PERMISSION", "tool_name": "pay", "agent_path": "a", "n": 9}]
    assert "repeated_denials" in ids(build_insights(facts(totals={"runs": 9, "denials": 9}, denials=many)))
    few = [{"decision": "DENY", "reason_code": "EXPLICIT_DENY", "tool_name": "pay", "agent_path": "a", "n": 1}]
    r = build_insights(facts(totals={"runs": 9, "denials": 1}, denials=few))
    assert ids(r) == ["actions_blocked"] and r["status"] == "healthy"  # blocking as intended is FYI


def test_row_health():
    assert row_health({"tool_calls": 10, "errors": 3}, calls_key="tool_calls")["status"] == "critical"
    assert row_health({"tool_calls": 10, "would_denials": 1}, calls_key="tool_calls")["status"] == "warning"
    assert row_health({"tool_calls": 10}, calls_key="tool_calls") == {"status": "healthy", "reason": "No issues"}
    assert row_health({"status": "blocked"}, calls_key="tool_calls")["reason"] == "Blocked by admin"


async def test_insights_endpoint(client, tenant_factory):
    t = await tenant_factory()
    url = f"/v1/projects/{t.project_id}/insights"
    r = (await client.get(url, headers=t.headers)).json()
    assert r["status"] == "healthy" and [f["id"] for f in r["findings"]] == ["connect_first_agent"]
    await discover(client, t, DEMO_AGENTS, [{"name": "execute_payment"}])
    await client.post("/v1/events/batch", headers=t.sdk, json={"events": [
        wire("tool_denied", ts=ago(minutes=5), agent_path="root/invoice_agent", tool_name="execute_payment",
             decision="DENY", reason_code="POLICY_TIMEOUT")]})
    r = (await client.get(url, headers=t.headers)).json()
    assert r["status"] == "critical" and r["findings"][0]["id"] == "policy_unreachable"
    assert {"no_policies", "risky_unprotected"} <= {f["id"] for f in r["findings"]}
    ids_ = await agent_ids(client, t)
    agents = (await client.get(f"/v1/projects/{t.project_id}/analytics/agents", headers=t.headers)).json()["agents"]
    inv = next(a for a in agents if a["agent_id"] == ids_["invoice_agent"])
    assert inv["health"]["status"] == "warning"
    # isolation: another org can't read insights
    other = await tenant_factory("x@b.example.com", org="B")
    assert (await client.get(url, headers=other.headers)).status_code == 404
