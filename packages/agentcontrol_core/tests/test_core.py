"""agentcontrol-core: transport bounds/retries (P09), fail-closed policy (P08), redaction (P14)."""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time

import httpx
import pytest
from agentcontrol_core import (
    AgentControlClient,
    ClientOptions,
    Event,
    EventTransport,
    Protect,
    ProtectionConfig,
)
from agentcontrol_core.ids import uuid7
from agentcontrol_core.policy import ProtectedTool
from agentcontrol_core.redact import hash_id, redact_text, sanitize_label

KEY = "ac_abcdefghijkl_" + "x" * 43


def transport_with(handler, **kw) -> EventTransport:
    return EventTransport(
        endpoint="http://api/v1/events/batch",
        headers={},
        flush_interval_s=0.05,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        **kw,
    )


def test_uuid7_is_valid_and_time_ordered():
    a = uuid7()
    time.sleep(0.002)
    b = uuid7()
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", a)
    assert a[:13] < b[:13]


def test_batches_and_flush():
    received: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        received.append(len(json.loads(req.content)["events"]))
        return httpx.Response(202, json={"accepted": received[-1], "rejected": 0})

    t = transport_with(handler, max_batch_size=10)
    for i in range(25):
        assert t.enqueue({"i": i})
    assert t.flush(5)
    t.close()
    assert sum(received) == 25 and max(received) <= 10 and t.stats.sent == 25


def test_retries_on_5xx_then_succeeds_and_no_retry_on_4xx():
    calls = {"n": 0}

    def flaky(req):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(202, json={"rejected": 0})

    t = transport_with(flaky)
    t.enqueue({"a": 1})
    t.flush(10)
    t.close()
    assert calls["n"] == 3 and t.stats.sent == 1

    calls["n"] = 0

    def bad(req):
        calls["n"] += 1
        return httpx.Response(400)

    t = transport_with(bad)
    t.enqueue({"a": 1})
    t.flush(5)
    t.close()
    assert calls["n"] == 1 and t.stats.dropped_send_failed == 1


def test_server_outage_never_blocks_and_memory_is_bounded():
    gate = threading.Event()

    def down(req):
        gate.wait(0.5)
        raise httpx.ConnectError("down")

    t = transport_with(down, max_queue_size=50, max_retries=1)
    start = time.perf_counter()
    results = [t.enqueue({"i": i}) for i in range(5000)]
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0, "enqueue must never block the agent"
    assert t.queue_size <= 50
    assert results.count(False) >= 4900 and t.stats.dropped_queue_full >= 4900
    gate.set()
    t.close(timeout_s=0.5)


def test_protection_matching():
    cfg = ProtectionConfig.from_user(
        [Protect("execute_payment", action="payment.execute", resource="invoice_id"), "payment_*"]
    )
    m = cfg.match("execute_payment")
    assert m == ProtectedTool("execute_payment", "payment.execute", "invoice_id")
    assert cfg.match("payment_refund") == ProtectedTool("payment_refund", "payment_refund", None)
    assert cfg.match("read_invoice") is None
    cfg.update_remote(
        {
            "tools": {"read_invoice": {"action": "invoice.read", "resource_arg": "invoice_id"}},
            "patterns": ["admin_*"],
            "enforcement_mode": "observe",
        }
    )
    assert cfg.match("read_invoice").action == "invoice.read"
    assert cfg.match("admin_drop").action == "admin_drop"
    assert cfg.remote_mode == "observe"


def _client(handler, **opts) -> AgentControlClient:
    return AgentControlClient(
        ClientOptions(api_key=KEY, api_url="http://api", **opts),
        framework_name="test",
        transport=transport_with(lambda r: httpx.Response(202, json={})),
        async_http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


TOOL = ProtectedTool("execute_payment", "payment.execute", "invoice_id")


async def test_evaluate_allow_and_fail_closed_paths():
    async def allow(req):
        return httpx.Response(
            200, json={"decision": "ALLOW", "reason_code": "EXPLICIT_ALLOW", "mode": "enforce"}
        )

    d = await _client(allow).evaluate(
        agent_path="a", tool=TOOL, resource="r", request_id="1", trace_id=None
    )
    assert d.allowed and d.enforced

    async def slow(req):
        await asyncio.sleep(2)
        return httpx.Response(200, json={"decision": "ALLOW"})

    t0 = time.perf_counter()
    d = await _client(slow, policy_timeout_s=0.1).evaluate(
        agent_path="a", tool=TOOL, resource=None, request_id="1", trace_id=None
    )
    assert not d.allowed and d.reason_code == "POLICY_TIMEOUT" and d.enforced
    assert time.perf_counter() - t0 < 1.0

    async def boom(req):
        return httpx.Response(500)

    d = await _client(boom).evaluate(
        agent_path="a", tool=TOOL, resource=None, request_id="1", trace_id=None
    )
    assert d.reason_code == "POLICY_UNAVAILABLE" and not d.allowed

    async def unauthorized(req):
        return httpx.Response(401)

    d = await _client(unauthorized).evaluate(
        agent_path="a", tool=TOOL, resource=None, request_id="1", trace_id=None
    )
    assert d.reason_code == "POLICY_AUTH_FAILED"

    async def refused(req):
        raise httpx.ConnectError("refused")

    d = await _client(refused, enforcement_mode="observe").evaluate(
        agent_path="a", tool=TOOL, resource=None, request_id="1", trace_id=None
    )
    assert not d.allowed and d.enforced is False  # observe: caller records would-deny


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("AGENTCONTROL_API_KEY", raising=False)
    c = AgentControlClient(ClientOptions(), framework_name="t")
    assert not c.active and c.transport is None and c.protected("anything") is None
    c.emit(Event(event_type="error"))  # no-op, no exception


def test_kill_switch(monkeypatch):
    monkeypatch.setenv("AGENTCONTROL_ENABLED", "false")
    assert not AgentControlClient(ClientOptions(api_key=KEY), framework_name="t").active


def test_option_validation():
    with pytest.raises(ValueError):
        ClientOptions(api_key=KEY, enforcement_mode="yolo").resolved()
    with pytest.raises(ValueError):
        ClientOptions(api_key=KEY, sample_rate=2).resolved()


def test_redaction():
    s = redact_text(
        "Authorization: Bearer abc.def password=hunter2 sk-abcdefghijklmnopqrstu "
        f"{KEY} card 4111 1111 1111 1111 mail me@x.io"
    )
    for secret in ("abc.def", "hunter2", "sk-abc", KEY, "4111", "me@x.io"):
        assert secret not in s
    assert len(redact_text("y" * 10_000, 100)) == 100
    t0 = time.perf_counter()
    redact_text("a" * 2_000_000 + "@", 512)  # pathological input stays fast (ReDoS guard)
    assert time.perf_counter() - t0 < 0.5
    assert sanitize_label("bad<script>name") == "bad_script_name"
    assert hash_id("x") == hash_id("x") != hash_id("y")


def test_event_wire_rejects_unknown_type():
    with pytest.raises(ValueError):
        Event(event_type="nope").to_wire(
            framework_name="f", framework_version=None, source_name="s"
        )
