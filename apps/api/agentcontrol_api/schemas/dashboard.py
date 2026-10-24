from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from ..services.policy_engine import validate_pattern

Name = Annotated[str, StringConstraints(min_length=1, max_length=120, strip_whitespace=True)]
EnvName = Annotated[str, StringConstraints(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9_\-]*$")]
ActionName = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.\-:/]+$")]
ToolPattern = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.\-:/*?]+$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DevLogin(Strict):
    email: EmailStr


class OrgCreate(Strict):
    name: Name


class MemberAdd(Strict):
    email: EmailStr
    role: Literal["owner", "admin", "viewer"] = "viewer"


class MemberUpdate(Strict):
    role: Literal["owner", "admin", "viewer"]


class ProjectCreate(Strict):
    name: Name
    environments: list[EnvName] = Field(default_factory=lambda: ["dev"], min_length=1, max_length=10)


class ProjectPatch(Strict):
    name: Name | None = None
    protected_tool_patterns: list[ToolPattern] | None = Field(default=None, max_length=50)
    allow_content_capture: bool | None = None


class EnvironmentCreate(Strict):
    name: EnvName
    enforcement_mode: Literal["enforce", "observe"] = "enforce"


class EnvironmentPatch(Strict):
    enforcement_mode: Literal["enforce", "observe"]


class KeyCreate(Strict):
    name: Name = "sdk key"
    environment_id: uuid.UUID
    scopes: list[Literal["ingest", "policy:evaluate"]] = Field(
        default_factory=lambda: ["ingest", "policy:evaluate"], min_length=1)
    expires_in_days: Annotated[int, Field(ge=1, le=730)] | None = None


class AgentPatch(Strict):
    status: Literal["observed", "blocked"]


class ToolPatch(Strict):
    protected: bool | None = None
    action: ActionName | None = None
    resource_arg: Annotated[str, StringConstraints(max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")] | None = None
    clear_resource_arg: bool = False


class PolicyBase(Strict):
    environment_id: uuid.UUID | None = None
    agent_id: uuid.UUID | None = None
    tool_key: ActionName | None = None
    action: ActionName
    resource_pattern: str | None = None
    effect: Literal["allow", "deny"]
    enabled: bool = True
    priority: Annotated[int, Field(ge=0, le=10_000)] = 100
    description: Annotated[str, StringConstraints(max_length=500)] | None = None

    @field_validator("resource_pattern")
    @classmethod
    def _pattern(cls, v: str | None) -> str | None:
        return validate_pattern(v) if v is not None else None


class PolicyCreate(PolicyBase):
    pass


class PolicyPatch(Strict):
    environment_id: uuid.UUID | None = None
    agent_id: uuid.UUID | None = None
    tool_key: ActionName | None = None
    action: ActionName | None = None
    resource_pattern: str | None = None
    effect: Literal["allow", "deny"] | None = None
    enabled: bool | None = None
    priority: Annotated[int, Field(ge=0, le=10_000)] | None = None
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    expected_version: int | None = None  # optimistic concurrency

    @field_validator("resource_pattern")
    @classmethod
    def _pattern(cls, v: str | None) -> str | None:
        return validate_pattern(v) if v is not None else None
