from enum import Enum, StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


# 依据共享Schema生成预览，完整条件约束由SchemaRegistry在DTO转换前检查。
class RunState(Enum):
    Created = "Created"
    Running = "Running"
    WaitingHuman = "WaitingHuman"
    WaitingDevice = "WaitingDevice"
    Unknown = "Unknown"
    Succeeded = "Succeeded"
    Failed = "Failed"
    Rejected = "Rejected"
    Expired = "Expired"
    Cancelled = "Cancelled"


class Locator1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["text"]
    text_start: Annotated[int, Field(ge=0)]
    text_end: Annotated[int, Field(ge=1)]


class BboxItem(RootModel[float]):
    root: Annotated[float, Field(ge=0.0, le=1.0)]


class Locator2(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pdf"]
    page: Annotated[int, Field(ge=1)]
    bbox: Annotated[list[BboxItem], Field(max_length=4, min_length=4)]


class ContextReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    reference_id: UUID
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    chunk_id: UUID
    source_ref: Annotated[str, Field(min_length=1)]
    section_path: list[str]
    locator: Locator1 | Locator2
    content_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    acl_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    excerpt: Annotated[str, Field(min_length=1)]
    retrieved_at: AwareDatetime
    score: float | None


class RunInput1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=32000, min_length=1, pattern="\\S")]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, Any], Field(max_length=100)]
    source_event_id: UUID | None = None


class RunInput2(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100, min_length=1)]
    variables: Annotated[dict[str, Any], Field(max_length=100)]
    source_event_id: UUID | None = None


class RunInput3(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, Any], Field(max_length=100, min_length=1)]
    source_event_id: UUID | None = None


class RunInput4(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, Any], Field(max_length=100)]
    source_event_id: UUID


class CreateRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    manifest_id: UUID
    session_id: UUID | None = None
    parent_run_id: UUID | None = None
    resumed_from_run_id: UUID | None = None
    input: RunInput1 | RunInput2 | RunInput3 | RunInput4
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    deadline_at: AwareDatetime
    context_grant_id: UUID | None = None


class Authority(Enum):
    SOURCE_SYSTEM = "SOURCE_SYSTEM"
    PLATFORM_CASE = "PLATFORM_CASE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class BusinessState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authority: Authority
    object_id: str | None
    state: str | None
    version: str | None
    evidence_refs: list[str]
    not_applicable_reason: str | None


class MeteringState(Enum):
    NotApplicable = "NotApplicable"
    Pending = "Pending"
    Unknown = "Unknown"
    Reconciled = "Reconciled"


class AuditState(Enum):
    Pending = "Pending"
    Complete = "Complete"
    Gap = "Gap"


class RunView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    environment_id: UUID
    organization_id: UUID
    initiator_id: UUID
    manifest_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    resumed_from_run_id: UUID | None = None
    execution_state: RunState
    business_state: BusinessState
    metering_state: MeteringState
    audit_state: AuditState
    snapshot_sequence: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    cursor: Annotated[str, Field(min_length=1)]
    created_at: AwareDatetime
    deadline_at: AwareDatetime


class ContinueRunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class OriginalWriteStatus(StrEnum):
    Unknown = "Unknown"
    Succeeded = "Succeeded"
    NotExecuted = "NotExecuted"


class OriginalWriteView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    run_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    run_state: RunState
    business_state: str | None
    metering_state: MeteringState
    audit_state: AuditState
    wait_id: UUID
    object_id: UUID
    object_version: Annotated[str, Field(min_length=1)]
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    source_ref: Annotated[str, Field(min_length=1)]
    status: OriginalWriteStatus
    resolution_ref: Annotated[str | None, Field(min_length=1)]
    result_ref: UUID | None
    safe_retry_approval_ref: UUID | None
    reason: Annotated[str | None, Field(max_length=2000, min_length=1)]
    late: bool


class ResourceType(Enum):
    step = "step"
    message = "message"
    reference = "reference"
    action = "action"
    usage = "usage"
    audit = "audit"


class ResourcePointer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: UUID
    resource_type: ResourceType
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result_ref: Annotated[str, Field(min_length=1)]


class RunSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: RunView
    resources: list[ResourcePointer]


class PersonalTaskResourceLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result_ref: Annotated[str, Field(min_length=1)]


class ExecutionLocation(Enum):
    CLOUD = "CLOUD"
    DEVICE = "DEVICE"


class PersonalTaskStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: UUID
    run_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    execution_location: ExecutionLocation
    device_session_id: UUID | None
    result_ref: Annotated[str, Field(min_length=1)]


class MessageContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    message_id: UUID
    message_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    text: str
    next_part_index: Annotated[int, Field(ge=0)]


class Status(Enum):
    Streaming = "Streaming"
    Completed = "Completed"
    Interrupted = "Interrupted"


class MessageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    message_id: UUID
    status: Status
    content_ref: Annotated[str, Field(min_length=1)]
    reference_ids: list[UUID]
    verified: bool
    summary: str | None
    next_part_index: Annotated[int, Field(ge=0)]


class EventData1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["delta"]
    message_id: UUID
    part_index: Annotated[int, Field(ge=0)]
    delta: str


class EventData2(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["snapshot"]
    run: RunView


class EventData3(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["resource_changed"]
    object_id: UUID
    resource_type: ResourceType
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result_ref: Annotated[str, Field(min_length=1)]


class EventType(Enum):
    run_snapshot = "run.snapshot"
    run_state_changed = "run.state_changed"
    step_started = "step.started"
    step_waiting = "step.waiting"
    step_updated = "step.updated"
    message_delta = "message.delta"
    message_updated = "message.updated"
    message_completed = "message.completed"
    reference_available = "reference.available"
    action_updated = "action.updated"
    usage_updated = "usage.updated"
    audit_updated = "audit.updated"
    run_finished = "run.finished"


class StreamEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    event_id: UUID
    event_type: EventType
    run_id: UUID
    environment_id: UUID
    organization_id: UUID
    sequence: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    cursor: Annotated[str, Field(min_length=1)]
    aggregate_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    occurred_at: AwareDatetime
    data: EventData1 | EventData2 | EventData3


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class PersonalTaskCost(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    actual_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    metering_state: MeteringState
    call_set_snapshot_ref: Annotated[str, Field(min_length=1)]
    includes_child_runs: Literal[True]


class PersonalTaskView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: RunView
    parent_run_id: UUID | None
    parent_step_id: UUID | None
    child_run_ids: list[UUID]
    schedule_id: UUID | None
    schedule_occurrence_id: UUID | None
    steps: list[PersonalTaskStep]
    cases: list[PersonalTaskResourceLink]
    artifacts: list[PersonalTaskResourceLink]
    actual_costs: list[PersonalTaskCost]
    as_of: AwareDatetime


class PersonalTaskPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[PersonalTaskView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
