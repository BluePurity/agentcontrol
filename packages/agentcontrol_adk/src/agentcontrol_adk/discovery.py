"""Best-effort static discovery of an ADK agent tree (agents, sub-agents, tools)."""

from __future__ import annotations

from typing import Any

from agentcontrol_core.redact import sanitize_label

MAX_AGENTS = 500


def tool_name_of(tool: Any) -> tuple[str, str] | None:
    """Return (name, kind) for a configured tool entry, or None if unnamed."""
    from google.adk.tools.base_tool import BaseTool
    from google.adk.tools.base_toolset import BaseToolset

    if isinstance(tool, BaseTool):
        return sanitize_label(tool.name), "tool"
    if isinstance(tool, BaseToolset):
        return sanitize_label(f"toolset:{type(tool).__name__}"), "toolset"
    if callable(tool) and getattr(tool, "__name__", None):
        return sanitize_label(tool.__name__), "function"
    return None


def discover_tree(root: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Walk ``root`` and its ``sub_agents``. Paths are ``root/child/grandchild``.

    Relationships here are *configured* (static ``sub_agents``), not proof that a
    handoff happened; runtime handoffs are reported separately as events.
    """
    agents: list[dict[str, Any]] = []
    tools: dict[str, dict[str, Any]] = {}
    stack: list[tuple[Any, str | None]] = [(root, None)]
    seen: set[int] = set()
    while stack and len(agents) < MAX_AGENTS:
        agent, parent_path = stack.pop()
        if agent is None or id(agent) in seen:
            continue
        seen.add(id(agent))
        name = sanitize_label(getattr(agent, "name", "agent"))
        path = f"{parent_path}/{name}" if parent_path else name
        agent_tools: list[str] = []
        for t in getattr(agent, "tools", None) or []:
            found = tool_name_of(t)
            if found is None:
                continue
            tname, kind = found
            agent_tools.append(tname)
            tools.setdefault(tname, {"name": tname, "kind": kind, "agents": []})["agents"].append(
                path
            )
        model = getattr(agent, "model", None)
        agents.append(
            {
                "path": path,
                "name": name,
                "parent_path": parent_path,
                "agent_type": type(agent).__name__[:64],
                "model": sanitize_label(model, 128) if isinstance(model, str) and model else None,
                "tools": agent_tools,
            }
        )
        for child in reversed(list(getattr(agent, "sub_agents", None) or [])):
            stack.append((child, path))
    return agents, list(tools.values())
