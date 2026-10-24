# Phase 1 Engineering Specification — Unified AI Agent Intelligence & Control Platform

**Audience:** Claude Code implementation agent and product engineering team  
**Status:** Build-ready Phase 1 specification  
**Date:** 2026-10-24  
**Platform:** Google Cloud Platform (GCP)  
**First integration:** Google Agent Development Kit (ADK), Python  
**Analytics warehouse:** Google BigQuery  
**Working codename:** AgentControl (placeholder; keep name configurable)

> **Claude Code: Build this as a working repository, not a design-only exercise.** Follow the implementation order, complete tests, run them, and produce deployable infrastructure and documented commands. Do not falsely claim deployment, GCP resources, or real credentials exist. If cloud credentials are absent, finish local mode, Terraform, smoke tests, and exact deployment commands. Record any unverified cloud steps as TODOs.

---

## 0. Product goal and architectural boundaries

Build **one SaaS platform** combining:

1. **Analytics:** Which registered/instrumented agents ran, which tasks/actions were attempted, usage, token/cost estimates where available, execution outcomes, and patterns over time.
2. **Identity and access:** Who owns each agent, parent/sub-agent lineage, tool inventory, explicit permissions and pre-tool allow/deny enforcement.
3. **Observability:** Trace each agent run, sub-agent handoff, model call, tool attempt/result, decision, error and latency, linked through trace/run/event identifiers.

The overall product will eventually also ingest **external AI traffic to customer websites/APIs**. That is a future integration path under the same identity/event model, **not a second product**. Phase 1 implements Google ADK *internal agents only*; define compatible `source_type` and source interfaces so website/API traffic can be added later. Do **not** claim to identify third-party agents, inspect hidden external-agent reasoning, or determine visitor intent in Phase 1.

### Phase 1 success statement

A developer adds our Python ADK SDK/plugin to an existing Google ADK app with minimal code. The platform discovers observable agents/tools, captures execution traces and structured usage events, enforces an explicit tool policy on a protected action, streams sanitized events to BigQuery, and displays per-organization agent analytics and correlated activity in a secure web dashboard.

### Explicit constraints

- **One platform, one product, one organization/project model**, not three independent analytics/identity/observability apps.
- **Google Cloud only** for hosted infrastructure; development locally via emulators/mocks where practical.
- **Google ADK first.** SDK core must be framework-neutral for future LangGraph/CrewAI, but do not implement those integrations in Phase 1.
- **BigQuery is the system of record for analytics/event facts**, not an OLTP datastore for organizations, API keys, policy rules or mutable agent registry data.
- Use **Cloud SQL PostgreSQL** for operational entities, **BigQuery** for append-only event analytics, **Pub/Sub** for asynchronous transport, **Cloud Run** for services, **Secret Manager** for secrets, **Artifact Registry** for images, **Cloud Build** for CI/CD, and **Terraform** for provisioned cloud resources.
- SDK must not send raw prompts, tool arguments, model responses, access tokens, passwords or credentials by default. Send metadata by default; explicit opt-in for additional fields with redaction and size limits.
- **No custom VAID cryptography** and no dependency on private SYNTHERA APIs. VAID integration is **future/optional**; Phase 1 identities are platform-registered records linked to trusted SDK/client project credentials. Do not call them cryptographically verifiable cross-org agent identities.
- **No production payments, no banking/ERP integrations, no compliance certification claims.** Demo agents and tools are synthetic.
- Cloud costs are variable; use low-cost defaults and document budgets and expected query/ingestion drivers, without inventing cost amounts.

---

## 1. Phase 1 scope

### Must ship

**Developer integration**
- Publishable Python package structure with `agentcontrol-core` and `agentcontrol-adk` (package naming is provisional).
- `AgentControlPlugin` using supported Google ADK `BasePlugin` lifecycle hooks; minimal setup in one `App(plugins=[...])` (follow the installed ADK version, not guessed signatures).
- Automatic instrumentation of agent starts/ends, observable parent/sub-agent transitions, model calls, tool calls, errors and result/status metadata; stable identifiers and trace correlation.
- At startup, support best-effort static discovery of root/sub-agent tree and configured tools; runtime events supplement discovery.
- Async buffered event batching with bounded queue, retries with jitter, configurable sampling and safe shutdown flush. No network call in a model/tool hot path for telemetry.

