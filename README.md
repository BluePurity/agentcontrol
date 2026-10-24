# AgentControl

One platform for **AI agent analytics, identity & access, and observability**. Phase 1
instruments [Google ADK](https://github.com/google/adk-python) agents in Python, enforces
explicit tool policies before tools run, and streams sanitized events to BigQuery for a
per-organization dashboard. ("AgentControl" is a placeholder product name.)

```text
your ADK app ──AgentControlPlugin──► control-api (Cloud Run) ──► Pub/Sub ──► event-writer ──► BigQuery
                  │ telemetry (async, batched)      │ registry / policy / keys                        │
                  └ protected-tool check (sync) ────┘ Cloud SQL Postgres          dashboard (Next.js) ◄┘
```

## Add it to your agent: 3 lines

```bash
pip install agentcontrol-adk          # from this repo: uv pip install packages/agentcontrol_core packages/agentcontrol_adk
export AGENTCONTROL_API_KEY=ac_...    # Dashboard → Settings → Keys (bound to one project + environment)
export AGENTCONTROL_API_URL=https://<your control-api>
```

```python
from google.adk.apps import App
from agentcontrol_adk import AgentControlPlugin

app = App(name="my_app", root_agent=root_agent, plugins=[AgentControlPlugin()])
```

That's the whole integration. On the first run the plugin discovers your agent tree and tools
and traces every run, agent, handoff, model call and tool call. It sends **metadata only**: no
prompts, tool arguments or outputs.

**Protect a tool** (from the dashboard's *Policies → Tools* page, or in code):

```python
from agentcontrol_adk import AgentControlPlugin, Protect

AgentControlPlugin(protected_tools=[
    Protect("execute_payment", action="payment.execute", resource="invoice_id"),
    "payment_*",                     # glob: any payment tool is protected, even ones added later
])
```

Protected tools are **denied unless an explicit allow rule matches**. The check runs before the
tool's handler, has a 750 ms default timeout, and **fails closed**. Unprotected tools are only
observed and never wait on the network. Switch an environment to `observe` in the dashboard to
roll out safely: would-be denials are recorded but nothing is blocked.

| Option (all optional) | Default | Purpose |
|---|---|---|
| `api_key` / `api_url` | `$AGENTCONTROL_API_KEY` / `$AGENTCONTROL_API_URL` | credentials and endpoint |
| `protected_tools` | `[]` (plus server-side config) | tool names, globs or `Protect(...)` |
| `enforcement_mode` | server setting | local override: `"enforce"` / `"observe"` |
| `capture_content` | `False` | opt in to redacted ≤512-char previews (the project must also allow it) |
| `sample_rate` | `1.0` | per-run sampling; denials, errors and discovery are always kept |
| `policy_timeout_s` | `0.75` | fail-closed bound for protected checks |

With no API key, or with `AGENTCONTROL_ENABLED=false`, the plugin does nothing and your app runs
unchanged.

## Run everything locally (about 5 minutes)

Prerequisites: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+ (24 tested),
PostgreSQL 16 listening locally (the default socket is `/tmp`; override with `DATABASE_URL`). No
GCP account is needed: local mode uses Postgres for analytics and an in-process event bus.

```bash
createdb agentcontrol && createdb agentcontrol_test
uv sync                                  # Python workspace (SDK, API, writer, demo)
(cd apps/web && npm ci)                  # dashboard
scripts/dev.sh                           # migrates; API on :8000 (docs at /docs), dashboard on :3000
```

In a second terminal:

```bash
uv run python scripts/seed_demo.py       # org, project, key, demo agents and policies
source <(sed 's/^/export /' apps/example_adk/.env.demo)
uv run python -m example_adk.run_demo    # runs the ADK demo through the SDK
```

Expected output: `execute_payment` is **denied before its handler runs**, `read_invoice INV-9999`
is out of scope, and the unmapped `payment_refund` is caught by the `payment_*` namespace. Open
http://localhost:3000 and sign in as `demo@example.com` (dev auth) to see the overview, the agent
tree, traces with waterfalls, and the denial log.

`--gemini` runs the same app against `gemini-2.5-flash` (it needs `GOOGLE_API_KEY`). The default
uses a deterministic scripted model, so the demo and tests need no LLM.

## Quality gates

```bash
scripts/lint.sh          # ruff, mypy (SDK), web lint + tsc, terraform fmt
scripts/test.sh          # pytest (SDK, API, writer, contracts, e2e), vitest, terraform validate
scripts/smoke_local.sh   # boots the API, seeds, runs the demo, verifies the denial
uv run python scripts/bench_sdk.py   # SDK overhead benchmark
```

## Deploy to GCP

See [infra/terraform/README.md](infra/terraform/README.md). In short:

```bash
scripts/deploy_gcp.sh dev --project <gcp-project>            # dry run: prints every command
scripts/deploy_gcp.sh dev --project <gcp-project> --apply    # terraform, Cloud Build, migrate, smoke
API_URL=... AGENTCONTROL_API_KEY=... scripts/smoke_gcp.sh
```

Production provisioning is refused in Phase 1, and only `dev` and `staging` exist. The Firebase /
Identity Platform setup is a documented manual step.

## Repository map

| Path | What |
|---|---|
| `packages/agentcontrol_core` | framework-neutral SDK: event envelope, bounded batching, retries, redaction, fail-closed policy client |
| `packages/agentcontrol_adk` | `AgentControlPlugin` (ADK `BasePlugin`) and static discovery |
| `apps/api` | control-api (FastAPI): auth/tenancy, registry, keys, policies, ingest, analytics; Alembic migrations |
| `apps/event_writer` | Pub/Sub push → BigQuery Storage Write API (default stream) |
| `apps/web` | Next.js dashboard with a server-side session and API proxy |
| `apps/example_adk` | synthetic procurement demo: root agent, invoice and audit agents, mock tools |
| `infra/` | Terraform (dev, staging), Cloud Build, BigQuery DDL and the dedup query template |
| `docs/` | architecture, event schema, auth & tenancy, policy semantics, cost & retention, runbook |

## Honest limitations (Phase 1)

- **The SDK is not a security boundary.** A developer who removes the plugin bypasses it. Hard
  enforcement belongs at the protected service or an API gateway (see docs/auth-and-tenancy.md).
- **Agent identities are platform-registered, not cryptographically verified.** Anyone holding a
  project key can report telemetry for that project, so treat telemetry as client-reported.
- **Delivery is at-least-once.** Reads deduplicate on `event_id`. Events still in the SDK buffer
  are lost if the process crashes.
- **Some ADK lifecycle facts are inferred.** Handoffs come from `transfer_to_agent` events, and an
  agent that transfers control away is closed at the end of the run (ADK doesn't call its
  `after_agent`).
- **Token usage depends on the model.** It is reported only when the model returns it.
  `estimated_cost_usd` needs `MODEL_PRICING_USD_PER_1M`.
- **Rate limits and key-cache revocation are per instance.** Revocation propagates within
  `KEY_CACHE_TTL_S` (10 s), and global limits belong at the edge.
- **Cloud deployment has not been verified** from this repository. See TASKS.md for what was and
  wasn't run.
