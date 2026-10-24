"""Insights: turn raw registry + analytics facts into ranked, plain-language findings.

Pure (no I/O) so every rule is unit-testable. Severity meaning, shown to users as:
* ``critical`` -> "Needs fix"       something is broken or unsafe right now
* ``warning``  -> "Needs attention" risky, misconfigured or worth reviewing
* ``info``     -> "FYI"             context, not a problem
Each finding carries a dashboard ``href`` (relative; the UI keeps project/env/range).
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
RISKY_TOOL = re.compile(
    r"(pay|payment|refund|transfer|wire|charge|delete|remove|drop|destroy|purge|execute|exec|send|email|"
    r"publish|deploy|grant|revoke|withdraw|approve|shell|sql|write)",
    re.IGNORECASE,
)
POLICY_FAILURE_REASONS = {"POLICY_TIMEOUT", "POLICY_UNAVAILABLE", "POLICY_AUTH_FAILED"}
KEY_MISUSE_KINDS = {"revoked_key_used", "expired_key_used", "invalid_key_secret"}


@dataclass
class Facts:
    now: datetime
    window_label: str
    totals: dict[str, Any]
    denials: list[dict[str, Any]]  # denial_breakdown rows
    sdk_drops: dict[str, Any]
    environments: list[dict[str, Any]]  # {id, name, enforcement_mode}
    environment_id: str | None
    tools: list[dict[str, Any]]  # {tool_key, protected, action}
    protected_patterns: list[str]
    sdk_protected_tools: set[str]  # tools the SDK has sent for policy evaluation
    policies: list[dict[str, Any]]  # {action, effect, enabled}
    keys: list[dict[str, Any]]  # {name, status, expires_at, last_used_at, created_at}
    security_counts: dict[str, int]  # kind -> count in window
    agents: list[dict[str, Any]]  # {display_name, status}
    last_event_at: datetime | None


@dataclass
class Finding:
    id: str
    severity: str
    category: str  # security | reliability | policy | setup | data
    title: str
    detail: str
    href: str
    action: str
    count: int | None = None
    items: list[str] = field(default_factory=list)

    def dump(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "severity": self.severity,
            "category": self.category,
            "title": self.title,
            "detail": self.detail,
            "count": self.count,
            "items": self.items[:5],
            "action": {"label": self.action, "href": self.href},
        }


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _ago(delta: timedelta) -> str:
    hours = delta.total_seconds() / 3600
    return f"{hours:.0f}h" if hours < 48 else f"{hours / 24:.0f}d"


def _is_protected(tool: dict[str, Any], f: Facts) -> bool:
    key = tool["tool_key"]
    return (
        bool(tool.get("protected"))
        or key in f.sdk_protected_tools
        or any(fnmatch.fnmatchcase(key, p) for p in f.protected_patterns)
    )


def build_insights(f: Facts) -> dict[str, Any]:  # noqa: C901 - a flat list of rules reads best
    out: list[Finding] = []
    checks: list[dict[str, str]] = []
    t = f.totals
    runs, would, denied = (
        int(t.get("runs") or 0),
        int(t.get("would_denials") or 0),
        int(t.get("denials") or 0),
    )

    def check(cid: str, label: str, ok: bool) -> None:
        checks.append({"id": cid, "label": label, "status": "pass" if ok else "fail"})

    # --- setup -----------------------------------------------------------------
    if not f.agents and not f.last_event_at:
        out.append(
            Finding(
                "connect_first_agent",
                "info",
                "setup",
                "Connect your first agent",
                "No agents have reported yet. Create a key and add AgentControlPlugin to your ADK app.",
                "/onboarding",
                "Open setup guide",
            )
        )

    # --- security --------------------------------------------------------------
    misuse = {k: v for k, v in f.security_counts.items() if k in KEY_MISUSE_KINDS and v}
    if misuse:
        n = sum(misuse.values())
        out.append(
            Finding(
                "key_misuse",
                "critical",
                "security",
                f"{_plural(n, 'request')} used a revoked or invalid SDK key",
                "Something still has an old or wrong key. If you didn't expect this, the key may be leaked: rotate it.",
                "/security?tab=alerts",
                "Review key activity",
                n,
                sorted(misuse),
            )
        )
    check("key_misuse", "No revoked or invalid key use", not misuse)

    unknown = f.security_counts.get("unknown_agent", 0)
    if unknown:
        out.append(
            Finding(
                "unknown_agent",
                "warning",
                "security",
                f"{_plural(unknown, 'call')} from unregistered agents were denied",
                "An agent that was never discovered tried a protected action. A renamed agent or app creates a new identity.",
                "/security?tab=alerts",
                "See which agent",
                unknown,
            )
        )

    # --- reliability -----------------------------------------------------------
    policy_fail = [d for d in f.denials if d.get("reason_code") in POLICY_FAILURE_REASONS]
    if policy_fail:
        n = sum(int(d["n"]) for d in policy_fail)
        out.append(
            Finding(
                "policy_unreachable",
                "critical",
                "reliability",
                f"{_plural(n, 'protected action')} blocked because the policy check failed",
                "The SDK could not reach the policy service in time and failed closed. Check API latency and SDK keys.",
                "/security?tab=alerts",
                "See blocked calls",
                n,
                sorted({d.get("tool_name") or "?" for d in policy_fail}),
            )
        )
    check("policy_reachable", "Policy checks answering in time", not policy_fail)

    error_rate = float(t.get("error_rate") or 0)
    if runs >= 5 and error_rate >= 0.10:
        out.append(
            Finding(
                "high_error_rate",
                "critical",
                "reliability",
                f"{error_rate:.0%} of runs failed in the last {f.window_label}",
                f"{t.get('failed_runs', 0)} of {runs} runs ended with an error.",
                "/traces?status=error",
                "Open failing traces",
                int(t.get("failed_runs") or 0),
            )
        )
    elif runs >= 5 and error_rate >= 0.02:
        out.append(
            Finding(
                "elevated_error_rate",
                "warning",
                "reliability",
                f"{error_rate:.1%} of runs failed in the last {f.window_label}",
                "Error rate is above 2%. Check the failing traces for a common cause.",
                "/traces?status=error",
                "Open failing traces",
                int(t.get("failed_runs") or 0),
            )
        )
    check("error_rate", f"Run error rate {error_rate:.1%}", error_rate < 0.02 or runs < 5)

    if f.last_event_at and f.agents:
        silent = f.now - f.last_event_at
        if silent > timedelta(hours=24):
            out.append(
                Finding(
                    "ingestion_stalled",
                    "warning",
                    "data",
                    f"No events for {_ago(silent)}",
                    "Agents that used to report have gone quiet. They may be stopped, or the SDK key/URL changed.",
                    "/settings",
                    "Check SDK setup",
                )
            )
        check(
            "telemetry_flowing", "Telemetry received in the last 24h", silent <= timedelta(hours=24)
        )

    dropped = int(f.sdk_drops.get("dropped_queue_full") or 0) + int(
        f.sdk_drops.get("dropped_send_failed") or 0
    )
    if dropped:
        out.append(
            Finding(
                "telemetry_drops",
                "warning",
                "data",
                f"SDK dropped {_plural(dropped, 'event')}",
                "Analytics may be incomplete. The SDK buffer filled up or the API was unreachable.",
                "/overview",
                "View SDK health",
                dropped,
            )
        )
    check("no_drops", "No telemetry dropped by the SDK", not dropped)

    # --- policy ----------------------------------------------------------------
    if would:
        top = [d for d in f.denials if d.get("decision") == "WOULD_DENY"]
        out.append(
            Finding(
                "would_deny",
                "warning",
                "policy",
                f"{_plural(would, 'tool call')} would be blocked if you switch to enforce",
                "Observe mode let these through. Add allow rules for legitimate calls before enforcing.",
                "/security?decision=WOULD_DENY",
                "Review would-deny calls",
                would,
                [f"{d.get('agent_path')} → {d.get('tool_name')}" for d in top],
            )
        )

    repeated = [
        d
        for d in f.denials
        if d.get("decision") == "DENY"
        and d.get("reason_code") == "MISSING_PERMISSION"
        and int(d["n"]) >= 5
    ]
    if repeated:
        out.append(
            Finding(
                "repeated_denials",
                "warning",
                "policy",
                "An agent keeps trying actions it isn't allowed to do",
                "Either a rule is missing for legitimate work, or the agent is misbehaving. Decide which.",
                "/security?decision=DENY",
                "Review denials",
                sum(int(d["n"]) for d in repeated),
                [f"{d.get('agent_path')} → {d.get('tool_name')} ({d['n']}×)" for d in repeated],
            )
        )
    elif denied:
        out.append(
            Finding(
                "actions_blocked",
                "info",
                "policy",
                f"{_plural(denied, 'action')} blocked by policy",
                "Policies are enforcing as configured.",
                "/security?decision=DENY",
                "See denials",
                denied,
            )
        )

    allowed_actions = {
        p["action"] for p in f.policies if p.get("enabled") and p.get("effect") == "allow"
    }
    dead = [
        x["tool_key"]
        for x in f.tools
        if x.get("protected") and (x.get("action") or x["tool_key"]) not in allowed_actions
    ]
    if dead:
        out.append(
            Finding(
                "protected_no_allow",
                "warning",
                "policy",
                f"{_plural(len(dead), 'protected tool')} can never run",
                "These tools are protected but no allow rule exists, so every call is denied.",
                "/policies",
                "Add allow rules",
                len(dead),
                dead,
            )
        )

    risky = [
        x["tool_key"]
        for x in f.tools
        if not _is_protected(x, f) and RISKY_TOOL.search(x["tool_key"])
    ]
    if risky:
        out.append(
            Finding(
                "risky_unprotected",
                "warning",
                "policy",
                f"{_plural(len(risky), 'high-risk tool')} not protected",
                "Names suggest money movement, deletion or outbound actions, but any agent can call them.",
                "/policies#tools",
                "Protect tools",
                len(risky),
                risky,
            )
        )
    check("risky_tools_protected", "High-risk tools are protected", not risky)

    if f.agents and not f.policies:
        out.append(
            Finding(
                "no_policies",
                "warning",
                "policy",
                "Nothing is enforced yet",
                f"{_plural(len(f.agents), 'agent')} reporting, but there are no policy rules.",
                "/policies",
                "Create first rule",
                0,
            )
        )

    observe = [
        e
        for e in f.environments
        if e.get("enforcement_mode") == "observe"
        and (f.environment_id is None or e["id"] == f.environment_id)
    ]
    if observe:
        out.append(
            Finding(
                "observe_mode",
                "info",
                "policy",
                f"{', '.join(e['name'] for e in observe)} in observe mode",
                "Denials are recorded but nothing is blocked.",
                "/policies",
                "Change mode",
                items=[e["name"] for e in observe],
            )
        )

    blocked = [a["display_name"] for a in f.agents if a.get("status") == "blocked"]
    if blocked:
        out.append(
            Finding(
                "blocked_agents",
                "info",
                "security",
                f"{_plural(len(blocked), 'agent')} blocked by an admin",
                "All protected actions from these agents are denied.",
                "/agents",
                "View agents",
                len(blocked),
                blocked,
            )
        )

    # --- keys ------------------------------------------------------------------
    soon = f.now + timedelta(days=14)
    expiring = [
        k["name"]
        for k in f.keys
        if k["status"] == "active" and k.get("expires_at") and k["expires_at"] <= soon
    ]
    if expiring:
        out.append(
            Finding(
                "keys_expiring",
                "warning",
                "security",
                f"{_plural(len(expiring), 'SDK key')} expire within 14 days",
                "Agents using them will stop reporting and protected tools will be denied.",
                "/settings#keys",
                "Rotate keys",
                len(expiring),
                expiring,
            )
        )
    stale = [
        k["name"]
        for k in f.keys
        if k["status"] == "active"
        and not k.get("last_used_at")
        and k.get("created_at")
        and f.now - k["created_at"] > timedelta(days=7)
    ]
    if stale:
        out.append(
            Finding(
                "unused_keys",
                "info",
                "security",
                f"{_plural(len(stale), 'active key')} never used",
                "Revoke keys you don't need to reduce exposure.",
                "/settings#keys",
                "Review keys",
                len(stale),
                stale,
            )
        )

    if int(t.get("model_calls") or 0) and not t.get("token_usage_available", True):
        out.append(
            Finding(
                "no_token_usage",
                "info",
                "data",
                "Model token usage not reported",
                "Your model provider didn't return usage, so token and cost metrics are empty.",
                "/overview",
                "Learn more",
            )
        )

    out.sort(key=lambda x: (SEVERITY_ORDER[x.severity], -(x.count or 0)))
    counts = {s: sum(1 for x in out if x.severity == s) for s in SEVERITY_ORDER}
    status = "critical" if counts["critical"] else "warning" if counts["warning"] else "healthy"
    headline = {
        "critical": f"{_plural(counts['critical'], 'issue')} {'needs' if counts['critical'] == 1 else 'need'} fixing",
        "warning": f"{_plural(counts['warning'], 'item')} {'needs' if counts['warning'] == 1 else 'need'} attention",
        "healthy": "All systems healthy",
    }[status]
    return {
        "status": status,
        "headline": headline,
        "counts": counts,
        "findings": [x.dump() for x in out],
        "checks": checks,
        "generated_at": f.now.astimezone(UTC).isoformat().replace("+00:00", "Z"),
    }


def row_health(row: dict[str, Any], *, calls_key: str) -> dict[str, str]:
    """Health label for one agent/tool analytics row: status + short human reason."""
    calls = int(row.get(calls_key) or 0)
    errors, denials, would = (int(row.get(k) or 0) for k in ("errors", "denials", "would_denials"))
    if row.get("status") == "blocked":
        return {"status": "warning", "reason": "Blocked by admin"}
    if calls and errors / calls >= 0.10:
        return {"status": "critical", "reason": f"{errors} errors in {calls} calls"}
    if errors:
        return {"status": "warning", "reason": _plural(errors, "error")}
    if would:
        return {"status": "warning", "reason": f"{would} would be denied"}
    if denials:
        return {"status": "warning", "reason": f"{_plural(denials, 'denial')}"}
    return {"status": "healthy", "reason": "No issues"}