**Identity and policy**
- Organization → project → environment → agent registry, tool inventory and explicit policy rules.
- Agents registered/discovered in *observed* state; no permissions silently granted on discovery.
- Per-project SDK ingest token, sent over TLS, stored hashed server-side, scoped to ingest/project only; rotation and revocation.
- Agent identity derived from a trusted registered application installation plus framework agent path. Client-provided names alone are untrusted hints. Define `agent_uid` deterministically from project/environment/installation/qualified agent path, with collisions addressed by stable source IDs.
- Rules of the form `agent_id + tool/action + optional resource-pattern -> allow|deny`; **deny by default for explicitly protected tools**, configurable audit-only mode for initial rollout. Unknown tools are never automatically allowed *when enforcement is enabled for that tool group*.
- Pre-tool interception with a structured denial response. No protected tool handler should run after denial.
- Authorization decision returned by backend for online mode; **availability model must be explicit**: deny if remote policy is unavailable for protected actions, with bounded timeout; observational/non-protected tools continue. Optionally support a short-lived signed policy snapshot later, not required in v1.
- Server remains authoritative for policy evaluations. Never let an agent's natural-language instruction or tool args set its own permissions.
- SDK-only enforcement is an integration safeguard, **not a hard security boundary** against developers deliberately bypassing SDK. Document that hard enforcement belongs at protected service/API gateway.

**Telemetry and analytics**
- Versioned event envelope for `agent_discovered`, `agent_started`, `agent_finished`, `agent_handoff`, `model_started`, `model_finished`, `tool_requested`, `tool_allowed`, `tool_denied`, `tool_finished`, `error`, `run_finished`.
- Ingestion API validates tenant/project credentials, caps payloads, sanitizes fields, enqueues to Pub/Sub; sends accepted/rejected counts with deterministic handling of invalid event batches.
- A separate Pub/Sub subscriber/worker writes to partitioned and clustered BigQuery via **BigQuery Storage Write API default stream** where supported (at-least-once); preserve stable `event_id` and expose deduplicated read views. Do not promise exactly-once delivery.
- Dashboard: overview metrics, agent registry/tree, agent detail, permissions editor, event timeline/trace detail, tool inventory, denial log, 24h/7d/30d filters, project/environment selectors, error/empty/loading states.
- Backfill-free Phase 1: data begins after integration; show clear “No events yet” onboarding.
- Multi-tenant isolation enforced in every API and SQL query, authenticated dashboard users with organization role checks.

**Operations**
- Local development with FastAPI, Postgres, a fake/in-memory Pub/Sub transport and BigQuery query/ingest repositories (fixtures); optional real BigQuery integration for staging.
- Terraform for dev/staging environment, minimal service accounts, IAM, Cloud Run, Cloud SQL, Pub/Sub topic + subscription + DLQ, BigQuery dataset/tables/views, Secret Manager, Artifact Registry and Cloud Build as needed.
- GitHub/Cloud Build deployment configuration, local quality gates and smoke-test scripts.
- Sample Google ADK application with a root coordinator, invoice child agent and auditor child agent, and deterministic mock tools.

### Explicitly not Phase 1

- External website/AI crawler detection, browser JS snippet, Cloudflare integration or agent-origin attribution.
- Production SSO/SAML, SCIM, cross-organization federation, full VAID issuing/verifying, delegated cryptographic certificates, PKI, KMS-managed agent key lifecycle.
- LangGraph, CrewAI, Node/TypeScript SDKs.
- AI-driven intent inference from private prompts, replayable prompt storage, LLM-based permission decisions.
- Production-grade distributed tracing of services outside instrumented agent apps, full cost accounting or billing.
- Enterprise policy-as-code engine or approvals workflow; no runtime arbitrary code execution in policies.
- Automatic modification of deployed agents from dashboard, arbitrary remote code execution, secrets readback.

---

## 2. Architecture

```text
CUSTOMER'S GOOGLE ADK APP
  root_agent -> invoice_agent / auditor_agent -> tools
     |             |
     +-- AgentControlPlugin (Python ADK SDK)
             |-- lifecycle hooks & metadata-only events
             |-- before_tool policy enforcement (bounded remote call)
             |-- buffered async telemetry / retries
             |
             +---- HTTPS /v1/events/batch ------------+
             +---- HTTPS /v1/policy/evaluate --------+ |
             +---- HTTPS /v1/discovery/sync --------+| |
                                                    || |
GCP                                                 || |
  Cloud Run: Control API (FastAPI) <------------------+++ 
       |                     |
       | auth/registry/policy| validated telemetry
       v                     v
  Cloud SQL Postgres      Pub/Sub topic
  (mutable control plane)     |
                              v
                       Cloud Run worker
                       (push subscription,
                        authenticated OIDC)
                              |
                              v
                      BigQuery raw events
                              |
                         dedup views
                              |
  Cloud Run: Next.js dashboard -> Control API -> BigQuery read-only queries
  Cloud Monitoring / Logging; Secret Manager; Terraform / Cloud Build
```

### GCP service separation

- `control-api` (Cloud Run, FastAPI): dashboard APIs, login/session handling, org/project membership, agent/tool registry, policies, event ingestion and policy decisions. Route groups with different auth dependencies.
- `event-writer` (Cloud Run, FastAPI push endpoint): private invocation, verifies Pub/Sub push OIDC via Cloud Run IAM, validates schema/version and writes to BigQuery; retries transient failures with correct non-2xx response; DLQ for poison messages.
- `dashboard` (Cloud Run, Next.js): frontend plus server-side auth/session handling; calls API with user identity. Never expose privileged BigQuery or Cloud SQL credentials to browser.
- `postgres` (Cloud SQL PostgreSQL): relational control-plane entities only.
- `bigquery` analytics dataset: events, deduped view, aggregate query views (or scheduled rollups only if query costs justify).

