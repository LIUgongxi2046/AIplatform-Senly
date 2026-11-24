from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class RunStepSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    step_id: UUID
    call_id: UUID
    trace_id: Annotated[str, Field(pattern="^[a-f0-9]{32}$")]
    span_id: Annotated[str, Field(pattern="^[a-f0-9]{16}$")]


class SchemaVersionBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_id: AnyUrl
    schema_version: Annotated[str, Field(pattern="^[0-9]+\\.[0-9]+\\.[0-9]+$")]


class Kind(Enum):
    HUMAN = "HUMAN"
    DEVICE = "DEVICE"
    EXTERNAL_RESULT = "EXTERNAL_RESULT"
    UNKNOWN_WRITE = "UNKNOWN_WRITE"


class RunWaitStatus(Enum):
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
    status: RunWaitStatus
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


class StepAttemptStatus(Enum):
    Running = "Running"
    Succeeded = "Succeeded"
    Failed = "Failed"
    Expired = "Expired"
    Cancelled = "Cancelled"


class StepSpanPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[RunStepSpan]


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


class StepAttemptView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    attempt_no: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: StepAttemptStatus
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    error_ref: UUID | None


class StepEvidenceWait(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wait_id: UUID
    kind: Kind
    status: RunWaitStatus


class StepOutputView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    step_id: UUID
    result_ref: UUID
    schema_id: Annotated[str, Field(min_length=1)]
    schema_version: Annotated[str, Field(pattern="^[0-9]+\\.[0-9]+\\.[0-9]+$")]
    input_available: bool
    input: Any
    output: Any


class TechnicalRunKind(Enum):
    debug = "debug"
    service = "service"


class TechnicalRunCount(RootModel[str]):
    root: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]


class ExecutionState1(Enum):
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


class TechnicalRunSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    debug: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    service: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    failed: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]


class AgentStepOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_id: UUID
    response_ref: UUID
    evidence_ref: UUID
    provider_request_id: Annotated[str, Field(max_length=256, min_length=1)]
    output: Any


class SchemaDebugVariables(RootModel[dict[str, Any]]):
    root: Annotated[dict[str, Any], Field(max_length=100)]


class Scenario(Enum):
    standard = "standard"
    missing_required = "missing_required"


class Scope(Enum):
    schema = "schema"
    workflow = "workflow"


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: list[str]
    keyword: Annotated[str, Field(min_length=1)]


class WorkflowDebugNodeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: dict[str, Any] | None = None
    variables: SchemaDebugVariables


class FailedAt(Enum):
    input = "input"
    node = "node"
    output = "output"


class State(Enum):
    Succeeded = "Succeeded"
    Failed = "Failed"
    Running = "Running"
    Pending = "Pending"
    Cancelled = "Cancelled"
    Skipped = "Skipped"
    WaitingHuman = "WaitingHuman"
    Rejected = "Rejected"
    Expired = "Expired"


class WorkflowDebugStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    title: Annotated[str, Field(max_length=200, min_length=1)]
    state: State
    result_ref: UUID | None
    elapsed_ms: Annotated[int | None, Field(ge=0)]
    node_kind: Annotated[str | None, Field(pattern="^[a-z][a-z0-9-]*$")] = None
    input: dict[str, Any] | None = None
    output: SchemaDebugVariables | None = None
    wait_id: UUID | None = None
    decision_ref: UUID | None = None


class State1(Enum):
    Selected = "Selected"
    Skipped = "Skipped"
    Pending = "Pending"


class WorkflowDebugEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edge_id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    source_id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    target_id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    label: Annotated[str, Field(max_length=200, min_length=1)]
    state: State1


class ExecutionState2(Enum):
    Succeeded = "Succeeded"
    Failed = "Failed"
    Running = "Running"
    WaitingHuman = "WaitingHuman"
    Rejected = "Rejected"
    Cancelled = "Cancelled"
    Expired = "Expired"


class Dependency(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class LastDisposition(Enum):
    CREATED = "CREATED"
    MISSED = "MISSED"
    REJECTED = "REJECTED"
    SKIPPED_OVERLAP = "SKIPPED_OVERLAP"
    CANCELLED = "CANCELLED"


class TriggerScheduleView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trigger_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    cron: Annotated[str, Field(max_length=128, min_length=1)]
    timezone: Annotated[str, Field(max_length=64, min_length=1)]
    next_run_at: AwareDatetime | None
    last_scheduled_at: AwareDatetime | None
    last_disposition: LastDisposition | None


class TriggerStateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_run_id: UUID
    occurred_at: AwareDatetime
    enabled: bool


class ExecutionState(Enum):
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


class Version(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    environment_id: UUID
    organization_id: UUID
    initiator_id: UUID
    manifest_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    resumed_from_run_id: UUID | None = None
    execution_state: ExecutionState
    business_state: BusinessState
    metering_state: MeteringState
    audit_state: AuditState
    snapshot_sequence: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    cursor: Annotated[str, Field(min_length=1)]
    created_at: AwareDatetime
    deadline_at: AwareDatetime


class TechnicalRunItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    environment_id: UUID
    organization_id: UUID
    application_id: UUID
    project_id: UUID | None
    initiator_id: UUID
    manifest_id: UUID
    kind: TechnicalRunKind
    purpose: str
    execution_state: ExecutionState1
    created_at: AwareDatetime
    elapsed_ms: TechnicalRunCount | None
    application_revision: Version | None
    workflow_revision_id: UUID | None


class TechnicalRunPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[TechnicalRunItem]
    summary: TechnicalRunSummary
    total_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    next_cursor: str | None
    as_of: AwareDatetime


class SchemaDebugInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    input: SchemaDebugVariables
    deadline_at: AwareDatetime
    session_id: UUID | None = None
    scenario: Scenario
    scope: Scope | None = None


class WorkflowDebugResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    output_schema_ref: UUID
    output_schema_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    output: SchemaDebugVariables | None
    failed_at: FailedAt | None
    steps: list[WorkflowDebugStep]
    edges: list[WorkflowDebugEdge] | None = None


class TriggerView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    node_key: Annotated[str, Field(max_length=128, min_length=1)]
    queue: Annotated[str, Field(min_length=1)]
    dependencies: list[Dependency]
    source_run_id: UUID
    discovered_at: AwareDatetime
    enabled: bool
    schedule: TriggerScheduleView | None


class TriggerPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[TriggerView]
    as_of: AwareDatetime


class TriggerHistoryPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    node_key: Annotated[str, Field(max_length=128, min_length=1)]
    items: list[TriggerStateChange]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class StepEvidenceNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    step_id: UUID
    node_key: str
    queue: str
    status: Status1
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    dependencies: list[str]
    result_ref: UUID | None
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    error: Error | None


class SchemaDebugReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    input_schema_ref: UUID
    input_schema_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    configuration_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    scenario: Scenario
    passed: bool
    issues: Annotated[list[Issue], Field(max_length=50)]
    truncated: bool
    workflow: WorkflowDebugResult | None = None


class SchemaDebugView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    session_id: UUID
    initiator_id: UUID
    execution_state: ExecutionState2
    created_at: AwareDatetime
    report: SchemaDebugReport


class SchemaDebugHistory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[SchemaDebugView]
    next_cursor: Annotated[str | None, Field(min_length=1)] = None


class StepEvidenceView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: Run
    span: RunStepSpan | None
    step: StepEvidenceNode
    attempts: list[StepAttemptView]
    waits: list[StepEvidenceWait]
