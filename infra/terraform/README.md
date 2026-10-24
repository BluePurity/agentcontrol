# AgentControl GCP infrastructure (Phase 1)

Terraform for the `dev` and `staging` environments. Production is intentionally refused
(`environment` validation in `modules/stack`, root-level checks, and `scripts/deploy_gcp.sh`).

```
infra/
  terraform/
    environments/{dev,staging}/   # one root + one state per environment
    modules/
      stack/                      # composition used by both environments (+ tests/ with mock providers)
      project_services/           # google_project_service for every required API
      service_accounts/           # runtime + deployer identities, project-level grants
      artifact_registry/          # Docker repo + cleanup policy
      cloudsql/                   # Postgres 16, DB, user, generated password
      secrets/                    # Secret Manager secrets/versions + per-secret accessors
      pubsub/                     # agent-events, push sub (OIDC), DLQ, service-agent IAM
      bigquery/                   # dataset + agent_events_v1 (partitioned, clustered)
      cloud_run_service/          # generic v2 service (probes, secrets, Cloud SQL socket)
      cloud_run_job/              # db-migrate job
      monitoring/                 # alert policies (+ optional email channel)
      budget/                     # optional billing budget
  bigquery/
    agent_events_v1.sql           # DDL (PROJECT_ID placeholder)
    dedup_query_template.sql      # parameterized dedup read with mandatory partition bounds
  cloudbuild/
    cloudbuild.yaml               # build/push 3 images -> migrate job -> deploy
    ci.yaml                       # PR checks on Cloud Build (lint, DB-free unit tests, tf, docker build)
```

## What gets created (per environment / project)

| Area | Resources |
|---|---|
| APIs | run, cloudbuild, artifactregistry, sqladmin, bigquery, bigquerystorage, pubsub, secretmanager, iam, iamcredentials, serviceusage, cloudresourcemanager, logging, monitoring, storage, identitytoolkit (+ billingbudgets if a budget is configured) |
| Cloud Run | `control-api` (public), `event-writer` (internal ingress, private), `dashboard` (public), job `db-migrate` |
| Data | Cloud SQL Postgres 16 `agentcontrol-pg` / DB `agentcontrol`; BigQuery `agentcontrol_analytics.agent_events_v1` |
| Messaging | Pub/Sub `agent-events` -> push sub `agent-events-writer` -> DLQ `agent-events-dlq` (+ pull sub `agent-events-dlq-inspect`) |
| Secrets | `agentcontrol-database-url`, `agentcontrol-key-pepper` (no dev-auth secret: cloud uses Firebase auth) |
| Identity | SAs `ac-control-api`, `ac-event-writer`, `ac-dashboard`, `ac-pubsub-push`, `ac-cloudbuild-deployer` |
| Build | Artifact Registry `agentcontrol`, bucket `PROJECT-agentcontrol-build-src` for Cloud Build sources |
| Ops | 4 alert policies, optional email channel, optional budget |

One GCP project per environment is assumed (resource names are not env-prefixed).

### Least-privilege IAM

| Identity | Grants |
|---|---|
| `ac-control-api` | `pubsub.publisher` on topic `agent-events` only; `bigquery.dataViewer` on the dataset; `bigquery.jobUser` on the project (query jobs are project-scoped); `cloudsql.client`; `secretAccessor` on `database-url` and `key-pepper` only; `logging.logWriter`. Also runs `db-migrate`. |
| `ac-event-writer` | `bigquery.dataEditor` on the dataset only (Storage Write API); `secretAccessor` on `key-pepper` (the shared `Settings` guard rejects the dev pepper in staging); `logging.logWriter`. No Cloud SQL (BigQuery mode). |
| `ac-dashboard` | `logging.logWriter` only. No GCP data access; it calls control-api with the user's identity. |
| `ac-pubsub-push` | `run.invoker` on `event-writer` only. |
| `ac-cloudbuild-deployer` | `artifactregistry.writer` on the repo; `run.developer`; `iam.serviceAccountUser` on the three runtime SAs only; `logging.logWriter`; `storage.objectViewer` on the build-source bucket. |
| Pub/Sub service agent | `pubsub.publisher` on the DLQ topic, `pubsub.subscriber` on `agent-events-writer`, `iam.serviceAccountTokenCreator` on `ac-pubsub-push`. |

## Prerequisites

- Terraform >= 1.9 (CI uses 1.15.x), google provider `~> 8.8` (locked in `.terraform.lock.hcl`).
- `gcloud` authenticated as a project owner/admin for the first apply:
  `gcloud auth login && gcloud auth application-default login`.
- Billing enabled on the project.
- Org policy note: `allUsers` invoker on `control-api`/`dashboard` is blocked by the
  `iam.allowedPolicyMemberDomains` (domain-restricted sharing) constraint if your org enforces it.
  Add a project-level exception or front the services with a load balancer + IAP.

