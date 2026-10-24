"""Control-plane (Cloud SQL PostgreSQL) models.

Every tenant-owned row carries ``organization_id``. Child tables reference their
project through a composite FK ``(project_id, organization_id)`` so a row can never
point at a project in a different organization, even through an application bug.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _ts(nullable: bool = False) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=nullable, default=None if nullable else utcnow,
                         server_default=None if nullable else func.now())


ROLES = ("owner", "admin", "viewer")


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    external_subject: Mapped[str | None] = mapped_column(String(256), unique=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _ts()
    last_login_at: Mapped[datetime | None] = _ts(nullable=True)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _ts()


class Membership(Base):
    __tablename__ = "memberships"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (CheckConstraint("role in ('owner','admin','viewer')", name="ck_membership_role"),)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    policy_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    protected_tool_patterns: Mapped[list[str]] = mapped_column(ARRAY(String(128)), default=list, server_default="{}")
    allow_content_capture: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_project_org_name"),
        UniqueConstraint("id", "organization_id", name="uq_project_id_org"),
    )


def _project_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE"
    )


class Environment(Base):
    __tablename__ = "environments"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column()
    name: Mapped[str] = mapped_column(String(40))
    enforcement_mode: Mapped[str] = mapped_column(String(16), default="enforce", server_default="enforce")
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (
        _project_fk(),
        UniqueConstraint("project_id", "name", name="uq_env_project_name"),
        UniqueConstraint("id", "project_id", name="uq_env_id_project"),
        CheckConstraint("enforcement_mode in ('enforce','observe')", name="ck_env_mode"),
    )


class SdkCredential(Base):
    __tablename__ = "sdk_credentials"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    environment_id: Mapped[uuid.UUID] = mapped_column()
    name: Mapped[str] = mapped_column(String(120))
    key_prefix: Mapped[str] = mapped_column(String(32), unique=True)
    key_hash: Mapped[str] = mapped_column(String(128))
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime | None] = _ts(nullable=True)
    revoked_at: Mapped[datetime | None] = _ts(nullable=True)
    last_used_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        _project_fk(),
        ForeignKeyConstraint(["environment_id", "project_id"], ["environments.id", "environments.project_id"],
                             ondelete="CASCADE"),
        CheckConstraint("status in ('active','revoked')", name="ck_key_status"),
    )


class Installation(Base):
    __tablename__ = "installations"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column()
    environment_id: Mapped[uuid.UUID] = mapped_column()
    source_name: Mapped[str] = mapped_column(String(64))
    framework_name: Mapped[str | None] = mapped_column(String(40))
    framework_version: Mapped[str | None] = mapped_column(String(40))
    sdk_version: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        _project_fk(),
        ForeignKeyConstraint(["environment_id", "project_id"], ["environments.id", "environments.project_id"],
                             ondelete="CASCADE"),
        UniqueConstraint("environment_id", "source_name", name="uq_installation_env_source"),
    )


class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column()
    environment_id: Mapped[uuid.UUID] = mapped_column()
    installation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("installations.id", ondelete="CASCADE"))
    agent_uid: Mapped[str] = mapped_column(String(64))
    agent_path: Mapped[str] = mapped_column(String(512))
    display_name: Mapped[str] = mapped_column(String(128))
    framework: Mapped[str | None] = mapped_column(String(40))
    agent_type: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="observed", server_default="observed")
    first_seen_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    __table_args__ = (
        _project_fk(),
        ForeignKeyConstraint(["environment_id", "project_id"], ["environments.id", "environments.project_id"],
                             ondelete="CASCADE"),
        UniqueConstraint("project_id", "agent_uid", name="uq_agent_project_uid"),
        CheckConstraint("status in ('observed','blocked')", name="ck_agent_status"),
        Index("ix_agents_project_env", "project_id", "environment_id"),
    )


class AgentRelationship(Base):
    __tablename__ = "agent_relationships"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    parent_agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    child_agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    relation_type: Mapped[str] = mapped_column(String(32))  # configured_sub_agent | runtime_handoff
    evidence_source: Mapped[str] = mapped_column(String(32))  # static_discovery | runtime_event
    first_seen_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("parent_agent_id", "child_agent_id", "relation_type", name="uq_rel"),)


class Tool(Base):
    __tablename__ = "tools"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column()
    tool_key: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str | None] = mapped_column(String(32))
    protected: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    action: Mapped[str | None] = mapped_column(String(128))
    resource_arg: Mapped[str | None] = mapped_column(String(64))
    discovered_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    __table_args__ = (_project_fk(), UniqueConstraint("project_id", "tool_key", name="uq_tool_project_key"))


class AgentTool(Base):
    __tablename__ = "agent_tools"
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True)
    tool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tools.id", ondelete="CASCADE"), primary_key=True)
    discovered_at: Mapped[datetime] = _ts()


class Policy(Base):
    __tablename__ = "policies"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("environments.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    tool_key: Mapped[str | None] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(128))
    resource_pattern: Mapped[str | None] = mapped_column(String(256))
    effect: Mapped[str] = mapped_column(String(8))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    priority: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    description: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()
    __table_args__ = (_project_fk(), CheckConstraint("effect in ('allow','deny')", name="ck_policy_effect"))


class PolicyRevision(Base):
    __tablename__ = "policy_revisions"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(index=True)  # no FK: survives policy deletion
    version: Mapped[int] = mapped_column(Integer)
    project_policy_version: Mapped[int] = mapped_column(Integer)
    change_type: Mapped[str] = mapped_column(String(16))  # create | update | delete
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()


class PolicyDecision(Base):
    __tablename__ = "policy_decisions"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column()
    project_id: Mapped[uuid.UUID] = mapped_column()
    environment_id: Mapped[uuid.UUID] = mapped_column()
    request_id: Mapped[str] = mapped_column(String(128))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    agent_uid: Mapped[str] = mapped_column(String(64))
    agent_path: Mapped[str] = mapped_column(String(512))
    tool_key: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(128))
    resource_key_hash: Mapped[str | None] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(8))
    reason_code: Mapped[str] = mapped_column(String(48))
    policy_id: Mapped[uuid.UUID | None] = mapped_column()
    policy_version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(16))
    trace_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (_project_fk(), Index("ix_decisions_project_created", "project_id", "created_at"))


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (Index("ix_audit_org_created", "organization_id", "created_at"),)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(48))  # revoked_key_used | invalid_key | expired_key | scope_denied | unknown_agent
    key_prefix: Mapped[str | None] = mapped_column(String(32))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (Index("ix_secevents_project_created", "project_id", "created_at"),)


class AnalyticsEvent(Base):
    """Local-mode analytics sink mirroring BigQuery ``agent_events_v1``.

    Unused when ANALYTICS_BACKEND=bigquery. Intentionally *not* unique on event_id:
    it reproduces BigQuery's at-least-once semantics so dedup logic is tested locally.
    """

    __tablename__ = "analytics_events"
    row_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[int] = mapped_column(Integer)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    organization_id: Mapped[str] = mapped_column(String(64))
    project_id: Mapped[str] = mapped_column(String(64))
    environment_id: Mapped[str | None] = mapped_column(String(64))
    installation_id: Mapped[str | None] = mapped_column(String(64))
    source_type: Mapped[str] = mapped_column(String(32))
    framework_name: Mapped[str | None] = mapped_column(String(40))
    framework_version: Mapped[str | None] = mapped_column(String(40))
    sdk_version: Mapped[str | None] = mapped_column(String(40))
    agent_uid: Mapped[str | None] = mapped_column(String(64))
    parent_agent_uid: Mapped[str | None] = mapped_column(String(64))
    root_run_id: Mapped[str | None] = mapped_column(String(128))
    session_id_hash: Mapped[str | None] = mapped_column(String(64))
    trace_id: Mapped[str | None] = mapped_column(String(64))
    span_id: Mapped[str | None] = mapped_column(String(64))
    parent_span_id: Mapped[str | None] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(32))
    tool_name: Mapped[str | None] = mapped_column(String(128))
    action: Mapped[str | None] = mapped_column(String(128))
    decision: Mapped[str | None] = mapped_column(String(16))
    reason_code: Mapped[str | None] = mapped_column(String(48))
    status: Mapped[str | None] = mapped_column(String(32))
    model_name: Mapped[str | None] = mapped_column(String(128))
    duration_ms: Mapped[float | None] = mapped_column(Float)
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 9))
    error_type: Mapped[str | None] = mapped_column(String(128))
    attributes_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    __table_args__ = (
        Index("ix_ae_tenant_time", "organization_id", "project_id", "event_timestamp"),
        Index("ix_ae_trace", "project_id", "trace_id"),
        Index("ix_ae_event_id", "project_id", "event_id"),
    )


ANALYTICS_COLUMNS: tuple[str, ...] = tuple(
    c.name for c in AnalyticsEvent.__table__.columns if c.name != "row_id"
)

__all__ = [
    "ANALYTICS_COLUMNS", "ROLES", "Agent", "AgentRelationship", "AgentTool", "AnalyticsEvent", "AuditLog",
    "Environment", "Installation", "Membership", "Organization", "Policy", "PolicyDecision", "PolicyRevision",
    "Project", "SdkCredential", "SecurityEvent", "Text", "Tool", "User",
]