### Region and environment

Use `us-central1` as a **configurable initial example**, not a fixed requirement. Set `GCP_REGION`, `BQ_LOCATION` and Cloud SQL region consistently and validate regional compatibility, data residency and customer requirements before deployment. Terraform separate `dev` and `staging` variables/workspaces; prevent accidental production provisioning.

---

## 3. Monorepo layout

```text
agentcontrol/
  README.md
  CLAUDE.md
  docs/
    architecture.md
    event-schema.md
    auth-and-tenancy.md
    policy-semantics.md
    cost-and-retention.md
    runbook.md
  packages/
    agentcontrol_core/         # Python transport/types/batching/retries
    agentcontrol_adk/          # ADK BasePlugin, discovery, policy hooks
  apps/
    api/                       # FastAPI control plane
      app/api/v1/
      app/models/
      app/services/
      app/repositories/
      app/security/
      migrations/
    event_writer/              # Pub/Sub -> BigQuery
    web/                       # Next.js / TypeScript dashboard
    example_adk/               # synthetic root + subagents + mock tools
  infra/
    terraform/
      modules/
      environments/dev/
      environments/staging/
    cloudbuild/
  tests/
    contracts/
    integration/
    e2e/
  scripts/
    dev.sh
    lint.sh
    test.sh
    seed_demo.py
    smoke_local.sh
    smoke_gcp.sh
  .env.example
  .gitignore
```

Use Python 3.12 unless a chosen SDK version requires otherwise, `uv` with lockfiles, Pydantic v2, SQLAlchemy 2 + Alembic, pytest/pytest-asyncio, Ruff and mypy; Next.js App Router + TypeScript + a consistent component system. Pin actual compatible versions and explain deviations in README.

---

## 4. Developer-facing SDK interface

Target simple integration (the following package and constructor are **to be implemented by Claude**, not claimed to exist):

```python
import os
from google.adk.apps import App
from google.adk.runners import Runner
from agentcontrol_adk import AgentControlPlugin

root_agent = build_root_agent()

plugin = AgentControlPlugin(
    api_url=os.environ["AGENTCONTROL_API_URL"],
    project_key=os.environ["AGENTCONTROL_PROJECT_KEY"],
    environment="dev",
    enforcement_mode="enforce",  # 'observe' or 'enforce'
    protected_tools=["execute_payment"],
    capture_content=False,
)

app = App(name="invoice_demo", root_agent=root_agent, plugins=[plugin])
runner = Runner(app=app, session_service=build_session_service())
```

**ADK version caveat:** Verify the installed ADK's `App`, `Runner`, `BasePlugin` and callback parameter signatures from official docs and source before implementing; use supported plugin registration and write a live compatibility test. The sample is the desired external API, not copy-paste proof that every version works.

### Callback behavior

- `before_agent_callback`: record start / determine trusted qualified agent path and trace context.
- `after_agent_callback` / agent error: completion/status/elapsed time.
- `before_model_callback`, `after_model_callback`, model error: latency; model ID; supported token usage if exposed (null otherwise); **no content by default**.
- `before_tool_callback`: derive stable agent identity and action; call policy API only when tool is marked protected; return a structured denial dict to stop handler; record request and decision. Asynchronous hooks must honor installed SDK contracts.
- `after_tool_callback` / tool error: record duration and result status, no raw content.
- `on_event_callback`: assist with observed handoff/agent correlation where supported.
- `before_run_callback` / `after_run_callback`: root run spans and flush scheduling (no indefinite blocking).
- If a hook lacks data to claim true parentage, mark relationship as `observed`/`inferred`, not verified; static `sub_agents` config and runtime handoffs are different concepts.

### SDK behavior requirements

- Context propagation must be concurrency-safe (`contextvars` or explicit run context; do not share mutable global current agent).
- No PII/secrets in emitted events. Sanitize any user-provided labels, names and URLs; hash high-cardinality sensitive identifiers as appropriate.
- SDK generates UUIDv7/UUID4 stable event IDs, monotonic duration from process clocks and UTC timestamps. Event payload fields must be deterministic and JSON serializable.
- Telemetry queue capacity configurable (default e.g. 1,000), max batch 100, batch interval 1s, per-request timeout 2s; defaults can be tuned after load tests. Drop with local counter/log on overflow; do not block agent. Flush best-effort at shutdown with bounded deadline.
- Short retries with exponential backoff/jitter for 429/5xx; no infinite loop; no retry for 4xx except documented transient cases. Guard against unbounded memory.
- Telemetry failures must not affect execution. Protected policy checks use a separate short timeout and fail-closed semantics, with explicit disabled/observe mode.
- Capture no raw agent outputs, prompts, API keys, auth headers, tool arguments, payment details or cookies in default mode.
- Emit events with `sdk_version`, `framework_name=google_adk`, `framework_version`, `source_type=internal_sdk` and `schema_version=1`.
- Local test harness validates behavior with two simultaneous runs and interleaved sub-agent tool calls.

