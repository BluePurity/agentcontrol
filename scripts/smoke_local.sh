#!/usr/bin/env bash
# Local smoke: migrate, start API, seed demo, run the ADK demo, verify the denial.
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"
PORT="${PORT:-8765}"
API="http://127.0.0.1:$PORT"
(cd apps/api && uv run alembic upgrade head)
uv run uvicorn --factory agentcontrol_api.main:app_factory --app-dir apps/api --port "$PORT" --log-level warning &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT
for _ in $(seq 1 50); do curl -fsS "$API/healthz" >/dev/null 2>&1 && break; sleep 0.2; done
log "seeding demo"
uv run python scripts/seed_demo.py --api-url "$API" --email "smoke-$(date +%s)@example.com" | tee /tmp/ac_seed.txt
export AGENTCONTROL_API_URL="$API"
export AGENTCONTROL_API_KEY="$(grep AGENTCONTROL_API_KEY= apps/example_adk/.env.demo | cut -d= -f2)"
log "running ADK demo"
uv run python -m example_adk.run_demo 2>&1 | grep -v context_cache_config
log "smoke OK"
