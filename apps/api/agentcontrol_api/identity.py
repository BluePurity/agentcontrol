"""Deterministic identifiers derived server-side from trusted credential context.

``agent_uid`` = H(project | environment | installation | qualified agent path).
The SDK only supplies the *path* (an untrusted hint); tenant scoping comes from the
key, so one project can never claim another project's agent identity. These are
platform-registered identities, **not** cryptographically verifiable agent
principals (see docs/auth-and-tenancy.md; VAID/SPIFFE is a future IdentityProvider).
"""

from __future__ import annotations

import hashlib
import uuid

_NS = uuid.UUID("6f1c7a2e-4d0b-4c8e-9a51-3b2f0d7e9c11")


def installation_id(environment_id: uuid.UUID | str, source_name: str) -> uuid.UUID:
    return uuid.uuid5(_NS, f"installation:{environment_id}:{source_name}")


def agent_uid(project_id: uuid.UUID | str, environment_id: uuid.UUID | str,
              installation: uuid.UUID | str, agent_path: str) -> str:
    digest = hashlib.sha256(f"{project_id}|{environment_id}|{installation}|{agent_path}".encode()).hexdigest()
    return f"ag_{digest[:24]}"
