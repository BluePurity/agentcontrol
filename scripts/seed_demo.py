#!/usr/bin/env python
"""Seed a local AgentControl with the procurement demo (dev auth only).

Creates org + project + dev environment + SDK key, registers the demo agent tree via
the SDK discovery endpoint, and applies apps/example_adk/example_adk/policies.yaml.
Writes the key to apps/example_adk/.env.demo and prints the export commands.

    uv run python scripts/seed_demo.py [--api-url http://localhost:8000] [--email demo@example.com]
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "apps/example_adk/example_adk/policies.yaml"


def _check(r: httpx.Response) -> Any:
    if r.status_code >= 400:
        raise SystemExit(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text}")
    return r.json() if r.content else None


async def firebase_id_token(api_key: str, email: str, password: str) -> str:
    """Sign in with Firebase Auth (email/password) via the Identity Toolkit REST API."""
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(
            f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={api_key}",
            json={"email": email, "password": password, "returnSecureToken": True},
        )
        if r.status_code != 200:
            raise SystemExit(
                f"Firebase sign-in failed: {r.json().get('error', {}).get('message', r.status_code)}"
            )
        return r.json()["idToken"]


async def seed(
    api_url: str,
    email: str = "demo@example.com",
    org_name: str = "Demo Org",
    project_name: str = "procurement-demo",
    enforcement_mode: str = "enforce",
    id_token: str | None = None,
) -> dict[str, str]:
    from agentcontrol_adk import discover_tree
    from example_adk.agents import build_root_agent

    async with httpx.AsyncClient(base_url=api_url, timeout=10) as c:
        if id_token:
            token = id_token
        else:
            token = _check(await c.post("/v1/auth/dev-login", json={"email": email}))["token"]
        h = {"Authorization": f"Bearer {token}"}
        orgs = _check(await c.get("/v1/me", headers=h))["organizations"]
        org = next((o for o in orgs if o["name"] == org_name), None) or _check(
            await c.post("/v1/organizations", json={"name": org_name}, headers=h)
        )
        projects = _check(await c.get(f"/v1/organizations/{org['id']}/projects", headers=h))
        project = next((p for p in projects if p["name"] == project_name), None) or _check(
            await c.post(
                f"/v1/organizations/{org['id']}/projects", json={"name": project_name}, headers=h
            )
        )
        pid = project["id"]
        env = next(e for e in project["environments"] if e["name"] == "dev")
        _check(
            await c.patch(
                f"/v1/projects/{pid}/environments/{env['id']}",
                headers=h,
                json={"enforcement_mode": enforcement_mode},
            )
        )
        key = _check(
            await c.post(
                f"/v1/projects/{pid}/keys",
                headers=h,
                json={"name": "demo key", "environment_id": env["id"]},
            )
        )["api_key"]

        agents, tools = discover_tree(build_root_agent())
        _check(
            await c.post(
                "/v1/discovery/sync",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "source_name": "procurement_demo",
                    "framework_name": "google_adk",
                    "agents": agents,
                    "tools": tools,
                },
            )
        )
        by_name = {
            a["display_name"]: a["id"]
            for a in _check(
                await c.get(f"/v1/projects/{pid}/agents?environment_id={env['id']}", headers=h)
            )["agents"]
        }

        existing = {
            (p["agent_id"], p["action"], p["resource_pattern"], p["effect"])
            for p in _check(await c.get(f"/v1/projects/{pid}/policies", headers=h))["policies"]
        }
        for rule in yaml.safe_load(POLICIES.read_text())["rules"]:
            agent_id = by_name[rule["agent"]]
            sig = (agent_id, rule["action"], rule.get("resource"), rule["effect"])
            if sig in existing:
                continue
            _check(
                await c.post(
                    f"/v1/projects/{pid}/policies",
                    headers=h,
                    json={
                        "agent_id": agent_id,
                        "action": rule["action"],
                        "resource_pattern": rule.get("resource"),
                        "effect": rule["effect"],
                        "description": "demo seed",
                    },
                )
            )
    return {
        "api_key": key,
        "project_id": pid,
        "environment_id": env["id"],
        "organization_id": org["id"],
        "token": token,
    }


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--api-url", default=os.environ.get("AGENTCONTROL_API_URL", "http://localhost:8000")
    )
    ap.add_argument("--email", default="demo@example.com")
    ap.add_argument("--mode", choices=["enforce", "observe"], default="enforce")
    ap.add_argument(
        "--firebase-api-key",
        default=os.environ.get("FIREBASE_WEB_API_KEY"),
        help="sign in via Firebase (cloud). Password from AGENTCONTROL_SEED_PASSWORD.",
    )
    args = ap.parse_args()
    id_token = None
    if args.firebase_api_key:
        password = os.environ.get("AGENTCONTROL_SEED_PASSWORD")
        if not password:
            raise SystemExit("set AGENTCONTROL_SEED_PASSWORD for Firebase sign-in")
        id_token = asyncio.run(firebase_id_token(args.firebase_api_key, args.email, password))
    out = asyncio.run(seed(args.api_url, args.email, enforcement_mode=args.mode, id_token=id_token))
    env_file = ROOT / "apps/example_adk/.env.demo"
    env_file.write_text(
        f"AGENTCONTROL_API_URL={args.api_url}\nAGENTCONTROL_API_KEY={out['api_key']}\n"
    )
    env_file.chmod(0o600)
    print(
        f"Seeded project {out['project_id']} (dev, {args.mode}). Key written to {env_file.relative_to(ROOT)}"
    )
    print(
        f"\n  export AGENTCONTROL_API_URL={args.api_url}\n  export AGENTCONTROL_API_KEY={out['api_key']}\n"
    )
    print("Then: uv run python -m example_adk.run_demo   |  dashboard login: " + args.email)


if __name__ == "__main__":
    main()
