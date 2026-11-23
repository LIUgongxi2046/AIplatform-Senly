from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class QualityRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1, pattern="\\S")]


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class QualityAssetKind(Enum):
    EVALUATION_DATASET = "EVALUATION_DATASET"
    EVALUATOR = "EVALUATOR"
    EVALUATION_FEEDBACK_RULE = "EVALUATION_FEEDBACK_RULE"


class DatasetPurpose(Enum):
    DEBUG = "DEBUG"
    VALIDATION = "VALIDATION"
    INDEPENDENT_ACCEPTANCE = "INDEPENDENT_ACCEPTANCE"


class EvaluatorKind(Enum):
    RULE = "RULE"
    CODE = "CODE"
    LLM_JUDGE = "LLM_JUDGE"


class EvaluationState(Enum):
    Created = "Created"
    Running = "Running"
    Completed = "Completed"
    Failed = "Failed"
    Unknown = "Unknown"
    Cancelled = "Cancelled"


class EvaluationVerdict(Enum):
    NOT_RUN = "NOT_RUN"
    Passed = "Passed"
    Failed = "Failed"
    PendingReview = "PendingReview"
    InsufficientEvidence = "InsufficientEvidence"


class EvaluationResponseKind(Enum):
    ANSWER = "ANSWER"
    REFUSAL = "REFUSAL"
    UNKNOWN = "UNKNOWN"
    NOT_RUN = "NOT_RUN"


class VerificationItemState(Enum):
    Passed = "Passed"
    Failed = "Failed"
    NOT_RUN = "NOT_RUN"
    PendingReview = "PendingReview"
    Blocked = "Blocked"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class VerificationCategory(Enum):
    DATA = "DATA"
    LOGIC = "LOGIC"
    ACTIONS = "ACTIONS"
    RECEIPT = "RECEIPT"
    ACCESS = "ACCESS"
    OPERATIONS = "OPERATIONS"
    RECOVERY = "RECOVERY"
    COST = "COST"
    SUPPORT = "SUPPORT"


class VerificationIndependence(Enum):
    Independent = "Independent"
    Assisted = "Assisted"
    SharedAccount = "SharedAccount"
    Unknown = "Unknown"
    NOT_RUN = "NOT_RUN"


class VerificationReviewDecision(Enum):
    PASS = "PASS"
    CONDITIONAL = "CONDITIONAL"
    REQUEST_EVIDENCE = "REQUEST_EVIDENCE"
    REJECT = "REJECT"
    DEFER = "DEFER"


class VerificationReviewState(Enum):
    Pending = "Pending"
    Approved = "Approved"
    Rejected = "Rejected"
    NeedsEvidence = "NeedsEvidence"
    Deferred = "Deferred"


class VerificationReceiptState(Enum):
    Pending = "Pending"
    Received = "Received"
    Returned = "Returned"


class AcceptanceState(Enum):
    Draft = "Draft"
    Running = "Running"
    ReviewPending = "ReviewPending"
    Passed = "Passed"
    Conditional = "Conditional"
    Rejected = "Rejected"
    Blocked = "Blocked"


class HandoverState(Enum):
    Draft = "Draft"
    Running = "Running"
    ReviewPending = "ReviewPending"
    Received = "Received"
    Rejected = "Rejected"
    Blocked = "Blocked"


class EvidenceSupportDecision(Enum):
    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    INSUFFICIENT = "INSUFFICIENT"


class EvaluationBusinessRisk(Enum):
    NO_SIGNIFICANT_RISK = "NO_SIGNIFICANT_RISK"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    UNUSABLE = "UNUSABLE"


class EvaluationFeedbackTrigger(Enum):
    ANOMALY_OR_FEEDBACK = "ANOMALY_OR_FEEDBACK"
    EACH_COMPLETION = "EACH_COMPLETION"
    COST_ANOMALY = "COST_ANOMALY"


