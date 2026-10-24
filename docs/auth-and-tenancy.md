# Auth, tenancy and threat model

## Dashboard users
- **Identity:** Firebase Authentication / Google Identity Platform (email+password, Google).
  The browser holds the ID token only long enough to POST it to the dashboard's `/api/session`,
  which stores it in an HttpOnly, SameSite=Lax, Secure cookie. All API calls go through the
  dashboard's server-side proxy, which rejects cross-origin mutations (CSRF) and never forwards
  SDK routes.
- **API side:** `verify_id_token` runs server-side, the `subject` is mapped to `users`, and every
  org/project access is resolved through `memberships`. Client-supplied org headers are never
  trusted. Unauthorized project access returns **404**, so ids cannot be probed.
- **Roles:** `owner` (members, owners), `admin` (policies, keys, environments, tools, agents),
  `viewer` (read-only).
- **Local dev:** `AUTH_MODE=dev` mints HS256 tokens via `/v1/auth/dev-login`. Settings refuse it
  when `APP_ENV` is staging or production.

## SDK keys
- Format `ac_<12-char prefix>_<43-char secret>`. Only the prefix and `HMAC-SHA256(pepper, secret)`
  are stored; the pepper lives in Secret Manager. The key is shown exactly once.
- A key is bound to **one project and one environment**. Its scopes are `ingest` (events,
  discovery, sdk config) and `policy:evaluate`, and it can be issued with `ingest` only. Keys
  never grant dashboard access.
- Revocation is immediate on the instance that handles it and reaches the others within
  `KEY_CACHE_TTL_S` (10 s). Use of revoked, expired, wrong-secret or wrong-scope keys is recorded
  in `security_events`, rate-limited so attackers can't flood the log. Unknown prefixes cannot be
  attributed to a tenant, so they appear in logs only.

## Database-level isolation
Every tenant row carries `organization_id`. Child tables use composite foreign keys such as
`(project_id, organization_id) → projects(id, organization_id)`, so a row cannot reference
another org's project even through an application bug. Analytics SQL always filters by
`organization_id` **and** `project_id`, with bound parameters.

## Threat model (Phase 1)
| Threat | Mitigation | Residual |
|---|---|---|
| Project key leaked | scoped, revocable, hashed, rate-limited, single project+environment | attacker can submit forged telemetry and query decisions for that project until revoked |
| Client claims another tenant's ids | server overrides all tenant fields; identity derived from key | none known |
| Developer bypasses the SDK | none in the SDK | **SDK enforcement is an integration safeguard, not a security boundary.** Enforce at the protected service or an API gateway (Phase 2: gateway or signed decision tokens checked by the tool backend) |
| Agent persuades itself into permissions | policies are only editable by authenticated admins; tool args and NL never set permissions | |
| Prompt/PII leakage into analytics | metadata-only default, attribute allowlist, regex scrubbing, size caps | regex scrubbing is best effort; content capture is opt-in per project |
| Policy service outage | protected tools fail closed (750 ms); others continue | protected actions are unavailable during the outage |
| Cross-org reads | membership check on every route, 404s, composite FKs, negative tests | |

Agent identities are **"observed via SDK"**: platform-registered records linked to a trusted
project key and a framework path, not cryptographically verifiable principals. VAID, SPIFFE or
OIDC workload identity can plug in later at `agentcontrol_api/identity.py` without changing the
event contract.
