# AgentControl: notes for agents working in this repo

- Spec: `doc/PHASE_1_AGENT_PLATFORM_CLAUDE_CODE.md`. Status and decisions: `TASKS.md`.
- Python workspace (uv, Python 3.12): `packages/agentcontrol_core`, `packages/agentcontrol_adk`,
  `apps/api` (package `agentcontrol_api`), `apps/event_writer`, `apps/example_adk`.
  Dashboard: `apps/web` (Next.js 16. Read `apps/web/AGENTS.md` first; APIs differ from older Next).
- Commands: `scripts/dev.sh`, `scripts/test.sh`, `scripts/lint.sh`, `scripts/smoke_local.sh`.
  Tests need local Postgres (`TEST_DATABASE_URL`, default `agentcontrol_test` over the `/tmp` socket).
- Invariants. Don't break these:
  - Tenant ids and `agent_uid` are derived server-side from the SDK key (`analytics/rows.py`,
    `identity.py`). Never trust client-sent tenant fields.
  - Telemetry never blocks or raises into agent code. Protected-tool checks fail closed.
  - Metadata only by default: new event attributes must be added to `ALLOWED_ATTRIBUTES`.
  - Analytics SQL lives only in `analytics/queries.py`: tenant filter, time bounds, dedup CTE,
    bound params.
  - Changing the event schema means updating `agentcontrol_core/events.py`, `schemas/events.py`,
    `models.AnalyticsEvent` + an Alembic migration, `sinks.BQ_SCHEMA`, `infra/bigquery/*.sql` and
    Terraform. `tests/contracts` enforces agreement.
- New migrations: `cd apps/api && uv run alembic revision --autogenerate -m "..."`.