---

## 5. Data model

### 5.1 Postgres control plane (minimum tables)

Every tenant-owned record must have an `organization_id` or be reachable only through an enforced tenant-scoped relationship.

- `users(id, external_subject, email, created_at)` — user auth via Google Identity Platform/Firebase Auth (choose one, document choice); verify identity server-side. For the MVP choose **Firebase Authentication / Google Identity Platform** email/password + Google sign-in if available; use verified ID tokens to map users to organization memberships, never trust a user-selected org header.
- `organizations(id, name, created_at)`
- `memberships(user_id, organization_id, role)` roles `owner`, `admin`, `viewer` (policy edits owner/admin only)
- `projects(id, organization_id, name, created_at)`
- `environments(id, project_id, name)` (`dev`, `staging`, `production` names as labels)
- `sdk_credentials(id, project_id, key_prefix, key_hash, status, created_at, expires_at, revoked_at, last_used_at)`
- `installations(id, project_id, environment_id, source_name, created_at, last_seen_at)`
- `agents(id, organization_id, project_id, environment_id, installation_id, agent_uid, display_name, framework, first_seen_at, last_seen_at, status)`
- `agent_relationships(parent_agent_id, child_agent_id, relation_type, evidence_source)`
- `tools(id, project_id, tool_key, display_name, discovered_at, protected_by_default)`
- `agent_tools(agent_id, tool_id, discovered_at)`
- `policies(id, organization_id, project_id, environment_id, agent_id nullable, tool_key, action, resource_pattern nullable, effect, enabled, priority, created_at, updated_at)`
- `policy_decisions(id, organization_id, project_id, event_id, agent_id, action, resource_key_hash nullable, decision, reason_code, policy_id nullable, created_at)` — operational security record (keep bounded TTL/retention); also emit sanitized analytics event.

Unique indexes on tenant-scoped identities. Foreign keys and checks for cross-tenant mismatch. Favor explicit relationships over encoded strings. Use Alembic migrations, seeds and repository services, not direct SQL in HTTP handlers.

### 5.2 BigQuery event schema

Create dataset `agentcontrol_analytics` with table `agent_events_v1`:

```sql
CREATE TABLE IF NOT EXISTS `PROJECT_ID.agentcontrol_analytics.agent_events_v1` (
  event_id STRING NOT NULL,
  schema_version INT64 NOT NULL,
  event_timestamp TIMESTAMP NOT NULL,
  ingested_at TIMESTAMP,
  organization_id STRING NOT NULL,
  project_id STRING NOT NULL,
  environment_id STRING,
  installation_id STRING,
  source_type STRING NOT NULL,
  framework_name STRING,
  framework_version STRING,
  sdk_version STRING,
  agent_uid STRING,
  parent_agent_uid STRING,
  root_run_id STRING,
  session_id_hash STRING,
  trace_id STRING,
  span_id STRING,
  parent_span_id STRING,
  event_type STRING NOT NULL,
  tool_name STRING,
  action STRING,
  decision STRING,
  reason_code STRING,
  status STRING,
  model_name STRING,
  duration_ms FLOAT64,
  input_tokens INT64,
  output_tokens INT64,
  estimated_cost_usd NUMERIC,
  error_type STRING,
  attributes_json JSON
)
PARTITION BY DATE(event_timestamp)
CLUSTER BY organization_id, project_id, agent_uid, event_type
OPTIONS (require_partition_filter = TRUE);
```

**Placeholder note:** Terraform or migrations must substitute a validated GCP project ID before execution. Use BigQuery SQL parameters and allowlisted column names; never interpolate user-controlled SQL into queries. Timestamp queries must include partition bounds; return UTC and format in UI.

- `attributes_json`: allowlisted **metadata only**, max serialized bytes and no secrets or raw prompts.
- Stable `event_id` generated once at source and reused for retries.
- Use an authorized BigQuery **deduplicated view** (`ROW_NUMBER() OVER (PARTITION BY organization_id, project_id, event_id ORDER BY ingested_at DESC)` and `QUALIFY = 1`) for counts; ensure queries against partitioned source always constrain time and support `require_partition_filter`. If a view cannot safely enforce dynamic partition bounds, use a documented parameterized query template with de-dup CTE instead. Test BigQuery SQL in staging; don't assume materialized-view compatibility.
- BigQuery ingestion is at-least-once: test retries and duplicate records, then prove counts from dedup reads are accurate.
- Raw events may arrive out of order; UI orders by event time and uses ingest time as tie-breaker.
- Initial retention: configurable 30 days in dev and 90 days in staging; choose partition expiration via Terraform, documented as defaults, not contracts.

### 5.3 Canonical event envelope example

