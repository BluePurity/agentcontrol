"""Analytics sinks (append-only writers) and the event bus that feeds them.

Ingest path:  SDK -> control-api (validate, derive tenant ids) -> EventBus
  * DirectBus   : local/dev — writes straight to a sink in-process.
  * PubSubBus   : GCP — one Pub/Sub message per accepted batch -> event-writer -> BigQuery.
Delivery is at-least-once end to end; ``event_id`` is stable and reads dedup.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..models import ANALYTICS_COLUMNS, AnalyticsEvent
from .rows import row_to_json

log = logging.getLogger(__name__)

MESSAGE_VERSION = 1


class TransientSinkError(Exception):
    """Retryable failure (Pub/Sub will redeliver)."""


class EventSink(Protocol):
    async def write(self, rows: list[dict[str, Any]]) -> None: ...


class EventBus(Protocol):
    async def publish(self, rows: list[dict[str, Any]], *, organization_id: str, project_id: str) -> None: ...


# ------------------------------------------------------------------ sinks -----------
class PostgresSink:
    def __init__(self, sessionmaker: async_sessionmaker) -> None:
        self._sm = sessionmaker

    async def write(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        payload = [{c: r.get(c) for c in ANALYTICS_COLUMNS} for r in rows]
        async with self._sm() as s:
            await s.execute(insert(AnalyticsEvent), payload)
            await s.commit()


# BigQuery column -> (proto field type, label) ; order defines proto field numbers.
BQ_SCHEMA: list[tuple[str, str]] = [
    ("event_id", "STRING"), ("schema_version", "INT64"), ("event_timestamp", "TIMESTAMP"),
    ("ingested_at", "TIMESTAMP"), ("organization_id", "STRING"), ("project_id", "STRING"),
    ("environment_id", "STRING"), ("installation_id", "STRING"), ("source_type", "STRING"),
    ("framework_name", "STRING"), ("framework_version", "STRING"), ("sdk_version", "STRING"),
    ("agent_uid", "STRING"), ("parent_agent_uid", "STRING"), ("root_run_id", "STRING"),
    ("session_id_hash", "STRING"), ("trace_id", "STRING"), ("span_id", "STRING"),
    ("parent_span_id", "STRING"), ("event_type", "STRING"), ("tool_name", "STRING"),
    ("action", "STRING"), ("decision", "STRING"), ("reason_code", "STRING"), ("status", "STRING"),
    ("model_name", "STRING"), ("duration_ms", "FLOAT64"), ("input_tokens", "INT64"),
    ("output_tokens", "INT64"), ("estimated_cost_usd", "NUMERIC"), ("error_type", "STRING"),
    ("attributes_json", "JSON"),
]


def build_row_message_class() -> Any:
    """Dynamically build a proto2 message matching ``agent_events_v1`` for the Write API."""
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    fdp = descriptor_pb2.FileDescriptorProto(name="agentcontrol_event_row.proto", package="agentcontrol",
                                             syntax="proto2")
    msg = fdp.message_type.add(name="EventRow")
    t = descriptor_pb2.FieldDescriptorProto
    type_map = {"STRING": t.TYPE_STRING, "JSON": t.TYPE_STRING, "NUMERIC": t.TYPE_STRING,
                "INT64": t.TYPE_INT64, "TIMESTAMP": t.TYPE_INT64, "FLOAT64": t.TYPE_DOUBLE}
    for i, (name, bq_type) in enumerate(BQ_SCHEMA, start=1):
        msg.field.add(name=name, number=i, type=type_map[bq_type], label=t.LABEL_OPTIONAL)
    pool = descriptor_pool.DescriptorPool()
    pool.Add(fdp)
    desc = pool.FindMessageTypeByName("agentcontrol.EventRow")
    return message_factory.GetMessageClass(desc)


def row_to_proto_fields(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, bq_type in BQ_SCHEMA:
        v = row.get(name)
        if v is None:
            continue
        if bq_type == "TIMESTAMP":
            ts = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            out[name] = int(ts.astimezone(UTC).timestamp() * 1_000_000)
        elif bq_type == "JSON":
            out[name] = json.dumps(v, separators=(",", ":"), sort_keys=True)
        elif bq_type == "NUMERIC":
            out[name] = str(Decimal(str(v)))
        elif bq_type == "INT64":
            out[name] = int(v)
        elif bq_type == "FLOAT64":
            out[name] = float(v)
        else:
            out[name] = str(v)
    return out


class BigQueryStorageWriteSink:
    """BigQuery Storage Write API, ``_default`` stream (at-least-once, committed on ack)."""

    def __init__(self, project: str, dataset: str, table: str) -> None:
        from google.cloud import bigquery_storage_v1  # type: ignore[import-not-found]
        from google.cloud.bigquery_storage_v1 import types  # type: ignore[import-not-found]
        from google.protobuf import descriptor_pb2

        self._types = types
        self._client = bigquery_storage_v1.BigQueryWriteClient()
        self._stream = f"{self._client.table_path(project, dataset, table)}/streams/_default"
        self._cls = build_row_message_class()
        proto_descriptor = descriptor_pb2.DescriptorProto()
        self._cls.DESCRIPTOR.CopyToProto(proto_descriptor)
        self._schema = types.ProtoSchema(proto_descriptor=proto_descriptor)

    def _append(self, rows: list[dict[str, Any]]) -> None:
        from google.api_core import exceptions as gexc  # type: ignore[import-not-found]

        types = self._types
        proto_rows = types.ProtoRows(serialized_rows=[self._cls(**row_to_proto_fields(r)).SerializeToString()
                                                      for r in rows])
        req = types.AppendRowsRequest(
            write_stream=self._stream,
            proto_rows=types.AppendRowsRequest.ProtoData(writer_schema=self._schema, rows=proto_rows),
        )
        try:
            for resp in self._client.append_rows(iter([req]), timeout=30):
                if resp.row_errors:
                    # Row-level errors are data problems; surface as non-transient.
                    raise ValueError(f"row errors: {[e.message for e in resp.row_errors][:3]}")
                if resp.error and resp.error.code:
                    raise TransientSinkError(f"append error code={resp.error.code}")
                break
        except (gexc.ServiceUnavailable, gexc.DeadlineExceeded, gexc.InternalServerError,
                gexc.TooManyRequests, gexc.Aborted) as exc:
            raise TransientSinkError(str(exc)) from exc

    async def write(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            await asyncio.to_thread(self._append, rows)


class BigQueryInsertAllSink:
    """Legacy streaming inserts fallback (``BQ_WRITE_METHOD=insert_all``)."""

    def __init__(self, project: str, dataset: str, table: str) -> None:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        self._client = bigquery.Client(project=project)
        self._table = f"{project}.{dataset}.{table}"

    def _insert(self, rows: list[dict[str, Any]]) -> None:
        payload = []
        for r in rows:
            j = row_to_json(r)
            j["attributes_json"] = json.dumps(r.get("attributes_json") or {})
            payload.append(j)
        errors = self._client.insert_rows_json(self._table, payload, row_ids=[r["event_id"] for r in rows])
        if errors:
            raise TransientSinkError(f"insert errors: {errors[:3]}")

    async def write(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            await asyncio.to_thread(self._insert, rows)


# ------------------------------------------------------------------ buses -----------
class DirectBus:
    def __init__(self, sink: EventSink) -> None:
        self._sink = sink

    async def publish(self, rows: list[dict[str, Any]], *, organization_id: str, project_id: str) -> None:
        await self._sink.write(rows)


def encode_message(rows: list[dict[str, Any]]) -> bytes:
    return json.dumps({"v": MESSAGE_VERSION, "rows": [row_to_json(r) for r in rows]},
                      separators=(",", ":")).encode()


class PubSubBus:
    def __init__(self, topic: str) -> None:
        from google.cloud import pubsub_v1  # type: ignore[import-not-found]

        self._client = pubsub_v1.PublisherClient(
            batch_settings=pubsub_v1.types.BatchSettings(max_messages=100, max_latency=0.01)
        )
        self._topic = topic

    async def publish(self, rows: list[dict[str, Any]], *, organization_id: str, project_id: str) -> None:
        if not rows:
            return
        fut = self._client.publish(self._topic, encode_message(rows), organization_id=organization_id,
                                   project_id=project_id, count=str(len(rows)), v=str(MESSAGE_VERSION))
        await asyncio.wait_for(asyncio.wrap_future(fut), timeout=10)
