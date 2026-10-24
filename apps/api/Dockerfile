# syntax=docker/dockerfile:1
# control-api image (also used by the `db-migrate` Cloud Run Job).
# Build from the REPO ROOT:  docker build -f apps/api/Dockerfile -t control-api .
#
# Run:      uvicorn --factory agentcontrol_api.main:app_factory (CMD below)
# Migrate:  alembic upgrade head   (WORKDIR /app holds alembic.ini + migrations/)

ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.12.15

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---------------------------------------------------------------- builder ----
FROM python:${PYTHON_VERSION}-slim AS builder
COPY --from=uv /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src

# 1) Dependency layer: only workspace metadata + lockfile, so source edits don't bust it.
#    uv validates the whole workspace against uv.lock, so every member's pyproject
#    (and the README referenced by `readme =`) must be present.
COPY pyproject.toml uv.lock ./
COPY packages/agentcontrol_core/pyproject.toml packages/agentcontrol_core/README.md packages/agentcontrol_core/
COPY packages/agentcontrol_adk/pyproject.toml packages/agentcontrol_adk/README.md packages/agentcontrol_adk/
COPY apps/api/pyproject.toml apps/api/
COPY apps/event_writer/pyproject.toml apps/event_writer/
COPY apps/example_adk/pyproject.toml apps/example_adk/
RUN uv sync --frozen --no-dev --no-install-workspace --package agentcontrol-api --extra gcp

# 2) Project layer: install workspace packages non-editable into the venv.
COPY packages/agentcontrol_core/ packages/agentcontrol_core/
COPY apps/api/ apps/api/
RUN uv sync --frozen --no-dev --no-editable --package agentcontrol-api --extra gcp

# ---------------------------------------------------------------- runtime ----
FROM python:${PYTHON_VERSION}-slim AS runtime
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
# Alembic config + migrations for the db-migrate job (script_location = migrations).
COPY --chown=app:app apps/api/alembic.ini /app/alembic.ini
COPY --chown=app:app apps/api/migrations /app/migrations

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080
USER 10001:10001
EXPOSE 8080
# Cloud Run injects PORT; shell form needed for expansion, `exec` keeps uvicorn as PID 1.
CMD ["sh", "-c", "exec uvicorn --factory agentcontrol_api.main:app_factory --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