```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "schema_version": 1,
  "event_timestamp": "2026-10-24T04:30:00Z",
  "source_type": "internal_sdk",
  "framework_name": "google_adk",
  "sdk_version": "0.1.0",
  "agent_uid": "hashed-or-deterministic-qualified-id",
  "parent_agent_uid": null,
  "root_run_id": "run-001",
  "trace_id": "trace-001",
  "span_id": "span-003",
  "parent_span_id": "span-002",
  "event_type": "tool_denied",
  "tool_name": "execute_payment",
  "action": "payment.execute",
  "decision": "DENY",
  "reason_code": "MISSING_PERMISSION",
  "status": "blocked",
  "duration_ms": 12.5,
  "attributes": {"resource_type": "invoice"}
}
```

`organization_id`, `project_id`, `environment_id`, `installation_id`, `ingested_at` must be **derived/overridden server-side** from the authenticated project credential; never trust tenant IDs sent by SDK. Validate `event_type`, types, lengths and timestamps; reject invalid timestamps outside a configurable skew window or mark them consistently.

---

## 6. API contract (v1)

### Authentication rules

- Dashboard endpoints: verified Firebase/Identity Platform ID token (or secure server session created from it); look up membership by user ID; authorize all org/project access server-side.
- SDK event/discovery endpoints: bearer project ingest credential, project-scoped; store only a salted/secure hash with a prefix for lookup; token shown only once; rotate/revoke; rate-limit and cap batches.
- Policy endpoint: a **distinct permission/scope** from ingest. Project ingestion keys must not grant dashboard reads or policy modification. For v1, support same installation-auth mechanism with narrow `policy:evaluate` capability only if explicitly issued, or issue a dedicated scoped token. Document chosen approach and test privilege boundaries.
- Internal worker endpoint: require authenticated Pub/Sub push service account OIDC and Cloud Run Invoker; never expose unauthenticated writer endpoint.

### Core endpoints

```text
POST   /v1/events/batch                  # SDK, body {events: [...]}
POST   /v1/discovery/sync                # SDK, agents/tools/relationships
POST   /v1/policy/evaluate              # SDK, synchronous (protected actions)
GET    /v1/me                           # dashboard user
GET    /v1/organizations
POST   /v1/organizations
GET    /v1/organizations/{org_id}/projects
POST   /v1/organizations/{org_id}/projects
POST   /v1/projects/{project_id}/keys    # one-time key disclosure
POST   /v1/projects/{project_id}/keys/{key_id}/revoke
GET    /v1/projects/{project_id}/agents
GET    /v1/projects/{project_id}/agents/{agent_id}
GET    /v1/projects/{project_id}/tools
GET    /v1/projects/{project_id}/policies
POST   /v1/projects/{project_id}/policies
PATCH  /v1/projects/{project_id}/policies/{id}
DELETE /v1/projects/{project_id}/policies/{id}
GET    /v1/projects/{project_id}/analytics/overview?from=&to=&environment=
GET    /v1/projects/{project_id}/analytics/agents?from=&to=
GET    /v1/projects/{project_id}/analytics/events?from=&to=&cursor=
GET    /v1/projects/{project_id}/traces/{trace_id}?from=&to=
GET    /healthz
```

### Policy evaluation semantics

Input (validated server-side) includes a `registered agent_uid` scoped to installation/project, tool/action, resource-type and resource identifier (hash/redacted for logging), and a request ID. Source identity and project scope resolved from trusted key. In v1, SDK installation identity is **not proof against client compromise or forgery**. Explicitly document threat model.

Return:

```json
{
  "decision_id": "uuid",
  "decision": "DENY",
  "reason_code": "MISSING_PERMISSION",
  "reason": "This agent cannot execute payments.",
  "policy_id": null,
  "policy_version": 3,
  "expires_at": "2026-10-24T04:31:00Z"
}
```

Policy order: validate project/installation/agent registration → verify tool/action is protected → explicit deny overrides allow → allow only when explicit matching rule exists → otherwise deny. Tool `resource_pattern` must be safe and deterministic (e.g. simple glob with escaped syntax, no arbitrary user regex). Observe mode emits `would_deny` but lets execution continue; dashboard makes it unambiguous that the tool was not actually blocked in this mode. Enforce mode returns short-circuit denial to ADK.

---

## 7. Dashboard design (one app)

### Screens

1. **Onboarding:** create org/project, environment, generate project key, install SDK snippet, run example, confirm first event received.
2. **Overview:** total runs, active observed agents, tool calls, deny count, error rate, latency percentiles (where measurable), model tokens where reported; date/time, project and environment filters.
3. **Agents:** tree + list; root/sub-agent relationships; first/last seen; framework; attached tools; observed vs configured state.
4. **Agent detail:** identity metadata, parent/children, tool permissions, run charts, last 50 events; explicit labels for observed identity vs verified identity.
5. **Traces:** filterable runs, timeline of agents/models/tools, correlation IDs and durations; error/denied markers; no prompt bodies by default.
6. **Policies:** protected tools and allow/deny rules, audit vs enforce toggle, rule change confirmation; warn of production impact.
7. **Security events:** denied attempts, unknown identity, expired/revoked project key attempts (safely logged), policy decision reasons.
8. **Project settings:** keys rotate/revoke, environment, SDK setup, data-retention notice.

