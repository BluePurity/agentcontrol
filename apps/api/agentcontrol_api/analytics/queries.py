"""Analytics SQL, written once against a tiny dialect layer (Postgres local / BigQuery).

Every query:
* filters on organization_id AND project_id (tenant isolation),
* bounds event_timestamp (BigQuery partition filter is mandatory),
* reads through a dedup CTE keyed on event_id (ingestion is at-least-once),
* uses bound parameters only; identifiers come from an allowlist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

EVENT_COLUMNS = (
    "event_id", "event_timestamp", "ingested_at", "environment_id", "agent_uid", "parent_agent_uid",
    "root_run_id", "trace_id", "span_id", "parent_span_id", "event_type", "tool_name", "action",
    "decision", "reason_code", "status", "model_name", "duration_ms", "input_tokens", "output_tokens",
    "estimated_cost_usd", "error_type", "attributes_json",
)
FILTERABLE = {"event_type", "agent_uid", "decision", "trace_id", "tool_name", "root_run_id", "status"}


class Dialect:
    name = "base"
    int_type = "BIGINT"

    def param(self, name: str) -> str:
        raise NotImplementedError

    def source(self) -> str:
        raise NotImplementedError

    def dedup_cte(self, where: str) -> str:
        raise NotImplementedError

    def p(self, col: str, q: float) -> str:
        raise NotImplementedError

    def bucket(self, col: str, unit: str) -> str:
        raise NotImplementedError

    def json_str(self, col: str, key: str) -> str:
        raise NotImplementedError


class PostgresDialect(Dialect):
    name = "postgres"

    def param(self, name: str) -> str:
        return f":{name}"

    def source(self) -> str:
        return "analytics_events"

    def dedup_cte(self, where: str) -> str:
        return (f"WITH d AS (SELECT DISTINCT ON (event_id) * FROM {self.source()} WHERE {where} "
                f"ORDER BY event_id, ingested_at DESC)")

    def p(self, col: str, q: float) -> str:
        return f"percentile_cont({q}) WITHIN GROUP (ORDER BY {col})"

    def bucket(self, col: str, unit: str) -> str:
        return f"date_trunc('{unit}', {col})"

    def json_str(self, col: str, key: str) -> str:
        return f"({col}->>'{key}')"


class BigQueryDialect(Dialect):
    name = "bigquery"
    int_type = "INT64"

    def __init__(self, project: str, dataset: str, table: str) -> None:
        for part in (project, dataset, table):
            if not all(c.isalnum() or c in "-_" for c in part):
                raise ValueError("invalid BigQuery identifier")
        self._fq = f"`{project}.{dataset}.{table}`"

    def param(self, name: str) -> str:
        return f"@{name}"

    def source(self) -> str:
        return self._fq

    def dedup_cte(self, where: str) -> str:
        return (f"WITH d AS (SELECT * FROM {self._fq} WHERE {where} "
                f"QUALIFY ROW_NUMBER() OVER (PARTITION BY organization_id, project_id, event_id "
                f"ORDER BY ingested_at DESC) = 1)")

    def p(self, col: str, q: float) -> str:
        return f"APPROX_QUANTILES({col}, 100)[OFFSET({int(q * 100)})]"

    def bucket(self, col: str, unit: str) -> str:
        return f"TIMESTAMP_TRUNC({col}, {unit.upper()})"

    def json_str(self, col: str, key: str) -> str:
        return f"JSON_VALUE({col}, '$.{key}')"


@dataclass
class Scope:
    organization_id: str
    project_id: str
    start: datetime
    end: datetime
    environment_id: str | None = None


@dataclass
class Query:
    sql: str
    params: dict[str, Any] = field(default_factory=dict)


def _cnt(cond: str) -> str:
    return f"SUM(CASE WHEN {cond} THEN 1 ELSE 0 END)"


class QueryBuilder:
    def __init__(self, dialect: Dialect) -> None:
        self.d = dialect

    def _base(self, scope: Scope) -> tuple[str, dict[str, Any]]:
        p = self.d.param
        where = (f"organization_id = {p('org')} AND project_id = {p('proj')} "
                 f"AND event_timestamp >= {p('start')} AND event_timestamp < {p('end')}")
        params: dict[str, Any] = {"org": scope.organization_id, "proj": scope.project_id,
                                  "start": scope.start, "end": scope.end}
        if scope.environment_id:
            where += f" AND environment_id = {p('env')}"
            params["env"] = scope.environment_id
        return self.d.dedup_cte(where), params

    def overview(self, scope: Scope) -> Query:
        cte, params = self._base(scope)
        sql = f"""{cte}
