# Runbook

| Symptom | Check | Action |
|---|---|---|
| Dashboard shows "No events yet" | `/v1/projects/{id}/onboarding` → `last_event_at`; SDK logs (`agentcontrol` logger) | key set? correct `AGENTCONTROL_API_URL`? `sdk_health` events report drops |
| Events accepted but not in BigQuery | Pub/Sub subscription backlog / oldest unacked age; writer logs | writer 503s → BigQuery quota or permissions; messages in the DLQ → poison (see below) |
| DLQ count > 0 (alert) | `gcloud pubsub subscriptions pull agent-events-dlq-inspect --limit 5` | fix the cause, then replay via a one-off publish to `agent-events`; dedup makes replay safe |
| Protected tools all denied with `POLICY_TIMEOUT` | control-api p95 latency / errors, Cloud SQL CPU and connections | scale the API, check DB connections; temporarily switch the environment to `observe` (audited) |
| Unexpected `UNKNOWN_AGENT` denials | security events | the agent path or app name changed, which creates a new identity; re-run discovery and update policies |
| Suspected key leak | security events, `last_used_at` | revoke in Settings → Keys (effective within 10 s on every instance), issue a new key |
| Analytics query errors "bytes billed" | `BQ_MAX_BYTES_BILLED` | narrow the window; raise the cap deliberately |

**Retention jobs:** `python -m agentcontrol_api.maintenance prune [--dry-run]` deletes
`policy_decisions` older than `POLICY_DECISION_RETENTION_DAYS` (30) and security events older
than 90 days. Schedule it daily, e.g. as a Cloud Run job plus Cloud Scheduler using the
control-api image. BigQuery retention comes from partition expiration (dev 30 days, staging 90).

**Migrations:** `alembic upgrade head` runs as the `db-migrate` Cloud Run job before each
deploy. Migrations must stay backward compatible with the previous API revision (expand, then
contract).

**Deleting a tenant's analytics:** BigQuery rows require DML
(`DELETE ... WHERE organization_id = @org AND event_timestamp >= ...`), which is subject to
streaming-buffer limitations: rows written in the last ~30 minutes can't be deleted yet. Time
travel keeps deleted data for up to 7 days.
