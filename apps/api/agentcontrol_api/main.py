"""control-api: FastAPI app factory."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import __version__
from .api.v1 import analytics, orgs, policies, projects, sdk
from .config import Settings, get_settings
from .logging_setup import configure_logging, request_id_var
from .state import AppState, build_state

log = logging.getLogger("agentcontrol.api")


def create_app(settings: Settings | None = None, state: AppState | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    app_state = state or build_state(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await app_state.db.dispose()

    app = FastAPI(title="AgentControl API", version=__version__, lifespan=lifespan,
                  docs_url="/docs" if settings.app_env in ("local", "test", "dev") else None,
                  redoc_url=None)
    app.state.ac = app_state

    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type",
                                                                        "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        rid = rid[:64] if rid.replace("-", "").isalnum() else uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            length = int(request.headers.get("content-length") or 0)
            if length > settings.max_request_bytes:
                response = JSONResponse({"detail": "request too large"}, status_code=413)
            else:
                response = await call_next(request)
        except Exception:
            log.exception("unhandled error")
            response = JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
        finally:
            request_id_var.reset(token)
        latency = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        # path only: never log query strings or headers (may contain tokens)
        log.info("%s %s %s", request.method, request.url.path, response.status_code,
                 extra={"http": {"method": request.method, "path": request.url.path,
                                 "status": response.status_code}, "latency_ms": latency})
        return response

    # Cloud Run's front end reserves some paths ending in "z" (e.g. /healthz returns a Google 404
    # externally; in-container probes still reach it). /health is the external alias.
    @app.get("/health", tags=["health"])
    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["health"])
    async def readyz() -> JSONResponse:
        try:
            async with app_state.db.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ready"})

    for r in (sdk.router, orgs.router, projects.router, policies.router, analytics.router):
        app.include_router(r)
    return app


def app_factory() -> FastAPI:  # uvicorn --factory agentcontrol_api.main:app_factory
    return create_app()
