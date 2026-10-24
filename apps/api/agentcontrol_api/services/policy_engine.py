"""Deterministic policy evaluation (pure; no I/O).

Order (docs/policy-semantics.md):
1. agent must be registered and not blocked             -> DENY UNKNOWN_AGENT / AGENT_BLOCKED
2. collect enabled rules matching agent (or any-agent), action, optional tool_key
   and optional resource glob
3. any matching ``deny``                                  -> DENY EXPLICIT_DENY
4. any matching ``allow``                                 -> ALLOW EXPLICIT_ALLOW
5. otherwise                                              -> DENY MISSING_PERMISSION
Resource patterns are simple globs: ``*`` any run of chars, ``?`` one char, all else
literal (no user regex). A rule *with* a resource pattern never matches a request
without a resource.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from functools import lru_cache

MAX_PATTERN_LEN = 256


@dataclass(frozen=True)
class Rule:
    id: uuid.UUID
    agent_id: uuid.UUID | None
    action: str
    tool_key: str | None
    resource_pattern: str | None
    effect: str  # allow | deny
    priority: int = 100


@dataclass(frozen=True)
class Outcome:
    decision: str  # ALLOW | DENY
    reason_code: str
    reason: str
    policy_id: uuid.UUID | None = None


def validate_pattern(pattern: str) -> str:
    if not pattern or len(pattern) > MAX_PATTERN_LEN:
        raise ValueError("resource pattern must be 1-256 characters")
    if any(ord(c) < 32 for c in pattern):
        raise ValueError("resource pattern contains control characters")
    return pattern


@lru_cache(maxsize=4096)
def _compile(pattern: str) -> re.Pattern[str]:
    parts = []
    for ch in pattern:
        if ch == "*":
            parts.append(".*")
        elif ch == "?":
            parts.append(".")
        else:
            parts.append(re.escape(ch))
    return re.compile("".join(parts), re.DOTALL)


def glob_match(pattern: str, value: str) -> bool:
    return _compile(pattern).fullmatch(value) is not None


def evaluate(
    rules: list[Rule],
    *,
    agent_id: uuid.UUID | None,
    agent_status: str | None,
    action: str,
    tool_key: str,
    resource: str | None,
) -> Outcome:
    if agent_id is None:
        return Outcome("DENY", "UNKNOWN_AGENT", "Agent is not registered in this project/environment.")
    if agent_status == "blocked":
        return Outcome("DENY", "AGENT_BLOCKED", "Agent is blocked by an administrator.")
    matches: list[Rule] = []
    for r in rules:
        if r.agent_id is not None and r.agent_id != agent_id:
            continue
        if r.action != action:
            continue
        if r.tool_key is not None and r.tool_key != tool_key:
            continue
        if r.resource_pattern is not None:
            if resource is None or not glob_match(r.resource_pattern, resource):
                continue
        matches.append(r)
    matches.sort(key=lambda r: (r.priority, str(r.id)))
    for r in matches:
        if r.effect == "deny":
            return Outcome("DENY", "EXPLICIT_DENY", f"A deny rule blocks '{action}' for this agent.", r.id)
    for r in matches:
        if r.effect == "allow":
            return Outcome("ALLOW", "EXPLICIT_ALLOW", f"Allowed by rule for '{action}'.", r.id)
    return Outcome("DENY", "MISSING_PERMISSION", f"This agent has no permission for '{action}'.")
