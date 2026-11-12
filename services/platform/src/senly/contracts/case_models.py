from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class ResultRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Authority(Enum):
    SOURCE_SYSTEM = "SOURCE_SYSTEM"
    PLATFORM_CASE = "PLATFORM_CASE"


class Authority1(Enum):
    SOURCE_SYSTEM = "SOURCE_SYSTEM"
    PLATFORM_CASE = "PLATFORM_CASE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class BusinessState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authority: Authority1
    object_id: str | None
    state: str | None
    version: str | None
    evidence_refs: list[str]
    not_applicable_reason: str | None


class SourceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class AcceptResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_refs: list[ResultRef]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class ReturnResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_refs: list[ResultRef]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class CompleteResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_refs: Annotated[list[ResultRef], Field(min_length=1)]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class CaseView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    case_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    case_type: Annotated[str, Field(max_length=64, min_length=1)]
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    status: Annotated[str, Field(max_length=32, min_length=1)]
    priority: Annotated[str, Field(max_length=32, min_length=1)]
    deadline_at: AwareDatetime
    authority: Authority
    source_system_id: UUID | None
    external_case_id: Annotated[str | None, Field(max_length=256, min_length=1)]
    business_state: BusinessState
    completion_rule_id: UUID
    source_refs: list[ResultRef]
    run_ids: list[UUID]


class WorkItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    work_item_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    case_id: UUID
    owner_id: UUID
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    status: Annotated[str, Field(max_length=32, min_length=1)]
    required: bool
    result_ref: Annotated[str | None, Field(min_length=1)]
    deadline_at: AwareDatetime


class HandoffView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    handoff_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    case_id: UUID
    sender_id: UUID
    receiver_id: UUID
    receiver_role: Annotated[str, Field(max_length=128, min_length=1)]
    scope_ref: UUID
    deadline_at: AwareDatetime
    status: Annotated[str, Field(max_length=32, min_length=1)]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    result_refs: list[ResultRef]
    received_at: AwareDatetime | None
    decision_ref: UUID | None


class CaseCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_type: Annotated[str, Field(max_length=64, min_length=1)]
    title: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    priority: Annotated[str | None, Field(max_length=32, min_length=1)] = None
    deadline_at: AwareDatetime | None = None
    completion_rule_id: UUID
    source_refs: Annotated[list[SourceRef], Field(min_length=1)]
    receiver_role: Annotated[str, Field(min_length=1)]
    source_case_ref: Annotated[str | None, Field(min_length=1)] = None


class WorkItemCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID
    owner_id: UUID
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    required: bool
    deadline_at: AwareDatetime


class HandoffCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID
    receiver_id: UUID
    receiver_role: Annotated[str, Field(max_length=128, min_length=1)]
    scope_ref: UUID
    deadline_at: AwareDatetime
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    result_refs: Annotated[list[ResultRef], Field(min_length=1)]


class AssignResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receiver_id: UUID
    receiver_role: Annotated[str, Field(max_length=128, min_length=1)]
    deadline_at: AwareDatetime
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class ReopenResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_event_id: UUID
    result_refs: list[ResultRef]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class CasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CaseView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class WorkItemPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[WorkItemView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class HandoffPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[HandoffView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
