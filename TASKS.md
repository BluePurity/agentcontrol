# Phase 1 task checklist

Status as of 2026-10-24. ✅ done and verified locally · ⚠️ implemented, not verifiable without GCP · ⬜ not done

## Milestone 0: repository and SDK validation
1. ✅ Pinned google-adk 2.13.0 and inspected `BasePlugin` hook signatures in the installed source, then confirmed them with a probe (see docs/architecture.md, "Verified ADK caveats")
2. ✅ uv workspace (Python 3.12), Next.js 16 app, lockfiles (`uv.lock`, `apps/web/package-lock.json`)
3. ✅ CI: `.github/workflows/ci.yml`, `infra/cloudbuild/ci.yaml`

## Milestone 1: core models and local API
4. ✅ Postgres schema with composite tenant FKs; Alembic initial migration (applied in tests from scratch)
5. ✅ Dashboard auth (Firebase verifier and dev verifier), roles owner/admin/viewer, membership checks, 404 on cross-tenant access
6. ✅ SDK keys: HMAC-hashed with pepper, prefix lookup, shown once, scopes, environment-bound, revoke, expiry, security events
7. ✅ Strict event contract, per-event rejection, size and timestamp bounds, attribute allowlist with scrubbing

## Milestone 2: SDK discovery, telemetry and policy
8. ✅ `agentcontrol-core`: UUIDv7 ids, bounded queue, batching, retries with jitter, drop counters, `sdk_health`, redaction (ReDoS-safe)
9. ✅ `agentcontrol-adk`: every lifecycle hook, static and runtime discovery, per-invocation span state (concurrency-safe)
10. ✅ Protected tools (local `Protect`, globs, server registry), fail-closed evaluate, enforce/observe modes
11. ✅ Demo ADK app (root agent, invoice and audit agents, mock tools) with a deterministic scripted model; optional `--gemini`
12. ✅ Both SDK packages build as wheels (`uv build --package agentcontrol-core|agentcontrol-adk`)

## Milestone 3: Pub/Sub and BigQuery pipeline
13. ✅ `PubSubBus` publisher; `event-writer` push endpoint with ack, retry and DLQ semantics plus an in-app OIDC check
14. ⚠️ BigQuery Storage Write API `_default` stream sink (proto encoding unit-tested; no live BigQuery), with an `insert_all` fallback
15. ✅ Dedup and aggregate queries, written once for both dialects; the Postgres dialect is tested against duplicate rows
16. ⚠️ BigQuery dialect SQL: not executed against BigQuery (no credentials). Validate with `scripts/smoke_gcp.sh` or `bq query --dry_run` in staging

## Milestone 4: unified dashboard
17. ✅ Onboarding, overview, agents tree/table/detail, traces and waterfall, policies (modes, rules, revisions, tools, patterns), security, settings
18. ✅ HttpOnly session cookie, server-side proxy with CSRF origin check and SDK-route block, auth redirect, viewer read-only
19. ✅ lint, tsc, vitest (39) and `next build` pass; smoke-tested in a browser against the real API by the dashboard build agent

## Milestone 5: GCP deployment, QA, handoff
20. ✅ Terraform modules (dev, staging), prod guard, least-privilege SAs, Cloud SQL via the Cloud Run connector, Pub/Sub with DLQ, BigQuery, Secret Manager, monitoring, optional budget
21. ✅ `terraform fmt` / `validate` (dev, staging) and `terraform test` (8 mock-provider plan tests) pass
22. ⚠️ Dockerfiles for api, writer and web: not built (the Docker daemon was not running). The uv install steps were verified outside Docker
23. ⚠️ `scripts/deploy_gcp.sh` (dry run by default) and `scripts/smoke_gcp.sh`: the dry run was exercised; nothing was applied
24. ✅ Docs: architecture, event schema, auth and tenancy (threat model), policy semantics, cost and retention, runbook

