# Phase 2 Specification: Verified Agent Identity, Delegation & Cross-Organization Trust

**Status:** Proposed (not built) · **Date:** 2026-10-24 · **Builds on:** `PHASE_1_AGENT_PLATFORM_CLAUDE_CODE.md`
**Platform:** GCP (current deployment: `pre-sales-508403`, labels `app=agentcontrol`) · **First framework:** Google ADK

> **One line:** Phase 1 decides what agents are *allowed* to do. Phase 2 lets anyone *prove*
> which agent did it, on whose behalf, and with what permission, even across companies,
> and nobody can fake or rewrite it.

---

## 0. Why: the problem in plain English

Today, when an AI agent asks for something ("refund this order", "book this flight"), the receiver
cannot **prove** which agent is asking, who it works for, or whether it is really allowed. It mostly
has to trust it. In Phase 1 an agent's identity is *"something holding this project's key says it is
`billing_agent`"*. The dashboard labels this honestly as **"Not cryptographically verified."**

People solve this with ID badges, signed letters and passports. Phase 2 gives every agent a
**tamper-proof ID badge plus a signed permission slip** that anyone can check, without calling us.

### Real-life cases

| # | Case | Today | With Phase 2 |
|---|---|---|---|
| 1 | **Stolen key.** A hacker steals a store's API key and claims to be the billing agent: "refund $5,000". | Valid key + the name "billing agent" → can be fooled | The real agent signs with its own private key, which the hacker doesn't have → **rejected** |
| 2 | **Permission grows along the way.** A manager allows the assistant to spend $500; the assistant hands off to a purchasing agent, which tries $5,000. | No proof of the original limit | Signed delegation chain: each hop can only **shrink** permission → $5,000 blocked |
| 3 | **Two companies' agents.** A travel agent calls an airline's agent: "book 20 seats". | Requires integration, federation or blind trust | The airline checks the badge itself (like a passport at a border) and applies its own rules |
| 4 | **Dispute.** "Your agent approved $20,000." "No, it didn't." | Each side has only its own editable logs | Signed requests and decisions: **provable** and impossible to rewrite |
| 5 | **Fire an agent instantly.** A misbehaving agent or an ended partnership. | Contact every system and hope | **Revoke once**; every receiver refuses it within about 60 s, and agents it delegated to lose access too |

### Who needs it

| Situation | Need |
|---|---|
| Small team, agents inside one system | Not yet (Phase 1 is enough) |
| Agents that move money or touch sensitive data | **Soon** (cases 1, 2, 5) |
| Regulated (bank, insurance, health): must prove what happened | **Yes** (case 4) |
| Agents working with other companies' agents | **Yes, the core need** (case 3); early but growing |

**Commercial reason:** this turns Phase 1's weakest point ("not verified; the SDK can be
bypassed") into the main selling point ("verified agents, enforced where actions happen").

---

## 1. Background and references