## 1. Bootstrap the state bucket (once per environment)

```bash
PROJECT_ID=agentcontrol-dev-123456
gcloud storage buckets create gs://${PROJECT_ID}-tfstate --project=${PROJECT_ID} \
  --location=US --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://${PROJECT_ID}-tfstate --versioning
```

Then uncomment the `backend "gcs"` block in `environments/<env>/backend.tf`, set the bucket,
and run `terraform init -migrate-state`. Until then, state is local (gitignored).

**State contains secrets.** The generated DB password, the assembled `DATABASE_URL` and the
key pepper are `random_password` results / secret versions, so they are in state in plaintext.
Keep the state bucket private (uniform access, public-access prevention, versioning), grant
`storage.objectAdmin` on it only to deployers, and consider CMEK. SDK project keys are never in
Terraform: they're created in the dashboard and stored hashed (HMAC with the pepper) in Postgres.

## 2. Plan / apply per environment

```bash
cd infra/terraform/environments/dev        # or staging
cp terraform.tfvars.example terraform.tfvars   # edit project_id, firebase_web_api_key, ...
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

First apply: leave `image_tag` unset. Services/job are created with the public placeholder
image `us-docker.pkg.dev/cloudrun/container/hello`, because no images exist yet. Cloud Build then
owns image rollouts (`gcloud run deploy --image`), and Terraform ignores image drift
(`lifecycle.ignore_changes`) so a later `apply` never rolls a service back.

Then build and deploy (dry-run by default):

```bash
scripts/deploy_gcp.sh dev               # prints every command
scripts/deploy_gcp.sh dev --apply       # terraform -> cloud build (build, push, migrate, deploy) -> smoke
```

The person running `gcloud builds submit` needs `iam.serviceAccountUser` on
`ac-cloudbuild-deployer` and write access to the build-source bucket.

Offline checks (no credentials needed):

```bash
terraform fmt -check -recursive infra/terraform
terraform -chdir=infra/terraform/environments/dev init -backend=false && terraform -chdir=infra/terraform/environments/dev validate
terraform -chdir=infra/terraform/modules/stack init -backend=false && terraform -chdir=infra/terraform/modules/stack test
```

`terraform test` plans the whole stack against mock providers and asserts the guard rails
(prod refused, BQ location/region compatibility, CORS, push audience, max_connections sizing).

### Region and BigQuery location

`region` (Cloud Run, Cloud SQL, Artifact Registry, Pub/Sub push target) and `bq_location` are
variables; `us-central1` / `US` are **examples**, not requirements. The stack validates
compatibility: `US` only with `us-*`/`northamerica-*` regions, `EU` only with `europe-*`, otherwise
`bq_location` must equal `region`. Check data-residency and customer requirements before choosing.
Changing either after creation replaces the dataset / instance (data loss), so decide up front.

## 3. Firebase Authentication / Identity Platform (manual)

Terraform enables `identitytoolkit.googleapis.com`; provider configuration is a console step:

1. Console -> **Identity Platform** -> Enable (or Firebase console -> add the existing GCP project -> Authentication -> Get started).
2. **Providers**: enable **Email/Password** and **Google** (set the support email for Google).
3. **Settings -> Authorized domains**: add the dashboard host
   (`terraform output -raw dashboard_url`, without `https://`) and any custom domain.
4. **Web config**: Firebase console -> Project settings -> General -> Your apps -> add a Web app,
   copy `apiKey` and `authDomain`. Put `apiKey` in `firebase_web_api_key` (tfvars) and in
   `FIREBASE_WEB_API_KEY` for `scripts/deploy_gcp.sh`. `authDomain` defaults to `PROJECT_ID.firebaseapp.com`.
   These are public identifiers, not secrets. `NEXT_PUBLIC_*` values are inlined at **build** time,
   so Cloud Build passes them as `--build-arg`s to `apps/web/Dockerfile`.
5. control-api only needs `FIREBASE_PROJECT_ID` = the GCP project ID (already set) to verify ID tokens.

If Identity Platform is not enabled, dashboard sign-in fails with a Firebase `CONFIGURATION_NOT_FOUND`
/ `auth/configuration-not-found` error.

## 4. Cloud SQL connectivity decision

**Chosen:** Cloud Run's built-in Cloud SQL connection (the managed Cloud SQL Auth Proxy). Each
service/job that needs the DB mounts `/cloudsql/PROJECT:REGION:INSTANCE` and connects over a unix
socket:

```
DATABASE_URL=postgresql+asyncpg://agentcontrol_app:PASSWORD@/agentcontrol?host=/cloudsql/PROJECT:REGION:agentcontrol-pg
```

