"""P12 (login, roles, cross-org isolation) and P13 (revoked keys)."""

from __future__ import annotations

from helpers import DEMO_AGENTS, discover, wire

from conftest import login


async def test_dashboard_requires_login(client, tenant_factory):
    t = await tenant_factory()
    assert (await client.get("/v1/me")).status_code == 401
    assert (await client.get(f"/v1/projects/{t.project_id}/agents")).status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert (await client.get("/v1/me", headers=bad)).status_code == 401


async def test_cross_org_isolation(client, tenant_factory):
    a = await tenant_factory("alice@a.example.com", org="A")
    b = await tenant_factory("bob@b.example.com", org="B")
    await discover(client, b, DEMO_AGENTS)
    for path in ("", "/agents", "/tools", "/policies", "/keys", "/analytics/overview", "/analytics/events",
                 "/decisions", "/security-events", "/audit-log"):
        r = await client.get(f"/v1/projects/{b.project_id}{path}", headers=a.headers)
        assert r.status_code == 404, (path, r.status_code)
    r = await client.post(f"/v1/projects/{b.project_id}/policies", headers=a.headers,
                          json={"action": "x", "effect": "allow"})
    assert r.status_code == 404
    assert (await client.get(f"/v1/organizations/{b.org_id}/projects", headers=a.headers)).status_code == 404
    # A's own listing shows only A's org
    orgs = (await client.get("/v1/organizations", headers=a.headers)).json()
    assert [o["id"] for o in orgs] == [a.org_id]


async def test_sdk_key_cannot_reach_another_project_or_dashboard(client, tenant_factory):
    a = await tenant_factory("alice@a.example.com", org="A")
    b = await tenant_factory("bob@b.example.com", org="B")
    # project key is not a dashboard credential
    assert (await client.get(f"/v1/projects/{a.project_id}/agents", headers=a.sdk)).status_code == 401
    # dashboard token is not an SDK credential
    assert (await client.post("/v1/events/batch", headers=a.headers, json={"events": [wire()]})).status_code == 401
    # events sent with A's key land in A's tenant regardless of claimed ids
    ev = wire(agent_path="root")
    ev["organization_id"] = b.org_id
    ev["project_id"] = b.project_id
    r = await client.post("/v1/events/batch", headers=a.sdk, json={"events": [ev]})
    assert r.status_code == 202 and r.json()["accepted"] == 1
    ra = (await client.get(f"/v1/projects/{a.project_id}/analytics/events", headers=a.headers)).json()
    rb = (await client.get(f"/v1/projects/{b.project_id}/analytics/events", headers=b.headers)).json()
    assert len(ra["items"]) == 1 and len(rb["items"]) == 0


async def test_viewer_cannot_modify(client, tenant_factory):
    t = await tenant_factory("owner@a.example.com")
    r = await client.post(f"/v1/organizations/{t.org_id}/members", headers=t.headers,
                          json={"email": "viewer@a.example.com", "role": "viewer"})
    assert r.status_code == 201
    vh = await login(client, "viewer@a.example.com")
    base = f"/v1/projects/{t.project_id}"
    assert (await client.get(f"{base}/policies", headers=vh)).status_code == 200
    assert (await client.post(f"{base}/policies", headers=vh,
                              json={"action": "x", "effect": "allow"})).status_code == 403
    assert (await client.post(f"{base}/keys", headers=vh, json={"environment_id": t.env_id})).status_code == 403
    assert (await client.patch(f"{base}/environments/{t.env_id}", headers=vh,
                               json={"enforcement_mode": "observe"})).status_code == 403
    assert (await client.post(f"/v1/organizations/{t.org_id}/members", headers=vh,
                              json={"email": "x@a.example.com"})).status_code == 403


async def test_key_shown_once_and_revocation(client, tenant_factory):
    t = await tenant_factory()
    keys = (await client.get(f"/v1/projects/{t.project_id}/keys", headers=t.headers)).json()
    assert "api_key" not in keys[0] and t.api_key not in str(keys)
    assert (await client.post("/v1/events/batch", headers=t.sdk, json={"events": [wire()]})).status_code == 202
    r = await client.post(f"/v1/projects/{t.project_id}/keys/{t.key_id}/revoke", headers=t.headers)
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert (await client.post("/v1/events/batch", headers=t.sdk, json={"events": [wire()]})).status_code == 401
    r = await client.post("/v1/policy/evaluate", headers=t.sdk, json={
        "request_id": "1", "agent_path": "root", "tool_name": "x", "action": "x"})
    assert r.status_code == 401
    sec = (await client.get(f"/v1/projects/{t.project_id}/security-events", headers=t.headers)).json()
    assert any(e["kind"] == "revoked_key_used" for e in sec)
    audit = (await client.get(f"/v1/projects/{t.project_id}/audit-log", headers=t.headers)).json()
    assert {"key.create", "key.revoke"} <= {a["action"] for a in audit}


async def test_wrong_secret_and_garbage_keys(client, tenant_factory):
    t = await tenant_factory()
    tampered = t.api_key[:-4] + ("AAAA" if not t.api_key.endswith("AAAA") else "BBBB")
    for key in (tampered, "ac_short", "garbage"):
        r = await client.post("/v1/events/batch", headers={"Authorization": f"Bearer {key}"},
                              json={"events": [wire()]})
        assert r.status_code == 401


async def test_ingest_only_key_cannot_evaluate_policy(client, tenant_factory):
    t = await tenant_factory(scopes=["ingest"])
    r = await client.post("/v1/policy/evaluate", headers=t.sdk, json={
        "request_id": "1", "agent_path": "root", "tool_name": "x", "action": "x"})
    assert r.status_code == 403
    assert (await client.post("/v1/events/batch", headers=t.sdk, json={"events": [wire()]})).status_code == 202


async def test_last_owner_cannot_be_removed(client, tenant_factory):
    t = await tenant_factory()
    me = (await client.get("/v1/me", headers=t.headers)).json()
    r = await client.delete(f"/v1/organizations/{t.org_id}/members/{me['user']['id']}", headers=t.headers)
    assert r.status_code == 400
