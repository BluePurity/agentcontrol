#!/usr/bin/env bash
# Local dev: migrate, then run control-api (:8000) and dashboard (:3000) with reload.
#   scripts/dev.sh            # api + web
#   scripts/dev.sh api        # api only
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"
log "syncing python deps"; uv sync -q
log "migrating $DATABASE_URL"; (cd apps/api && uv run alembic upgrade head)
pids=()
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT INT TERM
log "control-api on http://localhost:8000 (docs: /docs)"
uv run uvicorn --factory agentcontrol_api.main:app_factory --app-dir apps/api --reload \
  --reload-dir apps/api --reload-dir packages --port 8000 &
pids+=($!)
if [[ "${1:-all}" != "api" ]]; then
  log "dashboard on http://localhost:3000"
  (cd apps/web && { [[ -d node_modules ]] || npm ci; } && API_URL=http://localhost:8000 npm run dev) &
  pids+=($!)
fi
wait