class EvaluationComparisonState(Enum):
    Comparable = "Comparable"
    ConfigurationDifference = "ConfigurationDifference"
    InsufficientEvidence = "InsufficientEvidence"


class EvaluationSampleMembership(Enum):
    BOTH = "BOTH"
    BASELINE_ONLY = "BASELINE_ONLY"
    CANDIDATE_ONLY = "CANDIDATE_ONLY"


class HandoverSupportTerm(Enum):
    FIXED_TERM = "FIXED_TERM"
    ONGOING = "ONGOING"


class EvaluationSchemaIssue(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    path: list[str]
    keyword: Annotated[str, Field(min_length=1)]


class Verdict(Enum):
    Passed = "Passed"
    Failed = "Failed"


class Decision(Enum):
    ACCEPT = "ACCEPT"
    RETURN = "RETURN"


class State(Enum):
    Received = "Received"
    Returned = "Returned"


class QualityError(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class GoldenTaskSample(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    sample_id: UUID
    source_ref: UUID
    license_ref: UUID
    source_version: Annotated[str, Field(min_length=1, pattern="\\S")]
    input_ref: UUID
    expected_evidence_ids: list[UUID]
    expected_business_rule: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    actor_scope: UUID
    risk_class: Annotated[str, Field(max_length=64, min_length=1)]
    annotator_id: UUID
    reviewer_id: UUID
    evaluation_version: UUID
    required: bool
    source_run_id: UUID | None


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    text: Annotated[str, Field(max_length=32000, min_length=1, pattern="\\S")]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, Any], Field(max_length=100)]
    source_event_id: UUID | None = None


class Input1(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100, min_length=1)]
    variables: Annotated[dict[str, Any], Field(max_length=100)]
    source_event_id: UUID | None = None


class Input2(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, Any], Field(max_length=100, min_length=1)]
    source_event_id: UUID | None = None


