#!/usr/bin/env bash
# Runs every local automated test. Needs local Postgres (TEST_DATABASE_URL overrides).
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"
createdb -h /tmp agentcontrol_test 2>/dev/null || true
log "python: SDK, API, writer, contracts, e2e"; uv run pytest "$@"
if [[ -d apps/web/node_modules ]]; then log "web unit tests"; (cd apps/web && npm test); fi
if command -v terraform >/dev/null; then
  for env in dev staging; do
    log "terraform validate ($env)"
    terraform -chdir="infra/terraform/environments/$env" init -backend=false -input=false >/dev/null
    terraform -chdir="infra/terraform/environments/$env" validate
  done
fi
