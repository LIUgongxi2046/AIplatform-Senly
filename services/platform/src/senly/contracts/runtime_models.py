from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class SchemaVersionBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_id: AnyUrl
    schema_version: Annotated[str, Field(pattern="^[0-9]+\\.[0-9]+\\.[0-9]+$")]


class Kind(Enum):
    HUMAN = "HUMAN"
    DEVICE = "DEVICE"
    EXTERNAL_RESULT = "EXTERNAL_RESULT"
    UNKNOWN_WRITE = "UNKNOWN_WRITE"


class Status(Enum):
    Pending = "Pending"
    Resolved = "Resolved"
    Rejected = "Rejected"
    Expired = "Expired"
    Cancelled = "Cancelled"


class QuestionType(Enum):
    NEED_INFO = "NEED_INFO"
    CLARIFICATION = "CLARIFICATION"
    CONFIRM_ACTION = "CONFIRM_ACTION"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Status1(Enum):
    Ready = "Ready"
    Running = "Running"
    Waiting = "Waiting"
    Succeeded = "Succeeded"
    Failed = "Failed"
    Skipped = "Skipped"
    Cancelled = "Cancelled"


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_type: QuestionType
    prompt_text: Annotated[str, Field(max_length=2000, min_length=1)]
    object_ref: UUID
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    expires_at: AwareDatetime


class WaitResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    step_id: UUID
    wait_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    kind: Kind
    status: Status
    object_id: UUID
    object_version: Annotated[str, Field(min_length=1)]
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    responsible_principal_id: UUID | None
    responsible_role: Annotated[str | None, Field(max_length=128, min_length=1)]
    expires_at: AwareDatetime
    wake_condition_ref: Annotated[str, Field(min_length=1)]
    question: Question | None
    answer_schema: SchemaVersionBinding | None
    source_ref: Annotated[str | None, Field(min_length=1)]
    decision_ref: UUID | None
    resolution_ref: Annotated[str | None, Field(min_length=1)]
    evidence_refs: list[EvidenceRef]


class Error(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class StepResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    step_id: UUID
    node_key: Annotated[str, Field(max_length=128, min_length=1)]
    activation_no: Annotated[int, Field(ge=0)]
    status: Status1
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result_ref: Annotated[str | None, Field(min_length=1)]
    blockers: list[WaitResult]
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    error: Error | None
