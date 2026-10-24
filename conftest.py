"""Shared pytest fixtures: migrated test database, in-process API client, tenant helpers."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

ROOT = Path(__file__).parent
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://localhost/agentcontrol_test?host=/tmp")

TABLES = ("analytics_events", "policy_decisions", "policy_revisions", "policies", "agent_tools", "agent_relationships",
          "agents", "tools", "installations", "sdk_credentials", "environments", "projects", "memberships",
          "audit_log", "security_events", "organizations", "users")


def _sync_url(url: str) -> str:
    return url.replace("+asyncpg", "+psycopg")


@pytest.fixture(scope="session")
def migrated_db() -> str:
    """Reset the test schema and run real Alembic migrations once per session."""
    from sqlalchemy import create_engine, text

    eng = create_engine(_sync_url(TEST_DATABASE_URL))
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "apps/api", check=True,
                   env={**os.environ, "DATABASE_URL": TEST_DATABASE_URL}, capture_output=True)
    return TEST_DATABASE_URL


@pytest.fixture
def clean_db(migrated_db: str) -> str:
    from sqlalchemy import create_engine, text

    eng = create_engine(_sync_url(migrated_db))
    with eng.begin() as conn:
        # A previous test's event loop may close before FastAPI finishes request cleanup,
        # leaving an idle-in-transaction connection that would block TRUNCATE.
        conn.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                          "WHERE datname = current_database() AND pid <> pg_backend_pid()"))
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
    eng.dispose()
    return migrated_db


@pytest.fixture
def settings(clean_db: str):
    from agentcontrol_api.config import Settings

    return Settings(app_env="test", database_url=clean_db, auth_mode="dev", event_bus="direct",
                    analytics_backend="postgres", key_cache_ttl_s=0.0, log_level="WARNING",
                    sdk_rate_limit_per_s=1000, sdk_rate_limit_burst=1000)


@pytest_asyncio.fixture
async def app(settings):
    from agentcontrol_api.main import create_app

    application = create_app(settings)
    yield application
    await application.state.ac.db.dispose()


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@dataclass
class Tenant:
    headers: dict[str, str]
    org_id: str
    project_id: str
    env_id: str
    api_key: str
    key_id: str

    @property
    def sdk(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}


async def login(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    r = await client.post("/v1/auth/dev-login", json={"email": email})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def make_tenant(client: httpx.AsyncClient, email: str, org: str = "Org", project: str = "proj",
                      scopes: list[str] | None = None) -> Tenant:
    h = await login(client, email)
    o = (await client.post("/v1/organizations", json={"name": org}, headers=h)).json()
    p = (await client.post(f"/v1/organizations/{o['id']}/projects", json={"name": project}, headers=h)).json()
    env = p["environments"][0]["id"]
    body = {"name": "k", "environment_id": env}
    if scopes:
        body["scopes"] = scopes
    k = (await client.post(f"/v1/projects/{p['id']}/keys", json=body, headers=h)).json()
    return Tenant(headers=h, org_id=o["id"], project_id=p["id"], env_id=env, api_key=k["api_key"], key_id=k["id"])


@pytest.fixture
def tenant_factory(client):
    async def _make(email: str = "owner@a.example.com", **kw) -> Tenant:
        return await make_tenant(client, email, **kw)
    return _make