### UX requirements

- One navigation and consistent project filter across analytics, identity and observability.
- Explain data limitations: “Observed via SDK”, “Not cryptographically verified”, “Model usage unavailable”, “No agent events yet.”
- Time-series and tables use backend queries; never query BigQuery from the browser.
- Event list paginated and time-bounded; enforce pagination caps and configurable lookback maxima to guard BigQuery costs.
- Accessible forms, clear destructive-confirmation dialogs and responsive design.

---

## 8. Google Cloud infrastructure and security

### Terraform modules / resources

- APIs: Cloud Run, Cloud Build, Artifact Registry, Cloud SQL Admin, BigQuery, Pub/Sub, Secret Manager, IAM, Service Usage, Logging/Monitoring.
- Artifact Registry Docker repository.
- Cloud Run services: `control-api`, `dashboard`, `event-writer` with separate service accounts and least privilege.
- Cloud SQL Postgres with private or controlled connector access; configure Cloud SQL connection pool limits carefully for Cloud Run concurrency. Keep DB password in Secret Manager and protect database connectivity.
- Pub/Sub `agent-events` topic, `agent-events-writer` push subscription with authenticated OIDC and DLQ, retry policy and monitored dead-letter metrics. Verify Pub/Sub publisher/service agent IAM requirements.
- BigQuery dataset, raw event table, authorized dedup logic/query templates, partition expiration; writer service account with only intended dataset write privileges and query service account with read/job privileges. Respect BigQuery job creation IAM separation.
- Firebase Authentication/Identity Platform setup instructions (some console prerequisites may need manual steps; scripts should fail clearly if missing).
- Secret Manager: DB credentials, API app secrets; SDK project keys stored hashed in Postgres, not hardcoded in Terraform state.
- Cloud Logging structured application logs, Cloud Monitoring error/latency/backlog alerts and basic budget alert instructions.
- Terraform remote backend in GCS only after bootstrapping backend bucket; avoid baking secrets into state. Separate state per environment.

### Security checklist

- HTTPS only; Cloud Run Invoker and ingress appropriate for public dashboard/auth endpoints vs private worker.
- Authn/authz enforced backend for every route; negative tests cross-org read/write and project-token misuse.
- CORS allowlist, CSRF strategy if cookies are used, secure SameSite/HttpOnly session cookies, rate limiting, request size limits and input validation.
- No raw agent prompts or tool outputs by default; strip auth headers and secret patterns from logs.
- Service accounts least privilege; no committed service-account JSON keys; use application default credentials/workload identity and Cloud Build deploy identities.
- SQL query parameters, bounded time windows, BigQuery query maximum_bytes_billed (configurable), and partition filters on every analytics query.
- Audit admin policy/key changes to operational audit records; avoid exposing the actual ingest key after creation.
- SDK token compromised: project-scoped credential can impersonate observations for that project; treat telemetry as client-reported, not tamper-proof attestations.
- Cloud Run scale limits, Pub/Sub retry/DLQ, BigQuery quota/rate handling, and safe 429 behavior.

---

## 9. Demo application and acceptance scenarios

Build a deterministic Google ADK example:

```text
procurement_root
  ├── invoice_agent
  │     ├── read_invoice(invoice_id)
  │     ├── create_payment_draft(invoice_id)
  │     └── execute_payment(invoice_id)  # protected
  └── audit_agent
        └── read_audit_log(invoice_id)
```

Mock data `INV-1042` and `INV-9999`. Configure protected tool actions:

```yaml
rules:
  - agent: invoice_agent
    action: invoice.read
    resource: "INV-1042"
    effect: allow
  - agent: invoice_agent
    action: payment.draft
    resource: "INV-1042"
    effect: allow
  - agent: invoice_agent
    action: payment.execute
    resource: "*"
    effect: deny
```

The SDK should allow tool names to be resolved to the action names through a **documented local mapping**, not assume name-to-scope interpretation by the model. The sample may use deterministic calls to validate policy without relying on an LLM to choose the desired tool; a separate optional end-to-end ADK run demonstrates lifecycle tracing with a configured Gemini model. Store no real payment data.

### Test matrix

