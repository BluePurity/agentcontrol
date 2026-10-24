#!/usr/bin/env bash
# Post-deploy smoke test for a deployed AgentControl control-api.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/smoke_gcp.sh [--api-url URL] [--timeout SECONDS]

Required environment:
  API_URL                 control-api base URL (or --api-url), e.g. https://control-api-123.us-central1.run.app
  AGENTCONTROL_API_KEY    SDK project key (ac_...) with ingest + policy scopes, created in the dashboard.
                          Dev auth is not available in cloud, so a real key is required.

Optional (BigQuery dedup check, skipped if `bq` is missing or any of these are unset):
  GCP_PROJECT_ID          project holding agentcontrol_analytics.agent_events_v1
  SMOKE_ORG_ID            organization_id the key belongs to (dashboard: org settings)
  SMOKE_PROJECT_ID        project_id the key belongs to
  BQ_WAIT_S               seconds to wait for the event to land (default 180)

Checks:
  1. GET  /healthz                         -> 200
  2. POST /v1/events/batch (1 synthetic)   -> 202, accepted=1
  3. POST /v1/policy/evaluate unknown agent -> DENY / UNKNOWN_AGENT
  4. (optional) bq query using infra/bigquery/dedup_query_template.sql -> exactly 1 deduped row
USAGE
}

TIMEOUT=15
while [[ $# -gt 0 ]]; do
  case "$1" in
    --api-url) API_URL="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

: "${API_URL:?API_URL is required (see --help)}"
: "${AGENTCONTROL_API_KEY:?AGENTCONTROL_API_KEY is required (see --help)}"
API_URL="${API_URL%/}"
for tool in curl python3; do
  command -v "$tool" >/dev/null || { echo "missing required tool: $tool" >&2; exit 2; }
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAILED=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILED=1; }

json_get() { # json_get FILE KEY -> prints value ("" if missing)
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); v=d.get(sys.argv[2], ""); print(v if v is not None else "")' "$1" "$2" 2>/dev/null || true
}

# --- 1. health ---------------------------------------------------------------
code=$(curl -sS -o "$TMP/health.json" -w '%{http_code}' --max-time "$TIMEOUT" "$API_URL/healthz" || echo 000)
[[ "$code" == "200" ]] && pass "GET /healthz -> 200" || fail "GET /healthz -> $code"

# --- 2. ingest one synthetic event ---------------------------------------------
EVENT_ID="smoke-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
NOW="$(python3 -c 'from datetime import datetime, timezone; print(datetime.now(timezone.utc).isoformat())')"
cat > "$TMP/batch.json" <<JSON
{"events": [{
  "event_id": "$EVENT_ID",
  "schema_version": 1,
  "event_timestamp": "$NOW",
  "source_type": "internal_sdk",
  "source_name": "smoke",
  "sdk_version": "smoke",
  "event_type": "sdk_health",
  "attributes": {}
}]}
JSON
code=$(curl -sS -o "$TMP/ingest.json" -w '%{http_code}' --max-time "$TIMEOUT" \
  -H "Authorization: Bearer $AGENTCONTROL_API_KEY" -H 'Content-Type: application/json' \
  --data-binary @"$TMP/batch.json" "$API_URL/v1/events/batch" || echo 000)
accepted="$(json_get "$TMP/ingest.json" accepted)"
if [[ "$code" == "202" && "$accepted" == "1" ]]; then
  pass "POST /v1/events/batch -> 202 accepted=1 (event_id=$EVENT_ID)"
else
  fail "POST /v1/events/batch -> $code accepted=${accepted:-?} body=$(head -c 300 "$TMP/ingest.json" 2>/dev/null)"
fi

# --- 3. policy evaluate for an unknown agent -----------------------------------
REQ_ID="smoke-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
cat > "$TMP/eval.json" <<JSON
{"request_id": "$REQ_ID", "source_name": "smoke", "agent_path": "smoke/unknown-agent-$REQ_ID",
 "tool_name": "smoke_tool", "action": "read"}
JSON
code=$(curl -sS -o "$TMP/decision.json" -w '%{http_code}' --max-time "$TIMEOUT" \
  -H "Authorization: Bearer $AGENTCONTROL_API_KEY" -H 'Content-Type: application/json' \
  --data-binary @"$TMP/eval.json" "$API_URL/v1/policy/evaluate" || echo 000)
decision="$(json_get "$TMP/decision.json" decision)"
reason="$(json_get "$TMP/decision.json" reason_code)"
if [[ "$code" == "200" && "$decision" == "DENY" && "$reason" == "UNKNOWN_AGENT" ]]; then
  pass "POST /v1/policy/evaluate -> DENY UNKNOWN_AGENT"
else
  fail "POST /v1/policy/evaluate -> $code decision=${decision:-?} reason=${reason:-?}"
fi

# --- 4. optional BigQuery dedup count ------------------------------------------
if ! command -v bq >/dev/null; then
  echo "SKIP  BigQuery check: bq CLI not installed"
elif [[ -z "${GCP_PROJECT_ID:-}" || -z "${SMOKE_ORG_ID:-}" || -z "${SMOKE_PROJECT_ID:-}" ]]; then
  echo "SKIP  BigQuery check: set GCP_PROJECT_ID, SMOKE_ORG_ID and SMOKE_PROJECT_ID to enable"
elif [[ ! "$GCP_PROJECT_ID" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]]; then
  fail "GCP_PROJECT_ID is not a valid project id"
else
  # Reuse the template's dedup CTE (everything up to the closing paren) and count our event.
  { sed "s/PROJECT_ID/${GCP_PROJECT_ID}/g" "$ROOT/infra/bigquery/dedup_query_template.sql" \
      | grep -v '^--' | awk '{print} /^\)/{exit}'
    echo "SELECT COUNT(*) AS n FROM d WHERE event_id = @eid"; } > "$TMP/count.sql"
  START="$(python3 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc)-timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"))')"
  END="$(python3 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc)+timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"))')"
  deadline=$(( $(date +%s) + ${BQ_WAIT_S:-180} ))
  n=0
  while :; do
    n=$(bq query --project_id="$GCP_PROJECT_ID" --use_legacy_sql=false --format=csv --quiet \
          --maximum_bytes_billed=1000000000 \
          --parameter="org:STRING:$SMOKE_ORG_ID" --parameter="proj:STRING:$SMOKE_PROJECT_ID" \
          --parameter="start:TIMESTAMP:$START" --parameter="end:TIMESTAMP:$END" \
          --parameter="eid:STRING:$EVENT_ID" "$(cat "$TMP/count.sql")" | tail -n 1 || echo 0)
    [[ "$n" == "1" || $(date +%s) -ge $deadline ]] && break
    sleep 10
  done
  [[ "$n" == "1" ]] && pass "BigQuery dedup count for $EVENT_ID = 1" \
                    || fail "BigQuery dedup count for $EVENT_ID = ${n:-?} (pipeline lag or failure; check event-writer logs / DLQ)"
fi

if [[ $FAILED -ne 0 ]]; then
  echo "SMOKE FAILED"; exit 1
fi
echo "SMOKE OK"
