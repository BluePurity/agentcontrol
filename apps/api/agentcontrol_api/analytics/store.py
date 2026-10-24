"""Analytics read stores. Dashboards never query BigQuery from the browser."""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from .queries import BigQueryDialect, PostgresDialect, Query, QueryBuilder, Scope


class AnalyticsStore(Protocol):
    builder: QueryBuilder

    async def fetch(self, q: Query) -> list[dict[str, Any]]: ...


def _jsonable(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, str) and v.startswith("{"):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


class PostgresAnalyticsStore:
    def __init__(self, sessionmaker: async_sessionmaker) -> None:
        self.builder = QueryBuilder(PostgresDialect())
        self._sm = sessionmaker

    async def fetch(self, q: Query) -> list[dict[str, Any]]:
        async with self._sm() as s:
            res = await s.execute(text(q.sql), q.params)
            return [{k: _jsonable(v) for k, v in r._mapping.items()} for r in res]


class BigQueryAnalyticsStore:
    def __init__(self, project: str, dataset: str, table: str, location: str, max_bytes_billed: int) -> None:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        self._bq = bigquery
        self._client = bigquery.Client(project=project, location=location)
        self._max_bytes = max_bytes_billed
        self.builder = QueryBuilder(BigQueryDialect(project, dataset, table))

    def _params(self, params: dict[str, Any]) -> list[Any]:
        bq = self._bq
        out = []
        for name, v in params.items():
            if isinstance(v, datetime):
                out.append(bq.ScalarQueryParameter(name, "TIMESTAMP", v))
            elif isinstance(v, bool):
                out.append(bq.ScalarQueryParameter(name, "BOOL", v))
            elif isinstance(v, int):
                out.append(bq.ScalarQueryParameter(name, "INT64", v))
            else:
                out.append(bq.ScalarQueryParameter(name, "STRING", str(v)))
        return out

    def _run(self, q: Query) -> list[dict[str, Any]]:
        cfg = self._bq.QueryJobConfig(query_parameters=self._params(q.params),
                                      maximum_bytes_billed=self._max_bytes, use_query_cache=True)
        rows = self._client.query(q.sql, job_config=cfg).result(timeout=30)
        return [{k: _jsonable(v) for k, v in dict(r).items()} for r in rows]

    async def fetch(self, q: Query) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._run, q)


def encode_cursor(ts: str, event_id: str) -> str:
    return base64.urlsafe_b64encode(json.dumps([ts, event_id]).encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    ts, eid = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    return datetime.fromisoformat(ts.replace("Z", "+00:00")), str(eid)[:64]


__all__ = ["AnalyticsStore", "BigQueryAnalyticsStore", "PostgresAnalyticsStore", "Scope",
           "decode_cursor", "encode_cursor"]
