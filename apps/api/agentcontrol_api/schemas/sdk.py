from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Label = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.\-:/ ]+$")]
Path = Annotated[str, StringConstraints(min_length=1, max_length=512, pattern=r"^[A-Za-z0-9_.\-:/ ]+$")]


class DiscoveredAgent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    path: Path
    name: Label
    parent_path: Path | None = None
    agent_type: Annotated[str, StringConstraints(max_length=64)] | None = None
    model: Label | None = None
    tools: list[Label] = Field(default_factory=list, max_length=200)


class DiscoveredTool(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Label
    kind: Annotated[str, StringConstraints(max_length=32)] | None = None


class DiscoverySync(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source_name: Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-:/ ]+$")] = "default"
    framework_name: Annotated[str, StringConstraints(max_length=40)] | None = None
    framework_version: Annotated[str, StringConstraints(max_length=40)] | None = None
    sdk_version: Annotated[str, StringConstraints(max_length=40)] | None = None
    agents: list[DiscoveredAgent] = Field(default_factory=list, max_length=500)
    tools: list[DiscoveredTool] = Field(default_factory=list, max_length=1000)


class EvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    source_name: Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-:/ ]+$")] = "default"
    agent_path: Path
    tool_name: Label
    action: Label
    resource: Annotated[str, StringConstraints(max_length=256)] | None = None
    trace_id: Annotated[str, StringConstraints(max_length=64)] | None = None
    mode: Literal["enforce", "observe"] | None = None  # client-side override, recorded only


class EvaluateResponse(BaseModel):
    decision_id: str
    decision: Literal["ALLOW", "DENY"]
    reason_code: str
    reason: str
    policy_id: str | None
    policy_version: int
    mode: Literal["enforce", "observe"]
    expires_at: str
