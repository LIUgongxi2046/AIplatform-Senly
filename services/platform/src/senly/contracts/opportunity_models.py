from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class PlanningRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Hypothesis(RootModel[str]):
    root: Annotated[str, Field(max_length=2000, min_length=1)]


class State(Enum):
    Known = "Known"
    Unknown = "Unknown"


class ScoreDimension(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: Annotated[int | None, Field(ge=1, le=5)]
    state: State
    evidence_refs: list[PlanningRef]
    reason: Annotated[str | None, Field(max_length=4000, min_length=1)]


class OpportunityScores(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: ScoreDimension
    frequency_coverage: ScoreDimension
    data_readiness: ScoreDimension
    feasibility: ScoreDimension
    reusability: ScoreDimension
    measurability: ScoreDimension


class DecisionInput(RootModel[str]):
    root: Annotated[str, Field(max_length=2000, min_length=1)]


class FiveElements(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_type: Annotated[str | None, Field(max_length=2000, min_length=1)]
    interface: Annotated[str | None, Field(max_length=2000, min_length=1)]
    decision: Annotated[str | None, Field(max_length=2000, min_length=1)]
    decision_inputs: Annotated[list[DecisionInput] | None, Field(min_length=1)]
    action: Annotated[str | None, Field(max_length=2000, min_length=1)]


class DiagnosticFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: State
    finding: Annotated[str | None, Field(max_length=4000, min_length=1)]
    evidence_refs: list[PlanningRef]


class UseCaseDiagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    personnel: DiagnosticFinding
    collaboration: DiagnosticFinding
    technology: DiagnosticFinding


class ReadinessCheckKind(Enum):
    ACCOUNT_ENVIRONMENT = "ACCOUNT_ENVIRONMENT"
    DATA_LICENSE = "DATA_LICENSE"
    INTERFACE = "INTERFACE"
    BUSINESS_BASELINE = "BUSINESS_BASELINE"
    REAL_SAMPLES = "REAL_SAMPLES"
    ACCEPTANCE_THRESHOLDS = "ACCEPTANCE_THRESHOLDS"
    SUPPORT_PERSONNEL = "SUPPORT_PERSONNEL"
    BUSINESS_RECEIVER = "BUSINESS_RECEIVER"
    COMMITTED_RESOURCES = "COMMITTED_RESOURCES"


class ReadinessDecision(Enum):
    PENDING_EVIDENCE = "PENDING_EVIDENCE"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class Status(Enum):
    MISSING = "MISSING"
    VERIFYING = "VERIFYING"
    SATISFIED = "SATISFIED"
    FAILED = "FAILED"
    STALE = "STALE"


class ScoreState(Enum):
    Known = "Known"
    Unknown = "Unknown"


class Decision(Enum):
    CONTINUE = "CONTINUE"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    DEFER = "DEFER"
    REJECT = "REJECT"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class OpportunityDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    problem: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    hypotheses: Annotated[list[Hypothesis], Field(min_length=1)]
    process_ref: UUID | None
    baseline_ref: UUID | None
    interview_refs: list[UUID]
    expected_result: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    success_criteria_ref: UUID | None
    scores: OpportunityScores | None


class UseCaseDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    five_elements: FiveElements
    trigger: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    process_ref: UUID | None
    exception_rules_ref: UUID | None
    final_receiver_id: UUID | None
    business_completion_ref: UUID | None
    diagnosis: UseCaseDiagnosis | None
    baseline_ref: UUID | None
    sample_dataset_ref: UUID | None
    acceptance_scope_ref: UUID | None
    responsibility_ref: UUID | None
    resource_plan_ref: UUID | None


class ReadinessCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ReadinessCheckKind
    evidence_refs: list[PlanningRef]
    owner_id: UUID | None


class ReadinessCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ReadinessCheckKind
    status: Status
    evidence_refs: list[PlanningRef]
    owner_id: UUID | None
    checked_at: AwareDatetime | None
    expires_at: AwareDatetime | None
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class OpportunityView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    opportunity_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    domain: Annotated[str, Field(max_length=64, min_length=1)]
    source_ref: UUID
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    scope_ref: UUID
    status: Annotated[str, Field(max_length=24, min_length=1)]
    definition: OpportunityDefinition
    weighted_score: Annotated[
        str | None, Field(pattern="^(100(\\.0{1,2})?|([0-9]|[1-9][0-9])(\\.[0-9]{1,2})?)$")
    ]
    score_state: ScoreState
    readiness_ref: UUID | None
    value_record_ref: UUID | None
    decision_ref: UUID | None
    next_receiver_id: UUID | None
    exit_request_ref: UUID | None


class UseCaseView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    use_case_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    opportunity_id: UUID
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    scope_ref: UUID
    status: Annotated[str, Field(max_length=24, min_length=1)]
    definition: UseCaseDefinition
    readiness_ref: UUID | None
    decision_ref: UUID | None
    exit_request_ref: UUID | None


class ReadinessView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    readiness_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    use_case_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    scope_ref: UUID
    evidence_ref: UUID
    checks: Annotated[list[ReadinessCheckResult], Field(max_length=9, min_length=9)]
    decision: ReadinessDecision
    decision_ref: UUID | None
    effective: bool
    exit_request_ref: UUID | None


class OpportunityCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: Annotated[str, Field(max_length=64, min_length=1)]
    source_ref: UUID
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    scope_ref: UUID
    definition: OpportunityDefinition


class OpportunityPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    scope_ref: UUID | None = None
    definition: OpportunityDefinition | None = None


class UseCaseCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opportunity_id: UUID
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    scope_ref: UUID
    definition: UseCaseDefinition


class UseCasePatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    scope_ref: UUID | None = None
    definition: UseCaseDefinition | None = None


class ReadinessCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    use_case_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    scope_ref: UUID
    evidence_ref: UUID
    checks: Annotated[list[ReadinessCheckInput], Field(max_length=9)]


class ReadinessPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: UUID | None = None
    scope_ref: UUID | None = None
    evidence_ref: UUID | None = None
    checks: Annotated[list[ReadinessCheckInput] | None, Field(max_length=9)] = None


class PlanningReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Decision
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]
    owner_id: UUID
    scope_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class PlanningApproveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    readiness_ref: UUID
    readiness_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]
    owner_id: UUID
    scope_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class PlanningExitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_at: AwareDatetime
    open_items_snapshot_ref: UUID
    handoff_refs: list[UUID]
    readiness_ref: UUID | None
    value_record_ref: UUID | None
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]
    owner_id: UUID
    scope_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class OpportunityPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[OpportunityView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class UseCasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[UseCaseView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ReadinessPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ReadinessView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