- Article: *"Agent Identity Has a Border Problem"* (Solara Associates, Oct 2026), the authors of
  **VAID** (an open agent-identity credential standard) and **SYNTHERA** (their commercial trust platform).
  Key argument: identity must be **request-based** (a signed proof carried by the request), not
  **path-based** (inferred from a gateway, a directory or the operator's logs). Path-based identity
  fails across clouds, across organizations, and after the fact.
- Phase 1 spec, decision 12.2: *"We are not Solara/VAID in Phase 1… leave an IdentityProvider
  abstraction for future VAID/OIDC/SPIFFE."* The plug-in point is `apps/api/agentcontrol_api/identity.py`.
- **Caution:** the article is partly vendor marketing. Its claims (open source, conformance results) must
  be verified before we commit (see §11, decision D1).

### Principles (non-negotiable)

1. **No home-grown cryptography.** Adopt VAID if it checks out (D1); otherwise use mainstream standards
   (JWS/JWT credentials + RFC 9421 HTTP Message Signatures). Use audited libraries only.
2. **Private keys never cross a boundary**: not to us, not to receivers, never in logs.
3. **Deny by default, fail closed.** Unknown issuer, unknown scope type, unknown revocation status → refuse.
4. **"A verifier that quietly says yes when it should say no is the most dangerous failure."**
   Every check has an explicit refusal code and a negative test.
5. **Keep the one-liner.** Agent developers change nothing in Stage 1.
6. **Authenticated ≠ well-behaved.** Identity gives accountability; request content stays untrusted.

---

## 2. Gap analysis (Phase 1 → Phase 2)

| Requirement | Phase 1 today | Phase 2 target |
|---|---|---|
| Signed, portable credential per agent | Registered name + project key | Short-lived signed credential (badge) per agent |
| Each request signed by the agent's own key | Bearer project key | Per-agent key; signature + timestamp + one-time nonce |
| Delegation where each hop only narrows | Handoffs traced, not signed | Signed chain; attenuation verified at every hop |
| Receiver verifies without calling the issuer | Live call to our policy API | Offline/warm-cache verification with the issuer's public key |
| Deny by default, fail closed | ✅ | ✅ (extended to credentials) |
| Revocation that cascades, bounded cache | Key revocation, ~10 s, no cascade | Revocation list; parent revocation cascades; cache window per relationship |
| Tamper-evident audit | Our logs only | Receiver-signed, hash-chained decision records; exportable evidence |
| Unknown scope types refused | Strict schemas, not for credentials | Strict credential schema; unknown scope → refuse |
| Enforcement where the action happens | SDK only (bypassable) | **Verifier middleware** in the receiving service |

Reused from Phase 1 (no rewrite): policy engine, deny-by-default semantics, agent/tool registry,
revisions and audit, dashboard, Pub/Sub → BigQuery pipeline, tenancy model, labels and naming.

---

## 3. Scope by stage

### Stage 1: verified identity inside one company (est. 4–6 weeks)
1. The platform becomes an **issuer**: one signing key per customer org in **Cloud KMS** (HSM-backed;
   the private key never leaves Google).
2. **Publish public keys** at a well-known HTTPS URL per org.
3. **Per-agent keys + short-lived credentials** (1 h default, auto-renewed by the SDK), with proof of
   possession at issuance.
4. **Harden issuance.** A stolen project key alone must not mint credentials: optionally require the
   runtime's workload identity token (GCP service-account OIDC). Admins bind agents to allowed runtimes.
5. **Verifier library** (`agentcontrol-verify`) for receiving services: FastAPI dependency, Express
   middleware. Runs the checks in §7 locally and applies the policies in §6.
6. Every protected request from the SDK is **signed**.
7. Dashboard: **"✅ Verified"** badge, credentials per agent, one-click revoke.

### Stage 2: delegation and evidence (est. 4–6 weeks)
1. **Delegation chains**: human → root agent → sub-agent → tool; each hop's scope, capabilities, tenant
   and lifetime must be ⊆ its parent's. ADK sub-agent transfers map to hops automatically.
2. **Human-on-behalf-of**: the developer passes the user's identity and limits (e.g. `spend_limit_usd: 500`).
3. **Revocation list** with cascade (revoke parent ⇒ children invalid), configurable cache window,
   unknown status ⇒ refuse.
4. **Replay protection**: timestamp + one-time nonce, remembered by receivers for the skew window.
5. **Signed, hash-chained audit records** for every allow/deny; one-click **evidence bundle** export.

### Stage 3: cross-organization trust (est. 6–8 weeks)
1. **Trust relationships**: admins choose which partner issuer domains are accepted, for which scopes
   (deny by default).
2. **Outgoing signing**: the SDK attaches the credential chain + signature to calls to partner URLs and ADK A2A
   (agent-to-agent) calls. No VPN, federation or shared login.
3. **Incoming traffic view**: which external agents called you, verified or not, allowed or denied.
   This realizes the Phase 1 future `source_type` for external traffic.
4. **Conformance**: run the standard's public test vectors in CI; publish a security advisory process;
   claim "VAID-compatible" only after passing.

### Explicitly not in Phase 2
- A replacement for sandboxing or prompt-content guardrails (identity ≠ behaviour).
- Our own credential standard or crypto primitives.
- Mandatory cross-org federation (the point is that none is needed).
- Payments/banking integrations, compliance certifications, or compliance claims.

---

## 4. Architecture

```text
 ORG A (customer, any cloud)                                   ORG B / or Org A's own services
 ┌───────────────────────────────┐                             ┌─────────────────────────────────┐
 │ ADK app + AgentControlPlugin  │  signed request             │ Receiving service (payment API) │
 │  • per-agent key (in memory)  │  + credential chain         │  + agentcontrol-verify          │
 │  • 1h credential, auto-renew  │ ──────────────────────────► │   1. verify chain & signature   │
 │  • signs protected/outgoing   │  (HTTPS, no federation)     │   2. revocation (cached ≤60s)   │
 └──────────────┬────────────────┘                             │   3. deny-by-default policy     │
                │ issue / renew (proof of possession,          │   4. signed audit record        │
                │ + optional workload identity token)          └───────────────┬─────────────────┘
                ▼                                                              │ fetch & cache only
 ┌───────────────────────────────────────────────────────────┐                 │ (no call to issuer
 │ AgentControl control-api (Cloud Run)                       │◄────────────────┘  per request)
 │  /v1/identity/credentials  (issue/renew)                   │
 │  /.well-known/agentcontrol/{org}/keys.json   (public, CDN) │
 │  /.well-known/agentcontrol/{org}/revocations (public, CDN) │
 │  Cloud KMS: sign only, keys never exported                 │
 │  Postgres: credentials, trust relationships, revocations   │
 │  Pub/Sub → BigQuery: signed decision records               │
 └───────────────────────────────────────────────────────────┘
```

**Crosses the boundary:** signed credential(s), request signature, timestamp, nonce, issuer public key,
revocation status.
**Never crosses:** private keys, project SDK keys, IAM roles/tokens, cloud credentials, network routes.

### Credential contents (logical; final format per D1)

| Field | Meaning |
|---|---|
| `iss` | Issuer URL (org's well-known base) |
| `sub` | `agent_uid` (Phase 1 derivation, now bound to a key) |
| `cnf` | Agent's public key (proof-of-possession binding) |
| `scope` | Typed scopes, e.g. `{type: "action", values: ["refund.issue"], resource: "ORD-*"}`; unknown types are refused |
| `on_behalf_of` | Principal (human or parent agent) + limits (e.g. `spend_limit_usd`) |
| `parent` | Hash/ID of the parent credential (delegation chain) |
| `tenant` | org/project/environment |
| `iat`/`nbf`/`exp` | Lifetime (default 1 h; a child must never outlive its parent) |
| `jti` | Credential ID (for revocation) |

### Identity provider abstraction
`identity.py` gains an `IdentityProvider` interface with these implementations:
`ObservedIdentity` (Phase 1, default), `VerifiedIdentity` (Phase 2, KMS issuer), and later `SpiffeIdentity` /
external issuers. Policies match on the **verified** subject and delegated scope when present.

---

## 5. Cloud configuration (platform side, Terraform)

All new resources follow the Phase 1 conventions: name prefix `agentcontrol-*` / `agentctl-*`, and labels
`app=agentcontrol, env, component=identity, team, owner, cost-center, managed-by=terraform, repo`.

| Resource | Purpose | Notes |
|---|---|---|
| **Cloud KMS** key ring `agentcontrol-identity` + one asymmetric signing key per org (EC P-256 or Ed25519) | Sign credentials and audit records | HSM protection level; automatic rotation (e.g. 90 days); old versions kept for verification until expiry |
| **Public routes** on control-api: `/.well-known/agentcontrol/{org}/keys.json`, `/revocations` | Anyone can verify without calling the issuer per request | Front with **Cloud CDN** / a cache-control header; unauthenticated, read-only |
| **Memorystore (Redis)**, smallest tier, *or* a Postgres table initially | Nonce/replay store, credential issuance rate limits | Short TTL (skew window, e.g. 5 min) |
| **BigQuery** table `agent_decisions_signed_v1` | Signed decision records (analytics + evidence) | Partitioned/clustered like `agent_events_v1`; partition expiration per env |
| **Cloud Storage** bucket `<project>-agentcontrol-evidence` (optional) | Immutable evidence archive | **Retention policy lock**, uniform access, public access prevention |
| **IAM** | Least privilege | `agentctl-control-api` → `roles/cloudkms.signerVerifier` **on the identity keys only**; no one gets `cloudkms.admin` at runtime |
| **Postgres migrations** | New tables (see §8) | Alembic, expand/contract compatible |
| **Monitoring alerts** | Issuance spikes, verification failures, KMS errors, revocation fetch failures | Same notification channel as Phase 1 |

New control-api settings (environment / Secret Manager):

```bash
IDENTITY_ISSUER_ENABLED=true
IDENTITY_KMS_KEYRING=projects/<p>/locations/<region>/keyRings/agentcontrol-identity
IDENTITY_PUBLIC_BASE_URL=https://agentcontrol-api-<num>.<region>.run.app   # or a custom domain
CREDENTIAL_TTL_S=3600
REVOCATION_CACHE_S=60
NONCE_TTL_S=300
WORKLOAD_BINDING=optional            # off | optional | required
```

**Custom domain recommendation:** a stable issuer URL (e.g. `https://trust.<company>.com`) matters
because partners pin it. Map it to Cloud Run with a managed certificate before Stage 3.

**Cost impact:** small. KMS signing costs fractions of a cent per 10k operations (minimised by
caching: credentials are issued hourly, not per request); smallest Redis tier; storage for signed
records. Main drivers: credential issuance rate, BigQuery storage, CDN egress for key/revocation fetches.

---

## 6. Developer configuration

### 6.1 Agent app (the side that *calls*)

**Stage 1: no code change.** Same one-liner and environment as Phase 1:
```python
app = App(name="my_app", root_agent=root_agent, plugins=[AgentControlPlugin()])
```
```bash
AGENTCONTROL_API_KEY=ac_...
AGENTCONTROL_API_URL=https://...
```
The SDK automatically creates per-agent keys (in memory), obtains and renews 1 h credentials, and signs
protected requests.

Optional hardening (GCP runtimes):
```bash
AGENTCONTROL_BIND_WORKLOAD=gcp   # sends the Cloud Run / GKE service identity token at issuance
```
In the dashboard, the admin binds: *"billing_agent may only run as `billing-svc@<project>.iam.gserviceaccount.com`"*.

**Stage 2: acting on behalf of a human (optional):**
```python
from agentcontrol_adk import on_behalf_of

async with on_behalf_of(user_token=request_id_token, limits={"spend_limit_usd": 500}):
    async for ev in runner.run_async(...):
        ...
```
Sub-agent handoffs need no code: the SDK derives narrower child credentials automatically.

**Stage 3: calling other companies (one setting):**
```python
AgentControlPlugin(sign_outgoing=["https://api.partner-airline.com/*"])
```

### 6.2 Receiving service (the side that *acts*; real enforcement)

Python (FastAPI):
```python
from agentcontrol_verify import AgentVerifier

verifier = AgentVerifier(trusted_issuers=["https://trust.yourco.com"])

@app.post("/refunds")
async def refund(body: Refund, agent=Depends(verifier.require(action="refund.issue", resource=lambda b: b.order_id))):
    ...  # reached only if badge, signature, delegation, revocation and policy all pass
```

Node (Express):
```js
app.post("/refunds", agentVerifier.require({ action: "refund.issue" }), handler);
```

Settings:
```bash
AGENTCONTROL_TRUSTED_ISSUERS=https://trust.yourco.com,https://trust.partner.com
AGENTCONTROL_REVOCATION_MAX_AGE=60
AGENTCONTROL_POLICY_SOURCE=local|remote   # local = signed policy snapshot, remote = AgentControl API
```

### 6.3 Admin (dashboard, no code)

| Screen | Configure |
|---|---|
| Agents → Identity | Verified status, active credentials, revoke one or all |
| Agents → Allowed runtimes | Bind agents to workload identities (optional) |
| Trust → Partners (Stage 3) | Accept issuer `partner.com` for scopes `booking.*` only; deny by default; per-partner revocation cache window |
| Audit → Evidence | Export a signed evidence bundle (time range, agent, decision) |

### 6.4 Who configures what

| Who | Stage 1 | Stage 2 | Stage 3 |
|---|---|---|---|
| Platform (us, Terraform) | KMS, public key/revocation routes, Redis, signed-audit table | – | Trust relationships, custom issuer domain |
| Agent developer | **Nothing** (optional `BIND_WORKLOAD`) | Optional `on_behalf_of` | `sign_outgoing=[...]` |
| Receiving-service developer | ~3 lines of verifier middleware | – | Trusted partner issuers |
| Admin | View / revoke, runtime binding | – | Approve partners |

---

## 7. Verification checks (receiver side, in order, each with a refusal code)

| # | Check | Refusal code |
|---|---|---|
| 1 | Request carries a credential + signature headers in the expected format | `MALFORMED` |
| 2 | Issuer is in the receiver's trusted list (domain pinned) | `UNTRUSTED_ISSUER` |
| 3 | Credential signature verifies over the exact bytes; key thumbprint matches the published key | `BAD_CREDENTIAL_SIGNATURE` |
| 4 | Credential is within `nbf`/`exp`, clock skew bounded | `EXPIRED` / `NOT_YET_VALID` |
| 5 | Every chain hop verifies; no child outlives its parent | `BAD_CHAIN` |
| 6 | Each hop's scope, capabilities, tenant and lifetime ⊆ its parent's (attenuation) | `SCOPE_WIDENED` |
| 7 | All scope types are understood; unknown types are refused, not ignored | `UNKNOWN_SCOPE_TYPE` |
| 8 | Revocation status is known and fresh (≤ cache window); a revoked ancestor ⇒ revoked | `REVOKED` / `REVOCATION_UNKNOWN` |
| 9 | Request is signed by the key bound in `cnf` (proof of possession) | `BAD_REQUEST_SIGNATURE` |
| 10 | Timestamp is fresh and the nonce is unseen (replay protection) | `REPLAY` / `STALE_REQUEST` |
| 11 | Requested action/resource is within the credential's scope | `OUT_OF_SCOPE` |
| 12 | Receiver's own deny-by-default policy allows it (Phase 1 engine) | `POLICY_DENY` |

Every check writes a decision record signed with the **receiver's** key (hash-chained), whether it allows or denies.

---

## 8. Data model additions

**Postgres (control plane):**
- `issuer_keys(id, organization_id, kms_key_version, public_jwk, status, created_at, retired_at)`
- `agent_credentials(id/jti, organization_id, project_id, agent_id, parent_jti, public_key_thumbprint, scope jsonb, on_behalf_of jsonb, issued_at, expires_at, revoked_at, revoked_reason)`
- `workload_bindings(agent_id, provider, principal, created_by, created_at)`
- `trust_relationships(id, organization_id, issuer_url, allowed_scopes jsonb, revocation_cache_s, status, created_by, created_at)`
- `revocations(jti, organization_id, revoked_at, cascade bool, reason)`

**BigQuery:** `agent_decisions_signed_v1`: decision fields + `credential_jti`, `chain_hash`,
`issuer`, `verifier_org`, `record_hash`, `prev_record_hash`, `signature`, `signing_key_id`.
Partition by `decision_timestamp`, cluster by `organization_id, verifier_org, agent_uid`.

**Event contract:** `schema_version` 2 adds `identity_level` (`observed` | `verified` | `delegated`),
`credential_jti`, `issuer`. v1 events stay valid (backward compatible).

---

## 9. API additions

```text
POST /v1/identity/credentials            # SDK: issue/renew (proof of possession; optional workload token)
POST /v1/identity/credentials/delegate   # SDK: derive a narrower child credential
POST /v1/identity/credentials/{jti}/revoke                   # dashboard (admin)
GET  /.well-known/agentcontrol/{org}/keys.json               # public, cacheable
GET  /.well-known/agentcontrol/{org}/revocations             # public, cacheable, signed list
GET  /v1/projects/{id}/trust-relationships  (+POST/PATCH/DELETE)   # dashboard (admin)
GET  /v1/projects/{id}/evidence?from=&to=&agent_uid=               # signed evidence bundle export
POST /v1/verify                           # optional hosted verifier for receivers that can't run the library
```

---

## 10. Acceptance tests (Phase 2 matrix)

| ID | Requirement |
|---|---|
| I01 | Agent app with the unchanged one-liner obtains and renews credentials automatically; app works if issuance fails (telemetry path), protected calls fail closed |
| I02 | Request with a valid project key but **no agent signature** is refused by the verifier (stolen-key case) |
| I03 | Tampered credential (one byte) is refused (`BAD_CREDENTIAL_SIGNATURE`) |
| I04 | Expired credential refused; child credential outliving its parent refused |
| I05 | Delegation that **widens** scope or spend limit is refused (`SCOPE_WIDENED`); narrowing is accepted |
| I06 | Unknown scope type is refused, not ignored |
| I07 | Revoking a parent revokes all children within the cache window; unknown revocation status ⇒ refuse |
| I08 | Replayed request (same nonce) refused; stale timestamp refused |
| I09 | Verifier works offline with a warm cache (no call to the issuer per request) |
| I10 | Private keys never appear in network payloads, logs, events or BigQuery (scan test) |
| I11 | Decision records are signed and hash-chained; modifying any record breaks verification |
| I12 | Cross-org: Org B accepts Org A's agent only for trusted scopes; untrusted issuer refused; no federation configured |
| I13 | Workload binding: credential issuance refused from a non-bound runtime when `required` |
| I14 | Standard's public conformance vectors pass in CI (if VAID adopted) |
| I15 | Phase 1 tests still pass; observed-identity agents keep working (backward compatible) |
| I16 | Load: credential issuance and verification p95 measured and reported (targets: issue < 200 ms, verify < 5 ms warm) |

---

## 11. Decisions required before building

| ID | Decision | Recommendation |
|---|---|---|
| D1 | Adopt **VAID** vs. mainstream standards (JWS/JWT + RFC 9421) | Review the VAID spec, license, Python reference implementation and conformance suite. Adopt if mature and permissively licensed; else use standards with a VAID-compatible mapping later |
| D2 | Relationship with **SYNTHERA** (their commercial platform) | Position AgentControl as control + policy + dashboard **on top of** identity; explore partnership; avoid claiming SYNTHERA integration without one |
| D3 | Key algorithm | Ed25519 if supported end to end (KMS + libraries); else EC P-256 |
| D4 | Credential TTL default | 1 h (bounded worst case for revocation lag) |
| D5 | Workload binding default | `optional` in Stage 1 → `required` for production environments later |
| D6 | Issuer domain | Custom domain before Stage 3 (partners pin it) |
| D7 | Hosted verifier | Offer `/v1/verify` for convenience, but recommend the local library (no per-request dependency on us) |
| D8 | First paying use case | Stage 1 in-company verified identity + backend enforcement (largest current demand) |

---

## 12. Milestones

| Milestone | Deliverables | Exit criteria |
|---|---|---|
| **M0: spec & spike** (1 wk) | D1–D3 decided; prototype sign/verify with KMS + chosen format | Spike verifies a signed request end to end |
| **M1: issuer** (2 wks) | KMS Terraform, issuer endpoints, public key + revocation routes, migrations | I03, I04, I10 pass |
| **M2: SDK auto-identity** (1–2 wks) | Per-agent keys, auto issuance/renewal, request signing, workload binding | I01, I13 pass; Phase 1 suite green |
| **M3: verifier library** (2 wks) | `agentcontrol-verify` (Python + Node), 12 checks, signed decision records | I02, I06, I08, I09, I11 pass |
| **M4: delegation** (2–3 wks) | Chains, attenuation, `on_behalf_of`, cascade revocation | I05, I07 pass |
| **M5: cross-org** (4–6 wks) | Trust relationships, outgoing signing, A2A, incoming-traffic view, conformance | I12, I14, I16 pass |
| **M6: dashboard & docs** (parallel) | Verified badges, identity tab, trust partners, evidence export, threat model update | Demo script for sales |

### Demo story (sales)
1. A stolen project key tries to refund $5,000 → **refused** (no agent signature).
2. The real billing agent refunds $20 → allowed, with signed evidence.
3. A sub-agent tries to widen $500 → $5,000 → **refused** (`SCOPE_WIDENED`).
4. The admin revokes the agent → all its sub-agents stop within 60 s.
5. A partner company's agent books via the verifier without any integration → allowed only for trusted scopes.

---

## 13. Risks and limitations

| Risk | Mitigation |
|---|---|
| Standard immaturity / vendor lock-in (VAID) | D1 review; abstraction via `IdentityProvider`; standards fallback |
| Big platforms ship native agent identity (Google, Microsoft, Okta) | Interoperate (accept their credentials as issuers); differentiate on policy, delegation, evidence and the dashboard |
| Revocation lag (cache window) | Short credential TTL (1 h), per-relationship cache window, push invalidation later |
| Key compromise of an agent process | Short TTL, workload binding, per-agent keys (blast radius = one agent), instant revoke |
| Verifier bugs that wrongly allow | Conformance vectors, negative test per refusal code, fuzzing, external review before GA, published advisories |
| Developer friction on the receiving side | Few-line middleware, hosted `/v1/verify` fallback, copy-paste snippets in the dashboard |
| Clock skew | Bounded skew window, NTP guidance, clear `STALE_REQUEST` errors |

**Honest limits (to state in docs and sales):** identity is not a sandbox; authenticated agents can
still be wrong or manipulated; trust is anchored in the issuer's HTTPS domain; revocation is as fresh
as the cache window; offline verification is only as current as the last fetch.

---

## 14. Phase 1 → Phase 2 compatibility

- Phase 1 agents keep working: identity level `observed`. The dashboard shows "Not cryptographically verified"
  until the SDK is upgraded; then the badge becomes "✅ Verified" automatically.
- Policies keep the same rule format; they gain an optional `require_identity_level: verified`.
- Event schema v2 is additive; BigQuery gains columns (nullable), and Phase 1 queries are unchanged.
- No change to the deployment model (labels, prefixes, Cloud Build, Terraform state).
