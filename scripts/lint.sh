#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT"
log "ruff"; uv run ruff check .
log "ruff format (check)"; uv run ruff format --check packages apps/event_writer apps/example_adk || true
log "mypy (SDK packages)"; uv run mypy
if [[ -d apps/web/node_modules ]]; then
  log "web lint + typecheck"; (cd apps/web && npm run lint && npx tsc --noEmit)
fi
if command -v terraform >/dev/null; then
  log "terraform fmt"; terraform fmt -check -recursive infra/terraform
fi
