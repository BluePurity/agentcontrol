from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SdkPrincipal:
    """Identity resolved from an SDK project key. Tenant ids come only from here."""

    key_id: uuid.UUID
    key_prefix: str
    organization_id: uuid.UUID
    project_id: uuid.UUID
    environment_id: uuid.UUID
    environment_name: str
    scopes: frozenset[str]
    status: str
    expires_at: datetime | None


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    email: str


@dataclass(frozen=True)
class ProjectContext:
    user: CurrentUser
    organization_id: uuid.UUID
    project_id: uuid.UUID
    role: str

    @property
    def can_edit(self) -> bool:
        return self.role in ("owner", "admin")
