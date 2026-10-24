from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog, SecurityEvent


def audit(session: AsyncSession, *, organization_id: uuid.UUID, actor_user_id: uuid.UUID | None, action: str,
          target_type: str, target_id: Any = None, project_id: uuid.UUID | None = None,
          details: dict[str, Any] | None = None) -> None:
    session.add(AuditLog(organization_id=organization_id, project_id=project_id, actor_user_id=actor_user_id,
                         action=action, target_type=target_type,
                         target_id=str(target_id) if target_id is not None else None, details=details or {}))


def security_event(session: AsyncSession, *, kind: str, organization_id: uuid.UUID | None = None,
                   project_id: uuid.UUID | None = None, key_prefix: str | None = None,
                   details: dict[str, Any] | None = None) -> None:
    session.add(SecurityEvent(kind=kind, organization_id=organization_id, project_id=project_id,
                              key_prefix=key_prefix, details=details or {}))