The instance has a public IP with **no authorized networks** and `ssl_mode=ENCRYPTED_ONLY`, so the
only path in is the IAM-checked (`roles/cloudsql.client`), TLS-encrypted connector. This avoids a
VPC + Serverless VPC Access/Direct VPC egress in Phase 1. Hardening path: private IP + Direct VPC
egress, IAM database authentication instead of a password, and disabling the public IP.

**Connection budget.** Cloud Run concurrency (80 for control-api) is not the DB limit: each
instance opens at most `DB_POOL_SIZE + DB_MAX_OVERFLOW` (5+5) connections and extra requests wait
on the pool. `max_connections` is computed as
`api_max_instances × (pool + overflow) + one migrate-job pool + headroom (10)` (dev 40, staging 70
with defaults). If you raise `api_max_instances`, make sure the tier can afford the connections
(shared-core tiers are memory-limited).

Defaults: dev `db-g1-small` (shared-core, no SLA), staging `db-custom-1-3840`; both Enterprise
edition, zonal, daily backups + PITR, deletion protection on in staging.

## 5. Pub/Sub push authentication

1. control-api publishes one message per accepted batch to `agent-events`:
   JSON `{"v":1,"rows":[...]}` plus attributes.
2. Subscription `agent-events-writer` pushes to `https://event-writer-…run.app/pubsub/push` with an
   **OIDC token** minted for `ac-pubsub-push`, `audience = https://event-writer-PROJECT_NUMBER.REGION.run.app`
   (the deterministic URL, so the writer can know its own audience without a dependency cycle).
3. Cloud Run IAM validates the token; only `ac-pubsub-push` has `run.invoker`. `event-writer` has
   internal ingress (Pub/Sub push within the same project is treated as internal) and no `allUsers`.
4. The app can re-verify `aud`/`email` via `PUSH_AUDIENCE` / `PUSH_SERVICE_ACCOUNT`.
5. Non-2xx responses are retried with exponential backoff (10s → 600s); after 5 delivery attempts the
   message goes to `agent-events-dlq`. Inspect with
   `gcloud pubsub subscriptions pull agent-events-dlq-inspect --limit=10` (no `--auto-ack`).
   Ack deadline: 60s.

## 6. BigQuery

`agent_events_v1` follows spec 5.2 exactly (schema mirrors `BQ_SCHEMA` in
`apps/api/agentcontrol_api/analytics/sinks.py`): day partitions on `event_timestamp`,
`require_partition_filter = true`, clustering `organization_id, project_id, agent_uid, event_type`,
partition expiration 30 days (dev) / 90 days (staging).

There is **no dedup view**: a view can't take parameters, so it can't force time bounds, and a
`ROW_NUMBER()` inside a view is not guaranteed to prune partitions from outer filters. Reads use the
parameterized template `infra/bigquery/dedup_query_template.sql` (same CTE as the API's
`BigQueryDialect.dedup_cte`).

## 7. Monitoring

| Alert | Condition |
|---|---|
| Cloud Run 5xx ratio | 5xx / all requests > 5% for 5 min, per service |
| control-api p95 latency | p95 `request_latencies` > 2000 ms for 5 min |
| Writer backlog | `oldest_unacked_message_age` on `agent-events-writer` > 600 s for 5 min |
| DLQ not empty | `num_undelivered_messages` on `agent-events-dlq-inspect` > 0 |

Set `alert_email` to attach an email channel. Set `billing_account` **and** `budget_amount` to create
a budget (50/90/100% actual + 100% forecast); the caller needs `billing.budgets.create` on the
billing account.

## 8. Cost drivers

No prices are quoted here; check the current GCP pricing pages / calculator for your region.

- **BigQuery storage**: grows with event volume × retention. Partition expiration (30/90 days) caps
  it; long-term storage pricing applies to partitions untouched for 90 days.
- **BigQuery ingestion**: Storage Write API (`_default` stream) is billed per GB ingested (with a
  monthly free tier); `insert_all` (legacy streaming) is a fallback and is billed differently.
- **BigQuery query bytes**: dashboard queries are on-demand billed per byte scanned. Partition
  filters + clustering keep scans small; `BQ_MAX_BYTES_BILLED` (default 1 GB) caps each query.
- **Cloud SQL instance hours**: the largest fixed cost; billed while the instance runs regardless of
  traffic. Plus storage, backups, and HA (REGIONAL roughly doubles compute).
- **Cloud Run**: request-based billing (CPU only during requests), min instances 0 by default, so
  idle cost is ~0; `min_instances > 0` adds always-on cost. Request count and egress also count.
- **Pub/Sub**: billed by message throughput volume; messages are batched (one per ingest batch).
  DLQ and retention add storage.
- Smaller: Artifact Registry storage (cleanup policy keeps 20 versions), Secret Manager
  versions/access, Cloud Build minutes, Logging ingestion beyond the free allotment.

See `docs/cost-and-retention.md` for retention defaults and deletion caveats.
