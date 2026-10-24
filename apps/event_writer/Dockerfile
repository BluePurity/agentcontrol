# syntax=docker/dockerfile:1
# event-writer image (Pub/Sub push -> BigQuery).
# Build from the REPO ROOT:  docker build -f apps/event_writer/Dockerfile -t event-writer .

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

# 1) Dependency layer (all workspace member manifests are needed to validate uv.lock).
COPY pyproject.toml uv.lock ./
COPY packages/agentcontrol_core/pyproject.toml packages/agentcontrol_core/README.md packages/agentcontrol_core/
COPY packages/agentcontrol_adk/pyproject.toml packages/agentcontrol_adk/README.md packages/agentcontrol_adk/
COPY apps/api/pyproject.toml apps/api/
COPY apps/event_writer/pyproject.toml apps/event_writer/
COPY apps/example_adk/pyproject.toml apps/example_adk/
# agentcontrol-writer depends on agentcontrol-api[gcp], so the gcp extra comes in transitively.
RUN uv sync --frozen --no-dev --no-install-workspace --package agentcontrol-writer

# 2) Project layer: writer + its workspace deps (api, core), non-editable.
COPY packages/agentcontrol_core/ packages/agentcontrol_core/
COPY apps/api/ apps/api/
COPY apps/event_writer/ apps/event_writer/
RUN uv sync --frozen --no-dev --no-editable --package agentcontrol-writer

# ---------------------------------------------------------------- runtime ----
FROM python:${PYTHON_VERSION}-slim AS runtime
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080
USER 10001:10001
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn --factory agentcontrol_writer.main:app_factory --host 0.0.0.0 --port ${PORT:-8080} --no-server-header"]
