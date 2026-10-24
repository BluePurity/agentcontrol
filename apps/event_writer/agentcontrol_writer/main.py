"""event-writer: Pub/Sub push endpoint -> BigQuery (or Postgres for local pipeline tests).

Delivery semantics (at-least-once):
* 204  -> rows durably written; Pub/Sub acks.
* 503  -> transient sink failure; Pub/Sub redelivers with backoff (duplicates are
          fine: reads dedup on event_id).
* 400  -> poison message (undecodable / wrong version / invalid rows). Non-2xx so it
          is retried up to max_delivery_attempts and then dead-lettered to the DLQ.
Authentication: Cloud Run IAM (only the push service account has run.invoker) plus an
in-app OIDC check of audience + service-account email when PUSH_AUDIENCE is set.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from typing import Any, Literal

from agentcontrol_api.analytics.rows import row_from_json
from agentcontrol_api.analytics.sinks import MESSAGE_VERSION, EventSink, TransientSinkError
from agentcontrol_api.logging_setup import configure_logging
from agentcontrol_api.models import ANALYTICS_COLUMNS
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("agentcontrol.writer")

REQUIRED_ROW_FIELDS = (
    "event_id",
    "schema_version",
    "event_timestamp",
    "organization_id",
    "project_id",
    "source_type",
    "event_type",
)


class WriterSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    log_level: str = "INFO"
    bq_write_method: Literal["storage_write", "insert_all", "postgres"] = "storage_write"
    gcp_project_id: str | None = None
    bq_dataset: str = "agentcontrol_analytics"
    bq_table: str = "agent_events_v1"
    database_url: str = "postgresql+asyncpg://localhost/agentcontrol"
    push_audience: str | None = None
    push_service_account: str | None = None
    max_rows_per_message: int = 1000


class PoisonMessage(Exception):
    pass


def build_sink(s: WriterSettings) -> EventSink:
    if s.bq_write_method == "postgres":
        from agentcontrol_api.analytics.sinks import PostgresSink
        from agentcontrol_api.config import Settings
        from agentcontrol_api.db import Database

        return PostgresSink(Database(Settings(database_url=s.database_url)).sessionmaker)
    if not s.gcp_project_id:
        raise RuntimeError("GCP_PROJECT_ID is required for BigQuery write methods")
    if s.bq_write_method == "insert_all":
        from agentcontrol_api.analytics.sinks import BigQueryInsertAllSink

        return BigQueryInsertAllSink(s.gcp_project_id, s.bq_dataset, s.bq_table)
    from agentcontrol_api.analytics.sinks import BigQueryStorageWriteSink

    return BigQueryStorageWriteSink(s.gcp_project_id, s.bq_dataset, s.bq_table)


def decode_push(envelope: Any, max_rows: int) -> list[dict[str, Any]]:
    """Decode a Pub/Sub push envelope into analytics rows, or raise PoisonMessage."""
    if not isinstance(envelope, dict) or not isinstance(envelope.get("message"), dict):
        raise PoisonMessage("not a pubsub push envelope")
    msg = envelope["message"]
    try:
        data = json.loads(base64.b64decode(msg.get("data") or "", validate=True))
    except (binascii.Error, ValueError) as exc:
        raise PoisonMessage("undecodable data") from exc
    if (
        not isinstance(data, dict)
        or data.get("v") != MESSAGE_VERSION
        or not isinstance(data.get("rows"), list)
    ):
        raise PoisonMessage("unsupported message version")
    rows = data["rows"]
    if len(rows) > max_rows:
        raise PoisonMessage("too many rows")
    out = []
    attrs = msg.get("attributes") or {}
    for raw in rows:
        if not isinstance(raw, dict) or any(raw.get(f) in (None, "") for f in REQUIRED_ROW_FIELDS):
            raise PoisonMessage("row missing required fields")
        # Tenant attributes are set by control-api at publish time; rows must agree.
        if attrs.get("project_id") and raw["project_id"] != attrs["project_id"]:
            raise PoisonMessage("row tenant does not match message attributes")
        unknown = set(raw) - set(ANALYTICS_COLUMNS)
        if unknown:
            raise PoisonMessage(f"unknown columns {sorted(unknown)[:3]}")
        try:
            out.append(row_from_json(raw))
        except (ValueError, TypeError) as exc:
            raise PoisonMessage("bad field value") from exc
    return out


def verify_push_token(request: Request, settings: WriterSettings) -> bool:
    if not settings.push_audience:
        return True  # Cloud Run IAM still requires an authenticated invoker
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return False
    try:
        from google.auth.transport import requests as grequests  # type: ignore[import-not-found]
        from google.oauth2 import id_token  # type: ignore[import-not-found]

        claims = id_token.verify_oauth2_token(
            header[7:], grequests.Request(), audience=settings.push_audience
        )
    except Exception:  # noqa: BLE001
        return False
    if settings.push_service_account and claims.get("email") != settings.push_service_account:
        return False
    return bool(claims.get("email_verified", True))


def create_app(settings: WriterSettings | None = None, sink: EventSink | None = None) -> FastAPI:
    settings = settings or WriterSettings()
    configure_logging(settings.log_level)
    app = FastAPI(title="AgentControl event-writer", docs_url=None, redoc_url=None)
    state: dict[str, EventSink] = {}

    def get_sink() -> EventSink:
        if "sink" not in state:
            state["sink"] = sink or build_sink(settings)
        return state["sink"]

    @app.get("/health")
    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.post("/pubsub/push")
    async def push(request: Request) -> Response:
        if not verify_push_token(request, settings):
            return JSONResponse({"detail": "forbidden"}, status_code=403)
        try:
            envelope = await request.json()
        except ValueError:
            log.error("poison message: invalid json envelope")
            return JSONResponse({"detail": "invalid envelope"}, status_code=400)
        message_id = (
            (envelope.get("message") or {}).get("messageId") if isinstance(envelope, dict) else None
        )
        try:
            rows = decode_push(envelope, settings.max_rows_per_message)
        except PoisonMessage as exc:
            log.error(
                "poison message id=%s reason=%s (will dead-letter after max attempts)",
                message_id,
                exc,
            )
            return JSONResponse({"detail": str(exc)}, status_code=400)
        try:
            await get_sink().write(rows)
        except TransientSinkError as exc:
            log.warning("transient sink error id=%s: %s", message_id, exc)
            return JSONResponse({"detail": "retry"}, status_code=503)
        except ValueError as exc:
            log.error("rows rejected by sink id=%s: %s", message_id, exc)
            return JSONResponse({"detail": "rows rejected"}, status_code=400)
        except Exception:
            log.exception("unexpected sink failure id=%s", message_id)
            return JSONResponse({"detail": "retry"}, status_code=503)
        log.info("wrote rows=%d id=%s", len(rows), message_id)
        return Response(status_code=204)

    return app


def app_factory() -> FastAPI:  # uvicorn --factory agentcontrol_writer.main:app_factory
    return create_app()
