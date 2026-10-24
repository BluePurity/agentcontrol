"""Sanitisation helpers. The SDK sends metadata only; anything user-derived passes here."""

from __future__ import annotations

import hashlib
import re
from typing import Any

_SECRET_PATTERNS = [
    re.compile(r"(?i)bearer\s+[a-z0-9._\-]+"),
    re.compile(r"\bac_[A-Za-z0-9]{8,}_[A-Za-z0-9_\-]{16,}\b"),  # AgentControl keys
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"),  # JWT
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),  # card-like numbers
    re.compile(r"(?i)(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*\S+"),
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),  # e-mail
]
_LABEL_RE = re.compile(r"[^A-Za-z0-9_.\-:/ ]")


def redact_text(value: str, max_len: int = 512) -> str:
    # Bound the input first: regex cost must not scale with attacker-sized strings
    # (several patterns are O(n^2) on long runs without a match).
    out = value[: max_len * 2 + 64]
    for pat in _SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    if len(out) > max_len:
        out = out[: max_len - 1] + "…"
    return out


def sanitize_label(value: Any, max_len: int = 128) -> str:
    """Names/identifiers (agent names, tool names): strip odd chars, cap length."""
    text = _LABEL_RE.sub("_", str(value)).strip()
    return text[:max_len] or "_"


def hash_id(value: Any, salt: str = "") -> str:
    """One-way hash for high-cardinality / sensitive identifiers (sessions, resources)."""
    return hashlib.sha256(f"{salt}:{value}".encode()).hexdigest()[:32]
