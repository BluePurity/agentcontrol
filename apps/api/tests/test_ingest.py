"""P14 (no secrets/content by default) and P20 (malformed batches, bounds)."""

from __future__ import annotations

import json

from helpers import ago, wire


async def _events(client, t):
    return (await client.get(f"/v1/projects/{t.project_id}/analytics/events?range=7d",
                             headers=t.headers)).json()["items"]


async def test_valid_batch_accepted_with_server_derived_ids(client, tenant_factory):
    t = await tenant_factory()
    r = await client.post("/v1/events/batch", headers=t.sdk, json={"events": [
        wire("agent_started", agent_path="root/invoice_agent", parent_agent_path="root", trace_id="t1")]})
    assert r.status_code == 202 and r.json() == {"accepted": 1, "rejected": 0, "errors": []}
    [row] = await _events(client, t)
    assert row["agent_uid"].startswith("ag_") and row["parent_agent_uid"].startswith("ag_")
    assert row["environment_id"] == t.env_id
    assert row["attributes_json"]["agent_path"] == "root/invoice_agent"


async def test_malformed_batches(client, tenant_factory):
    t = await tenant_factory()
    post = lambda body, **kw: client.post("/v1/events/batch", headers={**t.sdk, **kw.get("h", {})}, content=body)  # noqa: E731
    assert (await post(b"not json", h={"content-type": "application/json"})).status_code == 400
    assert (await post(json.dumps({"events": []}))).status_code == 400
    assert (await post(json.dumps({"nope": 1}))).status_code == 400
    assert (await post(json.dumps({"events": [wire()] * 501}))).status_code == 413
    big = json.dumps({"events": [wire(attributes={"agent_type": "x" * 1_100_000})]})
    assert (await post(big)).status_code == 413
    # under the request cap but over the per-event cap: rejected quickly, no ReDoS
    huge_event = json.dumps({"events": [wire(attributes={"agent_type": "x" * 900_000})]})
    r = await post(huge_event)
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "event_too_large"


async def test_per_event_rejections_are_deterministic(client, tenant_factory):
    t = await tenant_factory()
    good = wire(agent_path="root")
    bad_type = {**wire(), "event_type": "rm_rf"}
    unknown_field = {**wire(), "prompt": "hello"}
    future = wire(ts=ago(hours=-2))
    old = wire(ts=ago(days=30))
    bad_version = {**wire(), "schema_version": 2}
    sql_injection = wire(tool_name="x'; DROP TABLE agents;--")
    r = await client.post("/v1/events/batch", headers=t.sdk, json={"events": [
        good, bad_type, unknown_field, future, old, bad_version, sql_injection, "str"]})
    body = r.json()
    assert r.status_code == 202 and body["accepted"] == 1 and body["rejected"] == 7
    codes = {e["index"]: e["code"] for e in body["errors"]}
    assert codes[3] == codes[4] == "timestamp_out_of_range"
    assert codes[7] == "not_an_object"
    assert all(codes[i] == "invalid_event" for i in (1, 2, 5, 6))
    # all-invalid batch -> 422 (SDK will not retry)
    r = await client.post("/v1/events/batch", headers=t.sdk, json={"events": [bad_type]})
    assert r.status_code == 422


async def test_attributes_allowlisted_and_scrubbed(client, tenant_factory):
    t = await tenant_factory()
    ev = wire(agent_path="root", attributes={
        "mode": "enforce",
        "tool_args": {"card": "4111 1111 1111 1111"},     # not allowlisted -> dropped
        "prompt": "summarise my salary",                     # not allowlisted -> dropped
        "resource_type": "Bearer abc.def.ghi token=hunter2",  # allowlisted string -> scrubbed
        "content_preview": "the model said ...",            # content: dropped unless project opts in
    })
    assert (await client.post("/v1/events/batch", headers=t.sdk, json={"events": [ev]})).status_code == 202
    [row] = await _events(client, t)
    attrs = row["attributes_json"]
    assert attrs["mode"] == "enforce" and attrs["attributes_dropped"] == 3
    assert "tool_args" not in attrs and "prompt" not in attrs and "content_preview" not in attrs
    assert "hunter2" not in json.dumps(row) and "abc.def" not in json.dumps(row)


async def test_content_capture_requires_project_opt_in(client, tenant_factory, app):
    t = await tenant_factory()
    r = await client.patch(f"/v1/projects/{t.project_id}", headers=t.headers, json={"allow_content_capture": True})
    assert r.status_code == 200 and r.json()["allow_content_capture"] is True
    from agentcontrol_api.api.v1 import sdk as sdk_mod
    sdk_mod._PROJECT_FLAGS.clear()
    ev = wire(agent_path="root", attributes={"content_preview": "email me at a@b.com " + "x" * 2000})
    await client.post("/v1/events/batch", headers=t.sdk, json={"events": [ev]})
    [row] = await _events(client, t)
    preview = row["attributes_json"]["content_preview"]
    assert "a@b.com" not in preview and len(preview) <= 512
