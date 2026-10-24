# Architecture

One product with one tenancy model: **organization → project → environment**, plus
installations, agents, tools and policies. Analytics, identity/access and observability
share the same identifiers (`agent_uid`, `trace_id`, `root_run_id`, `event_id`).

## Components

| Component | Runtime | Responsibility | State |
|---|---|---|---|
| `agentcontrol-adk` + `agentcontrol-core` | in the customer's process | discovery, tracing, protected-tool checks, buffered telemetry | in-memory only (bounded) |
| `control-api` | Cloud Run (public) | dashboard API (Firebase ID tokens), SDK API (project keys), policy decisions, ingest validation → Pub/Sub | Cloud SQL Postgres |
| `event-writer` | Cloud Run (private, Pub/Sub push with OIDC) | decode → BigQuery Storage Write API `_default` stream | none |
| `dashboard` | Cloud Run (public) | Next.js UI; HttpOnly session cookie; server-side proxy to the API | none |
| Postgres | Cloud SQL | mutable control plane: users, orgs, projects, environments, keys (hashed), installations, agents, tools, policies + revisions, decisions, audit, security events | |
| BigQuery | `agentcontrol_analytics.agent_events_v1` | append-only facts, partitioned by day and clustered by org/project/agent/type | |

## Request paths

**Telemetry (non-blocking):** the hook builds an `Event` and puts it on a bounded queue
(`put_nowait`; on overflow the event is dropped and counted). A daemon thread batches up to
100 events or 1 s and POSTs `/v1/events/batch`, retrying 429/5xx with jittered backoff. The API
authenticates the key, validates each event strictly, drops non-allowlisted attributes, scrubs
secrets, **derives all tenant ids and `agent_uid` from the key**, and publishes one Pub/Sub
message per batch. It answers 202 only after the publish is acknowledged. The writer writes to
BigQuery; a transient error returns 503 so Pub/Sub redelivers, and a poison message returns
400, which leads to the DLQ after 5 attempts.

**Policy (blocking, protected tools only):** `before_tool_callback` → `POST /v1/policy/evaluate`
with a 750 ms timeout. Any failure, whether timeout, 5xx or auth, yields `DENY` (fail-closed).
In enforce mode the plugin returns a structured denial dict, so ADK never calls the tool handler.

**Discovery:** on the first `before_run_callback` the plugin walks `root_agent.sub_agents` and
`tools` and calls `/v1/discovery/sync`, which upserts the installation, agents in `observed`
state, `configured_sub_agent` relationships and tools, all idempotently. The response carries the
protection config: server-protected tools, glob patterns and the environment mode. Runtime
`transfer_to_agent` events add `runtime_handoff` relationships.

## Local mode

`EVENT_BUS=direct` and `ANALYTICS_BACKEND=postgres` replace Pub/Sub and BigQuery with an
in-process sink and the `analytics_events` table, which is deliberately non-unique on `event_id`
to mimic at-least-once delivery. Analytics SQL is written once (`analytics/queries.py`) against
a small dialect layer, so local and BigQuery queries share their dedup, tenant and time-bound
logic.

## Scalability notes

- The ingest hot path needs one indexed key lookup, cached with a 10 s TTL, and no per-event DB
  writes. Installation heartbeats and handoff upserts are throttled and deduplicated in memory.
- Pub/Sub decouples ingest from BigQuery quotas. The writer scales independently.
- BigQuery queries always carry partition bounds (enforced by `require_partition_filter`), are
  clustered by tenant, run in the backend only, and are capped by `maximum_bytes_billed`. Event
  lists use keyset pagination.
- The DB pool is sized per instance; Terraform derives `max_connections` from the max instance
  count.
- The SDK bounds queue, batch, retries and run-state maps (10k), so a long-lived process cannot
  grow without limit.

## Verified ADK caveats (google-adk 2.13.0)

Hook signatures were checked against `google/adk/plugins/base_plugin.py` and confirmed with a
probe, and the tests now cover them:

- `before_tool_callback` returning a dict **skips the tool handler**, and `after_tool_callback`
  is still invoked with that dict. The plugin marks the span as blocked and doesn't emit
  `tool_finished`.
- After `transfer_to_agent`, the transferring agent's `after_agent_callback` **is not called**.
  Open agent spans are closed at `after_run_callback` with `closed_by=run_end`.
- `callback_context.node_path` (e.g. `procurement_root@1/invoice_agent@1`) is used for span keys;
  the static path (instance suffixes removed) feeds identity.
- `on_tool_error_callback` also fires with `CancelledError` for cancelled parallel calls, which
  are recorded as `status=cancelled`.
- Plugins can't see the `App` at construction time, so discovery happens lazily on the first
  run, using `invocation_context.agent` as the root.
- ADK's own `BigQueryAgentAnalyticsPlugin` exists. Don't enable both against the same table;
  ours adds the shared registry, policy enforcement and the cross-framework envelope.