## Acceptance matrix
| ID | Status | Evidence |
|---|---|---|
| P01 | ✅ | `test_plugin_without_key_is_a_noop`; demo runs uninstrumented |
| P02 | ✅ | `test_discovery_and_lifecycle_correlation`, `test_discovery_registers_without_granting` |
| P03 | ✅ | plugin correlation test and the e2e trace assertions |
| P04 | ✅ | e2e and plugin tests (read INV-1042 allowed, recorded as `tool_allowed`) |
| P05 | ✅ | e2e: `CALLS["execute_payment"] == 0`, `EXPLICIT_DENY` |
| P06 | ✅ | e2e and `test_demo_rules_end_to_end` (INV-9999 denied) |
| P07 | ✅ | `test_observe_mode_records_would_deny_without_blocking` |
| P08 | ✅ | `test_policy_timeout_fails_closed_but_unprotected_tools_continue` |
| P09 | ✅ | `test_telemetry_outage_does_not_break_agents`, `test_server_outage_never_blocks_and_memory_is_bounded` |
| P10 | ✅ (Postgres dialect) | `test_dedup_counts_one_event_id_despite_redelivery` (3× redelivery) |
| P11 | ✅ (Postgres dialect) | `test_windows_and_isolation` (1h, 24h and 7d windows; cross-org) |
| P12 | ✅ | `test_auth_tenancy.py` |
| P13 | ✅ | `test_key_shown_once_and_revocation` |
| P14 | ✅ | `test_no_prompts_args_or_outputs_in_default_events`, `test_attributes_allowlisted_and_scrubbed` |
| P15 | ✅ | `test_concurrent_runs_do_not_mix_identities_or_traces` (8 concurrent runs, interleaved protected calls) |
| P16 | ✅ | README quick start; `scripts/smoke_local.sh` passes |
| P17 | ✅ | terraform fmt, validate and test; deploy dry run |
| P18 | ⬜ | needs a GCP project: `scripts/deploy_gcp.sh staging --apply`, then `scripts/smoke_gcp.sh` |
| P19 | ✅ | `payment_refund` matched by `payment_*`, denied (e2e and plugin) |
| P20 | ✅ | `test_malformed_batches`, `test_per_event_rejections_are_deterministic` |

## Measured
- SDK overhead (`scripts/bench_sdk.py`, 200 runs × 19 events): about **+0.66 ms per run p50 (~35 µs per event)**, well under the 10 ms per-hook target.
- Local policy evaluate latency: 3–8 ms (smoke run logs). API analytics p95 on demo data was not benchmarked formally.

## Decisions made (autonomous; the user asked for recommended options)
- SDK keys are bound to project **and environment**, so the SDK needs zero tenant configuration.
- Protection, action mapping and enforce/observe mode are managed server-side (dashboard), with optional local `Protect(...)`.
- `agent_uid` and all tenant ids are derived server-side; the client sends only an agent path hint.
- Local analytics use Postgres plus a dialect layer instead of a BigQuery emulator.
- Policy decisions are written only to Postgres; the analytics event comes from the SDK, to avoid double counting.
- Cloud SQL is reached through Cloud Run's built-in connector (unix socket); auth is Firebase/Identity Platform.

## Fixed during build
- ReDoS: regex redaction over a 900 KB attribute value was quadratic. Input is now bounded first, and there is a 16 KB per-event cap.

## Known risks and next priorities
1. Run P18 in staging: Storage Write API, BigQuery SQL, Pub/Sub push OIDC, Firebase login.
2. Hard enforcement outside the SDK (API gateway or signed decision tokens verified by tool backends).
3. Global rate limiting at the edge (Cloud Armor); the per-instance limiter is a backstop only.
4. Schedule `agentcontrol_api.maintenance prune` (Cloud Scheduler job, not yet in Terraform).
5. An invalid key with an unknown prefix can't be attributed to a project, so it is logged only.
6. Next frameworks (LangGraph, CrewAI) on `agentcontrol-core`; external-traffic `source_type`s.