| ID | Acceptance requirement |
|---|---|
| P01 | Existing ADK example works without SDK and continues to work with SDK installed. |
| P02 | App/plugin discovers the root and two sub-agents, with tools; no auto-granted authorization. |
| P03 | Each agent/model/tool event has stable trace/run correlations and project isolation. |
| P04 | Authorized `read_invoice(INV-1042)` runs and appears as allowed in events/dashboard. |
| P05 | Unauthorized `execute_payment` is denied **before** handler invocation; mock execution counter remains 0. |
| P06 | Out-of-scope `read_invoice(INV-9999)` denied when protected scope rules apply. |
| P07 | Observe-only policy mode records would-deny and does **not** claim a real block. |
| P08 | Synchronous policy timeout fails closed for protected tool; nonprotected tools continue. |
| P09 | SDK event server outage does not break ordinary agent execution; buffer bounds and drop counters work. |
| P10 | Pub/Sub retry produces duplicate raw records but dedup query counts one `event_id`. |
| P11 | BigQuery 24h/7d metrics match generated fixture events with cross-org isolation. |
| P12 | Dashboard login required; viewer cannot modify policies; org A cannot read org B data. |
| P13 | Revoked SDK ingest key cannot send new events or call the policy endpoint. |
| P14 | Prompts, tool arguments, keys and secrets are absent from default emitted events/logs. |
| P15 | Concurrent ADK runs cannot mix agent identities or trace contexts. |
| P16 | New engineer can run local bootstrap + tests + demo from README. |
| P17 | Terraform fmt/validate passes and deployment scripts have a documented, safe dry run. |
| P18 | Optional GCP staging smoke test ingests real events, writes BigQuery, and displays UI counters. |
| P19 | Unknown tool in protected namespace is denied until explicitly mapped/allowed. |
| P20 | Event contract rejects malformed batches and bounds payload size/timestamp/attribute fields. |

---

## 10. Work phases within Phase 1 (execute sequentially)

### Milestone 0 — Repository/SDK validation

- Inspect official current Google ADK API and choose/pin versions.
- Create monorepo, environment/bootstrap scripts, Python/Node tooling, CI basic validation.
- Implement a minimal `BasePlugin` to log lifecycle hooks locally and test with root/sub-agents.
- **Output:** runnable sample, pinned dependencies, verified plugin signatures and callback behavior.

### Milestone 1 — Core models and local API

- Create Postgres schema/migrations, auth, org/project/installation/agent/tool models and test fixtures.
- Implement project ingest keys, hashing, revocation, membership roles and cross-tenant negative tests.
- Create structured SDK event schema, event validation and fake local transport.
- **Output:** authenticated local control API, passing tests.

### Milestone 2 — SDK discovery, telemetry and policy

- Implement `agentcontrol-core` batching, transport, IDs and redaction.
- Implement ADK plugin lifecycle, static and runtime discovery, trace context.
- Implement protected-tool policy checks and denial. Build fixture policies and deterministic demo.
- **Output:** `pip install`-able local SDK packages, working ADK instrumentation and allow/deny test suite.

### Milestone 3 — Pub/Sub + BigQuery analytics pipeline

- Add Pub/Sub publisher and push writer, Storage Write API ingestion, schema migrations/DDL and raw event retention.
- Add dedup query templates and aggregates for overview, agents and trace timeline.
- Enforce tenant filters, time bounds, query budget and service-account separation.
- **Output:** end-to-end events stored/queryable in staging BigQuery or reproducible verified fixtures if credentials unavailable.

### Milestone 4 — Unified dashboard

- Build onboarding, overview, agents, traces, policies, security events and project keys UI.
- Implement secure login, tenant membership checks, pagination and empty states.
- Wire real API endpoints, no hard-coded success metrics.
- **Output:** one functioning dashboard combining analytics + access + traces.

### Milestone 5 — GCP deployment, QA and handoff

- Add Terraform, Cloud Build config, Dockerfiles and service-specific IAM.
- Apply locally verifiable IaC checks and optional staging deploy if access is present.
- Run full test matrix, load/smoke tests, security checklist and demo walkthrough.
- **Output:** complete repo, clean tests, deploy scripts, environment variable docs, cost controls and honest limitations.

---

## 11. Non-functional requirements

- **Operational:** Every API response includes request ID; logs structured with correlation ID; use UTC timestamps.
- **Performance:** SDK telemetry hook overhead target: p95 <10ms of *local processing excluding policy network call* in benchmark; mark this as target to measure, not a guarantee. Protected policy network timeout configurable (default 750ms). API queries target p95 <2s for modest demo data; benchmark and report actual results.
- **Reliability:** async telemetry at-least-once best effort under recoverable outages; bounded memory; no promises of lossless events during process crashes. Pub/Sub+BigQuery pipeline at-least-once and deduplicated reporting.
- **Scalability:** batch events, partition/cluster BQ, time-bounded queries, cursor pagination, query cap; no BigQuery query on every SDK tool call.
- **Privacy:** metadata-only default, no PII-heavy payload storage; tenant-scoped access; documented deletion/retention limits; BigQuery deletion and backup limitations explained.
- **Security:** policy decisions fail closed for protected operations when decision cannot be established; note SDK bypass limitation and future server-side enforcement gateway.
- **Developer experience:** minimal onboarding; README contains exact working install/init example, local starter and troubleshooting.

---

## 12. Critical design decisions (do not silently improvise)