SELECT
  COUNT(DISTINCT CASE WHEN event_type IN ('run_started','run_finished') THEN root_run_id END) AS runs,
  {_cnt("event_type = 'run_finished' AND status = 'error'")} AS failed_runs,
  COUNT(DISTINCT CASE WHEN event_type = 'agent_started' THEN agent_uid END) AS active_agents,
  {_cnt("event_type = 'tool_requested'")} AS tool_calls,
  {_cnt("event_type = 'tool_allowed'")} AS tool_allowed,
  {_cnt("event_type = 'tool_denied' AND decision = 'DENY'")} AS denials,
  {_cnt("event_type = 'tool_denied' AND decision = 'WOULD_DENY'")} AS would_denials,
  {_cnt("event_type = 'error'")} AS errors,
  {_cnt("event_type = 'model_finished'")} AS model_calls,
  SUM(input_tokens) AS input_tokens,
  SUM(output_tokens) AS output_tokens,
  SUM(estimated_cost_usd) AS estimated_cost_usd,
  {_cnt("event_type = 'model_finished' AND input_tokens IS NULL AND output_tokens IS NULL")} AS model_calls_without_usage,
  MAX(event_timestamp) AS last_event_at,
  COUNT(*) AS events
FROM d"""
        return Query(sql, params)

    def latency(self, scope: Scope) -> Query:
        cte, params = self._base(scope)
        sql = f"""{cte}
SELECT event_type, COUNT(*) AS n, {self.d.p('duration_ms', 0.5)} AS p50, {self.d.p('duration_ms', 0.95)} AS p95
FROM d
WHERE event_type IN ('run_finished','model_finished','tool_finished','agent_finished') AND duration_ms IS NOT NULL
GROUP BY event_type"""
        return Query(sql, params)

    def timeseries(self, scope: Scope, unit: str) -> Query:
        if unit not in ("hour", "day"):
            raise ValueError("unit")
        cte, params = self._base(scope)
        b = self.d.bucket("event_timestamp", unit)
        sql = f"""{cte}
SELECT {b} AS bucket,
  COUNT(DISTINCT CASE WHEN event_type IN ('run_started','run_finished') THEN root_run_id END) AS runs,
  {_cnt("event_type = 'tool_requested'")} AS tool_calls,
  {_cnt("event_type = 'tool_denied' AND decision = 'DENY'")} AS denials,
  {_cnt("event_type = 'tool_denied' AND decision = 'WOULD_DENY'")} AS would_denials,
  {_cnt("event_type = 'error'")} AS errors,
  {_cnt("event_type = 'model_finished'")} AS model_calls
FROM d GROUP BY bucket ORDER BY bucket"""
        return Query(sql, params)

    def agents(self, scope: Scope) -> Query:
        cte, params = self._base(scope)
        path = self.d.json_str("attributes_json", "agent_path")
        dur = "CASE WHEN event_type = 'agent_finished' THEN duration_ms END"
        sql = f"""{cte}
SELECT agent_uid,
  MAX({path}) AS agent_path,
  {_cnt("event_type = 'agent_started'")} AS invocations,
  COUNT(DISTINCT root_run_id) AS runs,
  {_cnt("event_type = 'tool_requested'")} AS tool_calls,
  {_cnt("event_type = 'tool_denied' AND decision = 'DENY'")} AS denials,
  {_cnt("event_type = 'tool_denied' AND decision = 'WOULD_DENY'")} AS would_denials,
  {_cnt("event_type = 'error'")} AS errors,
  {_cnt("event_type = 'model_finished'")} AS model_calls,
  SUM(input_tokens) AS input_tokens,
  SUM(output_tokens) AS output_tokens,
  {self.d.p(dur, 0.95)} AS p95_duration_ms,
  MAX(event_timestamp) AS last_event_at
FROM d WHERE agent_uid IS NOT NULL
GROUP BY agent_uid ORDER BY invocations DESC LIMIT 500"""
        return Query(sql, params)

    def tools(self, scope: Scope) -> Query:
        cte, params = self._base(scope)
        dur = "CASE WHEN event_type = 'tool_finished' THEN duration_ms END"
        sql = f"""{cte}
