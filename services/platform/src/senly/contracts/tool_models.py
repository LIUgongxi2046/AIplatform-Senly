from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class TimeRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_at: AwareDatetime
    end_at: AwareDatetime
    timezone: Annotated[str, Field(min_length=1)]


class QuestionType(Enum):
    NEED_INFO = "NEED_INFO"
    CLARIFICATION = "CLARIFICATION"
    CONFIRM_ACTION = "CONFIRM_ACTION"


class SourceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Status(Enum):
    Accepted = "Accepted"
    Succeeded = "Succeeded"
    Failed = "Failed"
    Rejected = "Rejected"
    Unknown = "Unknown"


class ToolResultEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_ref: Annotated[str, Field(min_length=1)]
    schema_version: Literal["1.0.0"]
    evidence_refs: list[EvidenceRef]
    status: Status


class Locator(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["text"]
    text_start: Annotated[int, Field(ge=0)]
    text_end: Annotated[int, Field(ge=1)]


class BboxItem(RootModel[float]):
    root: Annotated[float, Field(ge=0.0, le=1.0)]


class Locator1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pdf"]
    page: Annotated[int, Field(ge=1)]
    bbox: Annotated[list[BboxItem], Field(max_length=4, min_length=4)]


class Coverage(Enum):
    Complete = "Complete"
    Partial = "Partial"
    Insufficient = "Insufficient"


class State(Enum):
    Known = "Known"
    Unknown = "Unknown"


class MetricValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: UUID
    value: Annotated[str | None, Field(pattern="^-?(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    state: State


type UnitsAdditionalProperty = Annotated[str | None, Field(min_length=1)]


class MetricQueryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: list[MetricValue]
    units: dict[str, UnitsAdditionalProperty]
    watermark: AwareDatetime | None
    source_refs: list[SourceRef]


class Status1(Enum):
    Prepared = "Prepared"
    Dispatching = "Dispatching"
    Accepted = "Accepted"
    Verified = "Verified"
    Rejected = "Rejected"
    Unknown = "Unknown"
    NotExecuted = "NotExecuted"


class ReceiptRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Decision(Enum):
    Allow = "Allow"
    Ask = "Ask"
    Deny = "Deny"


class Status2(Enum):
    Pending = "Pending"
    Delivered = "Delivered"
    Received = "Received"
    Rejected = "Rejected"
    Failed = "Failed"


class RetrieveKnowledgeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, Field(max_length=32000, min_length=1, pattern="\\S")]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    profile_id: UUID


class ReadReferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference_id: UUID


class QueryMetricInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition_version: UUID
    object_ids: Annotated[list[UUID], Field(max_length=100, min_length=1)]
    time_range: TimeRange


class QueryBusinessObjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: UUID
    query_version: UUID


class PrepareActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition_version: UUID
    object_id: UUID
    parameters: dict[str, Any]
    source_version: Annotated[str, Field(min_length=1)]
    approval_ref: UUID | None = None


class ExecuteActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: UUID
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class QueryActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: UUID


class AskUserQuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_type: QuestionType
    prompt_text: Annotated[str, Field(max_length=2000, min_length=1)]
    object_ref: UUID
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    expires_at: AwareDatetime


class CreateCaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_type: Annotated[str, Field(max_length=64, min_length=1)]
    source_refs: Annotated[list[SourceRef], Field(min_length=1)]
    receiver_role: Annotated[str, Field(min_length=1)]
    completion_rule_id: UUID


class DeliverArtifactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    receiver_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class RequestDesktopActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: UUID
    device_session_id: UUID
    grant_ref: UUID


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    reference_id: UUID
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    chunk_id: UUID
    source_ref: Annotated[str, Field(min_length=1)]
    section_path: list[str]
    locator: Locator | Locator1
    content_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    acl_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    excerpt: Annotated[str, Field(min_length=1)]
    retrieved_at: AwareDatetime
    score: float | None


class RetrievalResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    references: list[Reference]
    coverage: Coverage


class BusinessObjectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: UUID
    source_version: Annotated[str, Field(min_length=1)]
    source_ref: Annotated[str, Field(min_length=1)]
    source_schema_ref: Annotated[str, Field(min_length=1)]
    content_ref: Annotated[str, Field(min_length=1)]


class ActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: Status1
    source_state: Annotated[str | None, Field(min_length=1)]
    source_version: Annotated[str | None, Field(min_length=1)]
    receipt_refs: list[ReceiptRef]
    reconciliation_job_id: UUID | None


class PrepareActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: UUID
    decision: Decision
    wait_id: UUID | None


class AskUserQuestionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wait_id: UUID


class CreateCaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: UUID


class DeliverArtifactResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delivery_id: UUID
    status: Status2


class RequestDesktopActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: UUID