1. **BigQuery stores analytics, PostgreSQL stores mutable product state.** Never implement identity/policy CRUD directly in BigQuery.
2. **We are not Solara/VAID in Phase 1.** Treat `agent_uid` as a registered, instrumented identity, not a public-key-authenticated agent principal. Leave an `IdentityProvider` abstraction for future VAID/OIDC/SPIFFE.
3. **Telemetry vs enforcement use different failure policies.** Telemetry nonblocking; protected tool policy checks blocking and fail closed.
4. **At-least-once is acceptable, not exactly once.** Stable event IDs and dedup analytics required.
5. **No raw content collection by default.** No arbitrary prompts/responses stored in BQ or app logs.
6. **No claims that every external agent can be recognized.** Future external traffic module has verified/declared/inferred/unknown classes.
7. **Existing ADK built-in BigQuery analytics support is a reference, not enough for our product.** Benchmark/use its concepts if useful, but the differentiator is shared org registry + explicit policy enforcement + unified cross-framework event contract + correlated dashboard. Avoid duplicate emissions if customers use both plugins.
8. **No cross-process/cross-org federation in this stage.** Demo proves application-level controls and observability only.
9. **Policy rule UI edits must include revisioning.** Persist change author/timestamp/version; SDK decisions record policy version and reason.
10. **BigQuery freshness isn't guaranteed to be instantaneous in every failure case.** Dashboard should explain ingestion lag and show last-event timestamp.

---

## 13. Claude Code execution instructions

Read this document and implement the repository **iteratively**. Do not respond with a high-level plan as the only output. Implement files and commands, then run tests and fix them.

**At the start:**
- Inspect current directory before modifying existing files; respect existing code, don't overwrite unrelated files.
- Verify official ADK plugin API in the installed SDK; identify implementation caveats in `docs/architecture.md`.
- Decide and document exact Cloud SQL connectivity, Identity Platform/Firebase Auth setup and authenticated Pub/Sub push mechanism before writing infrastructure.
- Write a numbered task checklist in `TASKS.md`, marking actual status; milestones are checkpoints, not excuses to stop.

**During implementation:**
- Keep boundaries: SDK packages, API, writer, UI, GCP IaC, sample app.
- Generate migrations and infrastructure, not just model definitions.
- Use small functional commits if Git context permits; do not make destructive repository operations.
- Test after each milestone; update `TASKS.md` with output/remaining failures.
- For missing external access, use a tested fake implementation and include the exact GCP smoke command needed later. Do not fabricate run results.
- Maintain `.env.example` without secrets and README commands that work on a new checkout.

**Finish only when:**
- Real source files for SDK, API, writer, UI, IaC and demo exist.
- All local automated tests and validations actually run, with results reported.
- End-to-end local demonstration proves a denied protected ADK tool never executes.
- BigQuery schema/queries and Pub/Sub worker are implemented; staging status clearly stated if not verified.
- README has install, `uv` commands, frontend commands, Postgres setup, SDK initialization, sample run, Terraform plan/deploy, smoke tests, limitations.
- Provide a final status summary: built, tested, not tested, known risks and next engineering priorities.

### Suggested first Claude Code message

> Read `PHASE_1_AGENT_PLATFORM_CLAUDE_CODE.md` in full and implement Phase 1 of the unified AI Agent Intelligence & Control platform in this repository. Start with Milestone 0 and continue sequentially through Milestone 5, actually editing files and running local tests. The first supported framework is Google ADK, infrastructure is GCP, analytics land in BigQuery, and mutable registry/policy state lives in Cloud SQL PostgreSQL. Follow the explicit security, tenancy and SDK requirements. Do not invent third-party SDK APIs; check installed versions and official docs. Build a demo showing a root ADK agent, sub-agents and an unauthorized tool call blocked before execution. If credentials are unavailable, complete local mode, IaC and deployment instructions without claiming cloud deployment.

---

## 14. Reference documentation (verify APIs when implementing)

- Google ADK plugins: https://adk.dev/plugins/
- Google ADK Python source / plugin manager: https://github.com/google/adk-python
- Google Cloud Pub/Sub BigQuery subscriptions and delivery guarantees: https://cloud.google.com/pubsub/docs/bigquery
- BigQuery Storage Write API: https://cloud.google.com/bigquery/docs/write-api-streaming
- BigQuery Storage Write API best practices: https://cloud.google.com/bigquery/docs/write-api-best-practices
- Cloud Run service-to-service authentication: https://cloud.google.com/run/docs/authenticating/service-to-service
- BigQuery cost optimization: https://cloud.google.com/bigquery/docs/best-practices-costs
- Google ADK BigQuery Agent Analytics plugin (inspect installed version's docs/source before opting in): https://github.com/google/adk-python

**Source separation:** Earlier SYNTHERA/VAID engineering brief describes a different demo focused on verifiable signed agent authority. This specification builds the proposed independent unified SaaS Phase 1 using the same broad agent-security motivation, but it does not represent a SYNTHERA integration or VAID-based identity implementation.
