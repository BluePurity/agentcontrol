"""SDK project keys: ``ac_<prefix>_<secret>``.

Only ``key_prefix`` (lookup) and ``HMAC-SHA256(pepper, secret)`` are stored. Secrets
carry 256 bits of entropy, so a keyed fast hash is appropriate (no password KDF).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass

KEY_RE = re.compile(r"^ac_([A-Za-z0-9]{12})_([A-Za-z0-9_\-]{43})$")

SCOPE_INGEST = "ingest"
SCOPE_POLICY = "policy:evaluate"
ALL_SDK_SCOPES = (SCOPE_INGEST, SCOPE_POLICY)


@dataclass(frozen=True)
class GeneratedKey:
    plaintext: str
    prefix: str
    hash: str


def hash_secret(secret: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), secret.encode(), hashlib.sha256).hexdigest()


def generate_key(pepper: str) -> GeneratedKey:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    prefix = "".join(secrets.choice(alphabet) for _ in range(12))
    secret = secrets.token_urlsafe(32)  # 43 chars
    return GeneratedKey(plaintext=f"ac_{prefix}_{secret}", prefix=prefix, hash=hash_secret(secret, pepper))


def parse_key(raw: str) -> tuple[str, str] | None:
    m = KEY_RE.match(raw.strip())
    return (m.group(1), m.group(2)) if m else None


def verify_secret(secret: str, stored_hash: str, pepper: str) -> bool:
    return hmac.compare_digest(hash_secret(secret, pepper), stored_hash)
