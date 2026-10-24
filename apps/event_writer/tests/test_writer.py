"""event-writer: push semantics (ack / retry / dead-letter) and Write API row encoding."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
from agentcontrol_api.analytics.sinks import (
    BQ_SCHEMA,
    TransientSinkError,
    build_row_message_class,
    encode_message,
    row_to_proto_fields,
)
from agentcontrol_writer.main import WriterSettings, create_app

ROW = {
    "event_id": "e1",
    "schema_version": 1,
    "event_timestamp": datetime(2026, 10, 24, 4, 30, tzinfo=UTC),
    "ingested_at": datetime(2026, 10, 24, 4, 30, 1, tzinfo=UTC),
    "organization_id": "o",
    "project_id": "p",
    "source_type": "internal_sdk",
    "event_type": "tool_denied",
    "duration_ms": 12.5,
    "input_tokens": 3,
    "estimated_cost_usd": Decimal("0.000001"),
    "attributes_json": {"mode": "enforce"},
}


class FakeSink:
    def __init__(self, fail: Exception | None = None) -> None:
        self.rows: list[dict] = []
        self.fail = fail

    async def write(self, rows):
        if self.fail:
            raise self.fail
        self.rows.extend(rows)


def envelope(data: bytes, **attrs) -> dict:
    return {
        "message": {
            "data": base64.b64encode(data).decode(),
            "messageId": "m1",
            "attributes": attrs,
        },
        "subscription": "s",
    }


async def post(sink, body) -> httpx.Response:
    app = create_app(WriterSettings(bq_write_method="postgres"), sink=sink)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://w") as c:
        return await c.post("/pubsub/push", json=body)


async def test_valid_message_is_written_and_acked():
    sink = FakeSink()
    r = await post(sink, envelope(encode_message([ROW, ROW]), project_id="p"))
    assert r.status_code == 204 and len(sink.rows) == 2
    assert sink.rows[0]["event_timestamp"] == ROW["event_timestamp"]
    assert sink.rows[0]["estimated_cost_usd"] == Decimal("0.000001")


async def test_transient_failure_returns_503_for_redelivery():
    r = await post(FakeSink(TransientSinkError("bq 503")), envelope(encode_message([ROW])))
    assert r.status_code == 503


async def test_poison_messages_are_nacked_for_dead_lettering():
    sink = FakeSink()
    bad = [
        {"nope": 1},
        envelope(b"not-json"),
        envelope(json.dumps({"v": 99, "rows": []}).encode()),
        envelope(json.dumps({"v": 1, "rows": [{"event_id": "x"}]}).encode()),
        envelope(encode_message([ROW]), project_id="other-tenant"),
        envelope(
            json.dumps(
                {"v": 1, "rows": [{**json.loads(encode_message([ROW]))["rows"][0], "evil": 1}]}
            ).encode()
        ),
    ]
    for body in bad:
        assert (await post(sink, body)).status_code == 400
    assert sink.rows == []


async def test_oidc_check_rejects_missing_token():
    app = create_app(
        WriterSettings(bq_write_method="postgres", push_audience="https://writer"), sink=FakeSink()
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://w") as c:
        r = await c.post("/pubsub/push", json=envelope(encode_message([ROW])))
        assert r.status_code == 403
        r = await c.post(
            "/pubsub/push",
            json=envelope(encode_message([ROW])),
            headers={"Authorization": "Bearer forged"},
        )
        assert r.status_code == 403


def test_storage_write_proto_round_trip():
    cls = build_row_message_class()
    msg = cls(**row_to_proto_fields(ROW))
    parsed = cls.FromString(msg.SerializeToString())
    assert parsed.event_id == "e1" and parsed.duration_ms == 12.5 and parsed.input_tokens == 3
    assert parsed.event_timestamp == int(ROW["event_timestamp"].timestamp() * 1_000_000)
    assert json.loads(parsed.attributes_json) == {"mode": "enforce"}
    assert parsed.estimated_cost_usd == "0.000001"
    assert not parsed.HasField("agent_uid")
    assert [f.name for f in cls.DESCRIPTOR.fields] == [n for n, _ in BQ_SCHEMA]