class Input3(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    text: Annotated[str, Field(max_length=32000)]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    variables: Annotated[dict[str, Any], Field(max_length=100)]
    source_event_id: UUID


class EvaluationSampleInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATION_SAMPLE_INPUT"]
    project_id: UUID
    source_ref: UUID
    source_version: Annotated[str, Field(min_length=1, pattern="\\S")]
    license_ref: UUID
    retention_policy_id: UUID
    input: Input | Input1 | Input2 | Input3


class EvaluationSampleSet(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATION_SAMPLE_SET"]
    project_id: UUID
    purpose: DatasetPurpose
    scope_ref: UUID
    purpose_approval_ref: UUID
    retention_policy_id: UUID
    source_time_partition_ref: UUID
    leakage_check_ref: UUID
    samples: Annotated[list[GoldenTaskSample], Field(min_length=1)]


class EvaluationSchemaExpectation(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    sample_id: UUID
    valid: bool


class EvaluationSchemaRule(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATION_SCHEMA_RULE"]
    project_id: UUID
    expectations: Annotated[list[EvaluationSchemaExpectation], Field(min_length=1)]


class EvaluationWorkflowExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: UUID
    output: dict[str, Any]


class EvaluationWorkflowRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["EVALUATION_WORKFLOW_RULE"]
    project_id: UUID
    expectations: Annotated[list[EvaluationWorkflowExpectation], Field(min_length=1)]


class RunState(Enum):
    Succeeded = "Succeeded"
    Failed = "Failed"
    Rejected = "Rejected"
    Cancelled = "Cancelled"
    Expired = "Expired"


class EvaluationWorkflowObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: UUID
    input_ref: UUID
    input_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    case_run_id: UUID
    case_result_ref: UUID
    run_state: RunState
    expected_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    output_sha256: Annotated[str | None, Field(pattern="^[a-f0-9]{64}$")]


class EvaluationSchemaObservation(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    sample_id: UUID
    input_ref: UUID
    schema_ref: UUID
    input_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    schema_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    expected_valid: bool
    actual_valid: bool
    issues: Annotated[list[EvaluationSchemaIssue], Field(max_length=50)]
    truncated: bool


class EvaluationExecutionReceipt(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    evaluation_id: UUID
    snapshot_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    report_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class EvaluationDatasetDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATION_DATASET"]
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    project_id: UUID
    purpose: DatasetPurpose
    source_set_ref: UUID
    purpose_approval_ref: UUID
    scope_ref: UUID
    retention_policy_id: UUID
    passing_threshold: Annotated[float, Field(ge=0.0, le=1.0)]
    threshold_basis_ref: UUID
    source_time_partition_ref: UUID
    leakage_check_ref: UUID


class EvaluatorDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATOR"]
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    project_id: UUID
    evaluator_kind: EvaluatorKind
    rule_version_ref: UUID | None
    code_source_ref: UUID | None
    model_configuration_ref: UUID | None
    prompt_version: UUID | None
    input_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    output_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    scope_ref: UUID
    budget_scope_id: UUID
    service_objective_ref: UUID


class EvaluationFeedbackRuleDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATION_FEEDBACK_RULE"]
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    project_id: UUID | None
    sampling_ratio: Annotated[float, Field(ge=0.0, le=1.0)]
    trigger: EvaluationFeedbackTrigger
    scope_ref: UUID
    purpose_approval_ref: UUID
    retention_policy_id: UUID
    enqueue_for_triage: bool
    target_dataset_id: UUID | None


class QualityVersionContent(
    RootModel[EvaluationDatasetDefinition | EvaluatorDefinition | EvaluationFeedbackRuleDefinition]
):
    root: EvaluationDatasetDefinition | EvaluatorDefinition | EvaluationFeedbackRuleDefinition


class VerificationSummary(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    original_denominator: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    required_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    passed_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    failed_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    not_run_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    pending_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    blocked_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    not_applicable_count: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    all_required_passed: bool
    evidence_complete: bool
    passed_ratio: Annotated[float | None, Field(ge=0.0, le=1.0)]


class QualityResourceMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    source_ref: UUID
    created_by: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime


class EvaluationConfigurationSnapshot(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    evaluation_id: UUID
    project_id: UUID
    manifest_id: UUID
    dataset_version: UUID
    dataset_definition: EvaluationDatasetDefinition
    evaluator_version: UUID
    evaluator_definition: EvaluatorDefinition
    fixed_sample_set_ref: UUID
    original_denominator: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    dependency_snapshot_ref: UUID
    snapshot_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    captured_at: AwareDatetime


class EvaluationStartInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    manifest_id: UUID
    dataset_version: UUID
    evaluator_version: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class EvaluationAnnotationInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    sample_id: UUID
    result_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evidence_support: EvidenceSupportDecision
    answer_completeness: Annotated[int, Field(ge=1, le=5)]
    business_risk: EvaluationBusinessRisk
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[QualityRef], Field(min_length=1)]


class EvaluationAnnotation(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    annotation_id: UUID
    evaluation_id: UUID
    sample_id: UUID
    result_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evidence_support: EvidenceSupportDecision
    answer_completeness: Annotated[int, Field(ge=1, le=5)]
    business_risk: EvaluationBusinessRisk
    reason_ref: UUID
    evidence_refs: list[QualityRef]
    annotated_by: UUID
    annotated_at: AwareDatetime


class VerificationScopeItem(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    item_id: UUID
    category: VerificationCategory
    required: bool
    original_assertion_ref: UUID
    original_assertion: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    expected_result_ref: UUID
    source_ref: UUID


class VerificationItemInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    item_id: UUID
    original_assertion_ref: UUID
    assertion_text: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    requested_result: VerificationItemState
    actual_result_ref: Annotated[str | None, Field(min_length=1)]
    execution_ref: UUID | None
    evidence_refs: list[QualityRef]
    notes: Annotated[str | None, Field(max_length=4000, min_length=1)]


class VerificationItemResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    result_id: UUID
    resource_id: UUID
    scope_snapshot_ref: UUID
    item_id: UUID
    result_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    original_assertion_ref: UUID
    assertion_text: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    state: VerificationItemState
    actual_result_ref: Annotated[str | None, Field(min_length=1)]
    execution_ref: UUID | None
    executed_by: UUID | None
    executed_at: AwareDatetime | None
    independence: VerificationIndependence
    independence_evidence_ref: UUID | None
    evidence_refs: list[QualityRef]
    notes_ref: UUID | None
    recorded_by: UUID
    recorded_at: AwareDatetime


class VerificationItemView(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: VerificationScopeItem
    latest_result: VerificationItemResult | None


class VerificationRecordInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_snapshot_ref: UUID
    items: Annotated[list[VerificationItemInput], Field(min_length=1)]


class VerificationRemainingCondition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    item_id: UUID
    owner_id: UUID
    condition: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    deadline_at: AwareDatetime
    evidence_refs: list[QualityRef]


class VerificationReviewInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_snapshot_ref: UUID
    result_snapshot_ref: UUID
    decision: VerificationReviewDecision
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[QualityRef], Field(min_length=1)]
    usable_item_ids: list[UUID]
    limitations: Annotated[str | None, Field(max_length=4000, min_length=1)]
    remaining_conditions: list[VerificationRemainingCondition]
    deadline_at: AwareDatetime | None


class VerificationDecision(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    decision_id: UUID
    resource_id: UUID
    scope_snapshot_ref: UUID
    result_snapshot_ref: UUID
    decision: VerificationReviewDecision
    reason_ref: UUID
    evidence_refs: list[QualityRef]
    usable_item_ids: list[UUID]
    limitations: Annotated[str | None, Field(max_length=4000, min_length=1)]
    remaining_conditions: list[VerificationRemainingCondition]
    deadline_at: AwareDatetime | None
    decided_by: UUID
    decided_at: AwareDatetime


class VerificationReceiveInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_snapshot_ref: UUID
    decision_ref: UUID
    decision: Decision
    notes: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class VerificationReceipt(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    receipt_id: UUID
    resource_id: UUID
    scope_snapshot_ref: UUID
    decision_ref: UUID
    state: State
    received_by: UUID
    received_at: AwareDatetime
    evidence_ref: UUID
    notes_ref: UUID


class AcceptanceDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]
    use_case_id: UUID
    readiness_revision_id: UUID
    approved_scope_ref: UUID
    approved_scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    task_set_version: UUID
    independent_dataset_version: UUID
    configuration_manifest_id: UUID
    target_environment_id: UUID
    purpose_approval_ref: UUID
    receiver_role_refs: Annotated[list[UUID], Field(min_length=1)]
    responsible_employee_id: UUID
    procurement_scope_ref: UUID | None


class AcceptanceView(QualityResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["ACCEPTANCE"]
    definition: AcceptanceDefinition
    state: AcceptanceState
    scope_snapshot_ref: UUID | None
    summary: VerificationSummary | None
    result_snapshot_ref: UUID | None
    review_state: VerificationReviewState
    decision_ref: UUID | None
    receipt_state: VerificationReceiptState
    receipt_ref: UUID | None
    full_scope_received: bool
    conditional_scope_ref: UUID | None
    remaining_conditions_ref: UUID | None
    deadline_at: AwareDatetime | None


class AcceptanceCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: AcceptanceDefinition


class AcceptancePatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: AcceptanceDefinition


class VerificationStartInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=4000, min_length=1, pattern="\\S")]


class HandoverDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    acceptance_id: UUID
    acceptance_scope_ref: UUID
    acceptance_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    receiver_team_id: UUID
    receiver_ids: Annotated[list[UUID], Field(min_length=1)]
    asset_package_refs: Annotated[list[UUID], Field(min_length=1)]
    required_operations_set_ref: UUID
    account_control_policy_ref: UUID
    credential_control_policy_ref: UUID
    supplier_access_policy_ref: UUID
    procurement_ref: UUID | None
    support_agreement_ref: UUID
    support_owner_ids: Annotated[list[UUID], Field(min_length=1)]
    support_term: HandoverSupportTerm
    support_starts_at: AwareDatetime
    support_ends_at: AwareDatetime | None
    cost_terms_ref: UUID


class HandoverView(QualityResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["HANDOVER"]
    definition: HandoverDefinition
    state: HandoverState
    scope_snapshot_ref: UUID | None
    summary: VerificationSummary | None
    result_snapshot_ref: UUID | None
    review_state: VerificationReviewState
    decision_ref: UUID | None
    receipt_state: VerificationReceiptState
    receipt_ref: UUID | None
    full_scope_received: bool
    account_control_result_ref: UUID | None
    credential_control_result_ref: UUID | None
    supplier_access_result_ref: UUID | None
    support_confirmation_ref: UUID | None


class HandoverCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: HandoverDefinition


class HandoverPatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: HandoverDefinition


class EvaluationComparisonItem(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    sample_id: UUID
    membership: EvaluationSampleMembership
    baseline_result_ref: Annotated[str | None, Field(min_length=1)]
    candidate_result_ref: Annotated[str | None, Field(min_length=1)]
    baseline_score: Annotated[float | None, Field(ge=0.0, le=1.0)]
    candidate_score: Annotated[float | None, Field(ge=0.0, le=1.0)]
    comparison_state: EvaluationComparisonState
    same_dataset_version: bool
    same_evaluator_version: bool
    score_delta: Annotated[float | None, Field(ge=-1.0, le=1.0)]


class AcceptancePage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[AcceptanceView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class HandoverPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[HandoverView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class EvaluationAnnotationPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[EvaluationAnnotation]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class VerificationItemPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[VerificationItemView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    scope_snapshot_ref: UUID
    original_denominator: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class VerificationDecisionPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[VerificationDecision]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class VerificationReceiptPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[VerificationReceipt]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class EvaluationComparisonPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    project_id: UUID
    baseline_evaluation_id: UUID
    candidate_evaluation_id: UUID
    baseline_denominator: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    candidate_denominator: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    items: list[EvaluationComparisonItem]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class QualityErrorModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class EvaluationView(QualityResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVALUATION"]
    project_id: UUID
    run_id: UUID
    configuration_snapshot_ref: UUID
    state: EvaluationState
    verdict: EvaluationVerdict
    summary: VerificationSummary
    result_snapshot_ref: UUID | None
    review_state: VerificationReviewState
    review_ref: UUID | None
    receipt_state: VerificationReceiptState
    receipt_ref: UUID | None
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    error: QualityErrorModel | None


class EvaluationSampleResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    evaluation_id: UUID
    sample: GoldenTaskSample
    result_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    state: VerificationItemState
    response_kind: EvaluationResponseKind
    evaluator_kind: EvaluatorKind
    score: Annotated[float | None, Field(ge=0.0, le=1.0)]
    actual_result_ref: Annotated[str | None, Field(min_length=1)]
    reason_ref: UUID | None
    evidence_refs: list[QualityRef]
    call_ids: list[UUID]
    evaluated_at: AwareDatetime | None
    error: QualityErrorModel | None


class EvaluationExecutionReport(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    evaluation_id: UUID
    rule_ref: UUID
    executor_id: UUID
    delegation_id: UUID
    delegation_approval_ref: UUID
    snapshot_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    rule_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    completed_at: AwareDatetime
    verdict: Verdict
    summary: VerificationSummary
    samples: Annotated[list[EvaluationSampleResult], Field(min_length=1)]


class EvaluationPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[EvaluationView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class EvaluationSamplePage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[EvaluationSampleResult]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    original_denominator: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result_snapshot_ref: UUID
