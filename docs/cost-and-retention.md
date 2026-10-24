# Cost and retention (Phase 1)

Defaults below are **configuration defaults, not contracts**. All are Terraform variables in
`infra/terraform/environments/<env>/` or app settings in `.env.example`. No prices are stated;
use the GCP pricing calculator for your region and expected volume.

## Retention defaults

| Data | Where | dev | staging | Control |
|---|---|---|---|---|
| Raw agent events | BigQuery `agent_events_v1` partitions | 30 days | 90 days | `bq_partition_expiration_days` |
| Control-plane state (orgs, projects, agents, policies, revisions, audit) | Cloud SQL | kept | kept | app-managed |
| Policy decisions | Cloud SQL `policy_decisions` | 30 days | 30 days | `POLICY_DECISION_RETENTION_DAYS` (app) |
| Cloud SQL backups | Cloud SQL | 7 backups + 7 days PITR logs | 14 backups + 7 days PITR logs | `db_backup_retained_count` |
| Undelivered Pub/Sub messages | `agent-events-writer` subscription | 7 days | 7 days | pubsub module `message_retention` |
| Dead-lettered messages | `agent-events-dlq` topic + `-inspect` subscription | 7 days | 7 days | pubsub module |
| Container images | Artifact Registry | 20 most recent; untagged deleted after 14 days | same | artifact_registry module |
| Build sources | `PROJECT-agentcontrol-build-src` | 7 days | 7 days | stack module |
| Logs | Cloud Logging `_Default` bucket | GCP default | GCP default | log bucket settings (not managed here) |

## Deletion caveats

- **BigQuery partition expiration** deletes whole days of events once they pass the window; there is
  no per-tenant retention. A tenant deletion request needs a `DELETE ... WHERE organization_id = @org
  AND event_timestamp BETWEEN ...` DML (partition filter required). Rows written via the Storage Write
  API may be briefly in the streaming buffer, where DML can't modify them.
- BigQuery **time travel** (default 7 days) and the fail-safe period keep deleted data recoverable
  for a while; that is not "immediate erasure".
- **Cloud SQL backups/PITR** retain deleted rows until the backups age out.
- Telemetry is **metadata only** by default (`attributes_json` is allowlisted; no prompts/outputs).

## Cost drivers and levers

| Driver | What scales it | Levers |
|---|---|---|
| BigQuery storage | events/day × retention | partition expiration; keep attributes small (`MAX_ATTRIBUTE_BYTES`) |
| BigQuery ingestion | bytes written via Storage Write API | batch on the SDK; `BQ_WRITE_METHOD=storage_write` (default) |
| BigQuery query bytes | dashboard usage × time range scanned | mandatory partition bounds, clustering, `BQ_MAX_BYTES_BILLED`, `MAX_LOOKBACK_DAYS` |
| Cloud SQL | instance hours (always on), tier, HA, storage, backups | small tier in dev, ZONAL, stop dev instance when idle |
| Cloud Run | requests, CPU/memory-seconds, min instances | min instances 0, request-based CPU, `*_max_instances` |
| Pub/Sub | message throughput, retention | one message per ingest batch |
| Logging | log volume | structured logs at INFO; avoid per-event logging |

Budget alerts: set `billing_account` and `budget_amount` in tfvars (disabled by default).
