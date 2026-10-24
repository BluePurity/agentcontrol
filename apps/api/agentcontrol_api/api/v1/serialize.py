from __future__ import annotations

from datetime import datetime
from typing import Any

from ...models import Agent, Environment, Policy, Project, SdkCredential, Tool


def iso(v: datetime | None) -> str | None:
    return v.isoformat().replace("+00:00", "Z") if v else None


def dump_env(e: Environment) -> dict[str, Any]:
    return {"id": str(e.id), "name": e.name, "enforcement_mode": e.enforcement_mode, "created_at": iso(e.created_at)}


def dump_project(p: Project, envs: list[Environment], role: str) -> dict[str, Any]:
    return {"id": str(p.id), "organization_id": str(p.organization_id), "name": p.name, "role": role,
            "policy_version": p.policy_version, "protected_tool_patterns": list(p.protected_tool_patterns or []),
            "allow_content_capture": p.allow_content_capture, "created_at": iso(p.created_at),
            "environments": [dump_env(e) for e in envs]}


def dump_key(k: SdkCredential, env_name: str | None = None) -> dict[str, Any]:
    return {"id": str(k.id), "name": k.name, "key_prefix": f"ac_{k.key_prefix}_…", "environment_id": str(k.environment_id),
            "environment": env_name, "scopes": list(k.scopes), "status": k.status, "created_at": iso(k.created_at),
            "expires_at": iso(k.expires_at), "revoked_at": iso(k.revoked_at), "last_used_at": iso(k.last_used_at)}


def dump_agent(a: Agent) -> dict[str, Any]:
    return {"id": str(a.id), "agent_uid": a.agent_uid, "agent_path": a.agent_path, "display_name": a.display_name,
            "environment_id": str(a.environment_id), "installation_id": str(a.installation_id),
            "framework": a.framework, "agent_type": a.agent_type, "model": a.model, "status": a.status,
            "identity": "observed_via_sdk", "verified": False,
            "first_seen_at": iso(a.first_seen_at), "last_seen_at": iso(a.last_seen_at)}


def dump_tool(t: Tool) -> dict[str, Any]:
    return {"id": str(t.id), "tool_key": t.tool_key, "display_name": t.display_name, "kind": t.kind,
            "protected": t.protected, "action": t.action or t.tool_key, "resource_arg": t.resource_arg,
            "discovered_at": iso(t.discovered_at), "last_seen_at": iso(t.last_seen_at)}


def dump_policy(p: Policy) -> dict[str, Any]:
    return {"id": str(p.id), "environment_id": str(p.environment_id) if p.environment_id else None,
            "agent_id": str(p.agent_id) if p.agent_id else None, "tool_key": p.tool_key, "action": p.action,
            "resource_pattern": p.resource_pattern, "effect": p.effect, "enabled": p.enabled,
            "priority": p.priority, "description": p.description, "version": p.version,
            "created_by": str(p.created_by) if p.created_by else None,
            "updated_by": str(p.updated_by) if p.updated_by else None,
            "created_at": iso(p.created_at), "updated_at": iso(p.updated_at)}