SELECT tool_name,
  {_cnt("event_type = 'tool_requested'")} AS calls,
  {_cnt("event_type = 'tool_allowed'")} AS allowed,
  {_cnt("event_type = 'tool_denied' AND decision = 'DENY'")} AS denials,
  {_cnt("event_type = 'tool_denied' AND decision = 'WOULD_DENY'")} AS would_denials,
  {_cnt("event_type = 'tool_finished' AND status IN ('error','error_result','cancelled')")} AS errors,
  {self.d.p(dur, 0.95)} AS p95_duration_ms,
  MAX(event_timestamp) AS last_event_at
FROM d WHERE tool_name IS NOT NULL
GROUP BY tool_name ORDER BY calls DESC LIMIT 500"""
        return Query(sql, params)

    def events(self, scope: Scope, *, filters: dict[str, str], cursor: tuple[datetime, str] | None,
               limit: int) -> Query:
        cte, params = self._base(scope)
        p = self.d.param
        clauses = ["1=1"]
        for i, (col, value) in enumerate(sorted(filters.items())):
            if col not in FILTERABLE:
                raise ValueError(f"filter {col!r} not allowed")
            clauses.append(f"{col} = {p(f'f{i}')}")
            params[f"f{i}"] = value
        if cursor is not None:
            clauses.append(f"(event_timestamp < {p('cts')} OR (event_timestamp = {p('cts')} AND event_id < {p('cid')}))")
            params["cts"], params["cid"] = cursor
        params["lim"] = limit + 1
        sql = f"""{cte}
SELECT {", ".join(EVENT_COLUMNS)} FROM d WHERE {" AND ".join(clauses)}
ORDER BY event_timestamp DESC, event_id DESC LIMIT {p('lim')}"""
        return Query(sql, params)

    def trace(self, scope: Scope, trace_id: str, limit: int = 2000) -> Query:
        cte, params = self._base(scope)
        p = self.d.param
        params["trace"] = trace_id
        params["lim"] = limit
        sql = f"""{cte}
SELECT {", ".join(EVENT_COLUMNS)} FROM d WHERE trace_id = {p('trace')}
ORDER BY event_timestamp ASC, ingested_at ASC, event_id ASC LIMIT {p('lim')}"""
        return Query(sql, params)

    def denial_breakdown(self, scope: Scope, limit: int = 50) -> Query:
        """Denials grouped by decision/reason/tool/agent (feeds the insights engine)."""
        cte, params = self._base(scope)
        p = self.d.param
        params["lim"] = limit
        path = self.d.json_str("attributes_json", "agent_path")
        sql = f"""{cte}
SELECT decision, reason_code, tool_name, {path} AS agent_path, COUNT(*) AS n, MAX(event_timestamp) AS last_at
FROM d WHERE event_type = 'tool_denied'
GROUP BY decision, reason_code, tool_name, agent_path ORDER BY n DESC LIMIT {p('lim')}"""
        return Query(sql, params)

    def sdk_drops(self, scope: Scope) -> Query:
        cte, params = self._base(scope)
        drop = self.d.json_str("attributes_json", "dropped_queue_full")
        fail = self.d.json_str("attributes_json", "dropped_send_failed")
        sql = f"""{cte}
SELECT COUNT(*) AS reports,
  MAX(CAST({drop} AS {self.d.int_type})) AS dropped_queue_full,
  MAX(CAST({fail} AS {self.d.int_type})) AS dropped_send_failed
FROM d WHERE event_type = 'sdk_health'"""
        return Query(sql, params)

    def runs(self, scope: Scope, limit: int) -> Query:
        cte, params = self._base(scope)
        p = self.d.param
        params["lim"] = limit
        path = self.d.json_str("attributes_json", "agent_path")
        sql = f"""{cte}
SELECT trace_id, MAX(root_run_id) AS root_run_id, MIN(event_timestamp) AS started_at,
  MAX(CASE WHEN event_type = 'run_finished' THEN duration_ms END) AS duration_ms,
  MAX(CASE WHEN event_type = 'run_finished' THEN status END) AS status,
  MAX(CASE WHEN event_type = 'run_started' THEN {path} END) AS root_agent_path,
  COUNT(DISTINCT agent_uid) AS agents,
  {_cnt("event_type = 'tool_requested'")} AS tool_calls,
  {_cnt("event_type = 'tool_denied' AND decision = 'DENY'")} AS denials,
  {_cnt("event_type = 'tool_denied' AND decision = 'WOULD_DENY'")} AS would_denials,
  {_cnt("event_type = 'error'")} AS errors
FROM d WHERE trace_id IS NOT NULL
GROUP BY trace_id ORDER BY started_at DESC LIMIT {p('lim')}"""
        return Query(sql, params)
