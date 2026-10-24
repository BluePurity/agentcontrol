# shellcheck shell=bash
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export DATABASE_URL="${DATABASE_URL:-postgresql+asyncpg://localhost/agentcontrol?host=/tmp}"
log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
