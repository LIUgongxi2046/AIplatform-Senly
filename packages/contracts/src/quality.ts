export type QualityId = string;
export type QualityVersion = string;
export type QualityCount = string;
export type QualityOptionalId = string | null;
export type QualityRef = string;
export type QualityOptionalRef = string | null;
export type QualityText = string;
export type QualityOptionalText = string | null;
export type QualityTime = string;
export type QualityOptionalTime = string | null;
export type QualityIds = QualityId[];
export type QualityRefs = QualityRef[];
export type QualityAssetKind =
  | "EVALUATION_DATASET"
  | "EVALUATOR"
  | "EVALUATION_FEEDBACK_RULE";
export type DatasetPurpose = "DEBUG" | "VALIDATION" | "INDEPENDENT_ACCEPTANCE";
export type EvaluatorKind = "RULE" | "CODE" | "LLM_JUDGE";
export type EvaluationState =
  | "Created"
  | "Running"
  | "Completed"
  | "Failed"
  | "Unknown"
  | "Cancelled";
export type EvaluationVerdict =
  | "NOT_RUN"
  | "Passed"
  | "Failed"
  | "PendingReview"
  | "InsufficientEvidence";
export type EvaluationResponseKind =
  | "ANSWER"
  | "REFUSAL"
  | "UNKNOWN"
  | "NOT_RUN";
export type VerificationItemState =
  | "Passed"
  | "Failed"
  | "NOT_RUN"
  | "PendingReview"
  | "Blocked"
  | "NOT_APPLICABLE";
export type VerificationCategory =
  | "DATA"
  | "LOGIC"
  | "ACTIONS"
  | "RECEIPT"
  | "ACCESS"
  | "OPERATIONS"
  | "RECOVERY"
  | "COST"
  | "SUPPORT";
export type VerificationIndependence =
  | "Independent"
  | "Assisted"
  | "SharedAccount"
  | "Unknown"
  | "NOT_RUN";
export type VerificationReviewDecision =
  | "PASS"
  | "CONDITIONAL"
  | "REQUEST_EVIDENCE"
  | "REJECT"
  | "DEFER";
export type VerificationReviewState =
  | "Pending"
  | "Approved"
  | "Rejected"
  | "NeedsEvidence"
  | "Deferred";
export type VerificationReceiptState = "Pending" | "Received" | "Returned";
export type AcceptanceState =
  | "Draft"
  | "Running"
  | "ReviewPending"
  | "Passed"
  | "Conditional"
  | "Rejected"
  | "Blocked";
export type HandoverState =
  | "Draft"
  | "Running"
  | "ReviewPending"
  | "Received"
  | "Rejected"
  | "Blocked";
export type EvidenceSupportDecision =
  | "SUPPORTED"
  | "UNSUPPORTED"
  | "INSUFFICIENT";
export type EvaluationBusinessRisk =
  | "NO_SIGNIFICANT_RISK"
  | "REVIEW_REQUIRED"
  | "UNUSABLE";
export type EvaluationFeedbackTrigger =
  | "ANOMALY_OR_FEEDBACK"
  | "EACH_COMPLETION"
  | "COST_ANOMALY";
export type EvaluationComparisonState =
  | "Comparable"
  | "ConfigurationDifference"
  | "InsufficientEvidence";
export type EvaluationSampleMembership =
  | "BOTH"
  | "BASELINE_ONLY"
  | "CANDIDATE_ONLY";
export type HandoverSupportTerm = "FIXED_TERM" | "ONGOING";

export type EvaluatorDefinition = {
  kind: "EVALUATOR";
  name: QualityText;
  project_id: QualityId;
  evaluator_kind: EvaluatorKind;
  rule_version_ref: QualityOptionalId;
  code_source_ref: QualityOptionalId;
  model_configuration_ref: QualityOptionalId;
  prompt_version: QualityOptionalId;
  input_schema_ref: QualityRef;
  output_schema_ref: QualityRef;
  scope_ref: QualityId;
  budget_scope_id: QualityId;
  service_objective_ref: QualityId;
};
export type QualityVersionContent =
  | EvaluationDatasetDefinition
  | EvaluatorDefinition
  | EvaluationFeedbackRuleDefinition;
export type EvaluationView = QualityResourceMetadata & {
  kind: "EVALUATION";
  project_id: QualityId;
  run_id: QualityId;
  configuration_snapshot_ref: QualityId;
  state: EvaluationState;
  verdict: EvaluationVerdict;
  summary: VerificationSummary;
  result_snapshot_ref: QualityOptionalId;
  review_state: VerificationReviewState;
  review_ref: QualityOptionalId;
  receipt_state: VerificationReceiptState;
  receipt_ref: QualityOptionalId;
  started_at: QualityOptionalTime;
  finished_at: QualityOptionalTime;
  error: QualityError | null;
  [k: string]: unknown;
};
export type EvaluationSampleResult = {
  environment_id: QualityId;
  organization_id: QualityId;
  evaluation_id: QualityId;
  sample: GoldenTaskSample;
  result_version: QualityVersion;
  state: VerificationItemState;
  response_kind: EvaluationResponseKind;
  evaluator_kind: EvaluatorKind;
  score: number | null;
  actual_result_ref: QualityOptionalRef;
  reason_ref: QualityOptionalId;
  evidence_refs: QualityRefs;
  call_ids: QualityIds;
  evaluated_at: QualityOptionalTime;
  error: QualityError | null;
};
export type VerificationItemInput = {
  item_id: QualityId;
  original_assertion_ref: QualityId;
  assertion_text: QualityText;
  requested_result: VerificationItemState;
  actual_result_ref: QualityOptionalRef;
  execution_ref: QualityOptionalId;
  evidence_refs: QualityRefs;
  notes: QualityOptionalText;
};
export type VerificationItemResult = {
  environment_id: QualityId;
  organization_id: QualityId;
  result_id: QualityId;
  resource_id: QualityId;
  scope_snapshot_ref: QualityId;
  item_id: QualityId;
  result_version: QualityVersion;
  original_assertion_ref: QualityId;
  assertion_text: QualityText;
  state: VerificationItemState;
  actual_result_ref: QualityOptionalRef;
  execution_ref: QualityOptionalId;
  executed_by: QualityOptionalId;
  executed_at: QualityOptionalTime;
  independence: VerificationIndependence;
  independence_evidence_ref: QualityOptionalId;
  evidence_refs: QualityRefs;
  notes_ref: QualityOptionalId;
  recorded_by: QualityId;
  recorded_at: QualityTime;
};
export type VerificationDecision = {
  environment_id: QualityId;
  organization_id: QualityId;
  decision_id: QualityId;
  resource_id: QualityId;
  scope_snapshot_ref: QualityId;
  result_snapshot_ref: QualityId;
  decision: VerificationReviewDecision;
  reason_ref: QualityId;
  evidence_refs: QualityRefs;
  usable_item_ids: QualityIds;
  limitations: QualityOptionalText;
  remaining_conditions: VerificationRemainingCondition[];
  deadline_at: QualityOptionalTime;
  decided_by: QualityId;
  decided_at: QualityTime;
};
export type AcceptanceView = QualityResourceMetadata & {
  kind: "ACCEPTANCE";
  definition: AcceptanceDefinition;
  state: AcceptanceState;
  scope_snapshot_ref: QualityOptionalId;
  summary: VerificationSummary | null;
  result_snapshot_ref: QualityOptionalId;
  review_state: VerificationReviewState;
  decision_ref: QualityOptionalId;
  receipt_state: VerificationReceiptState;
  receipt_ref: QualityOptionalId;
  full_scope_received: boolean;
  conditional_scope_ref: QualityOptionalId;
  remaining_conditions_ref: QualityOptionalId;
  deadline_at: QualityOptionalTime;
  [k: string]: unknown;
};
export type HandoverDefinition = {
  acceptance_id: QualityId;
  acceptance_scope_ref: QualityId;
  acceptance_version: QualityVersion;
  receiver_team_id: QualityId;
  receiver_ids: [QualityId, ...QualityId[]];
  asset_package_refs: [QualityId, ...QualityId[]];
  required_operations_set_ref: QualityId;
  account_control_policy_ref: QualityId;
  credential_control_policy_ref: QualityId;
  supplier_access_policy_ref: QualityId;
  procurement_ref: QualityOptionalId;
  support_agreement_ref: QualityId;
  support_owner_ids: [QualityId, ...QualityId[]];
  support_term: HandoverSupportTerm;
  support_starts_at: QualityTime;
  support_ends_at: QualityOptionalTime;
  cost_terms_ref: QualityId;
};
export type HandoverView = QualityResourceMetadata & {
  kind: "HANDOVER";
  definition: HandoverDefinition;
  state: HandoverState;
  scope_snapshot_ref: QualityOptionalId;
  summary: VerificationSummary | null;
  result_snapshot_ref: QualityOptionalId;
  review_state: VerificationReviewState;
  decision_ref: QualityOptionalId;
  receipt_state: VerificationReceiptState;
  receipt_ref: QualityOptionalId;
  full_scope_received: boolean;
  account_control_result_ref: QualityOptionalId;
  credential_control_result_ref: QualityOptionalId;
  supplier_access_result_ref: QualityOptionalId;
  support_confirmation_ref: QualityOptionalId;
  [k: string]: unknown;
};
export type EvaluationComparisonItem = {
  sample_id: QualityId;
  membership: EvaluationSampleMembership;
  baseline_result_ref: QualityOptionalRef;
  candidate_result_ref: QualityOptionalRef;
  baseline_score: number | null;
  candidate_score: number | null;
  comparison_state: EvaluationComparisonState;
  same_dataset_version: boolean;
  same_evaluator_version: boolean;
  score_delta: number | null;
};

export interface QualityError {
  code: string;
  request_id: QualityId;
  message: string;
  recovery_action:
    | "REAUTHENTICATE"
    | "READ_CURRENT"
    | "REVISE_INPUT"
    | "REQUEST_ACCESS"
    | "RECONCILE_ORIGINAL"
    | "CONTACT_OWNER"
    | "RESUME_STREAM";
  retryable: false;
  related_refs: string[];
}
export interface GoldenTaskSample {
  environment_id: QualityId;
  organization_id: QualityId;
  sample_id: QualityId;
  source_ref: QualityId;
  license_ref: QualityId;
  source_version: QualityRef;
  input_ref: QualityId;
  expected_evidence_ids: QualityIds;
  expected_business_rule: QualityText;
  actor_scope: QualityId;
  risk_class: string;
  annotator_id: QualityId;
  reviewer_id: QualityId;
  evaluation_version: QualityId;
  required: boolean;
  source_run_id: QualityOptionalId;
}
export interface EvaluationSampleInput {
  kind: "EVALUATION_SAMPLE_INPUT";
  project_id: QualityId;
  source_ref: QualityId;
  source_version: QualityRef;
  license_ref: QualityId;
  retention_policy_id: QualityId;
  input: (
    | { text?: string; [k: string]: unknown }
    | { resource_ids?: [unknown, ...unknown[]]; [k: string]: unknown }
    | { variables?: { [k: string]: unknown }; [k: string]: unknown }
  ) & {
    text: string;
    resource_ids: QualityId[];
    variables: { [k: string]: unknown };
  };
}
export interface EvaluationSampleSet {
  kind: "EVALUATION_SAMPLE_SET";
  project_id: QualityId;
  purpose: DatasetPurpose;
  scope_ref: QualityId;
  purpose_approval_ref: QualityId;
  retention_policy_id: QualityId;
  source_time_partition_ref: QualityId;
  leakage_check_ref: QualityId;
  samples: [GoldenTaskSample, ...GoldenTaskSample[]];
}
export interface EvaluationSchemaExpectation {
  sample_id: QualityId;
  valid: boolean;
}
export interface EvaluationSchemaRule {
  kind: "EVALUATION_SCHEMA_RULE";
  project_id: QualityId;
  expectations: [EvaluationSchemaExpectation, ...EvaluationSchemaExpectation[]];
}
export interface EvaluationWorkflowExpectation {
  sample_id: QualityId;
  output: { [k: string]: unknown };
}
export interface EvaluationWorkflowRule {
  kind: "EVALUATION_WORKFLOW_RULE";
  project_id: QualityId;
  expectations: [
    EvaluationWorkflowExpectation,
    ...EvaluationWorkflowExpectation[],
  ];
}
export interface EvaluationWorkflowObservation {
  sample_id: QualityId;
  input_ref: QualityId;
  input_checksum: string;
  case_run_id: QualityId;
  case_result_ref: QualityId;
  run_state: "Succeeded" | "Failed" | "Rejected" | "Cancelled" | "Expired";
  expected_sha256: string;
  output_sha256: string | null;
}
export interface EvaluationSchemaIssue {
  path: string[];
  keyword: string;
}
export interface EvaluationSchemaObservation {
  sample_id: QualityId;
  input_ref: QualityId;
  schema_ref: QualityId;
  input_checksum: string;
  schema_checksum: string;
  expected_valid: boolean;
  actual_valid: boolean;
  issues: EvaluationSchemaIssue[];
  truncated: boolean;
}
export interface EvaluationExecutionReceipt {
  evaluation_id: QualityId;
  snapshot_sha256: string;
  report_sha256: string;
}
export interface EvaluationExecutionReport {
  evaluation_id: QualityId;
  rule_ref: QualityId;
  executor_id: QualityId;
  delegation_id: QualityId;
  delegation_approval_ref: QualityId;
  snapshot_sha256: string;
  rule_checksum: string;
  completed_at: QualityTime;
  verdict: "Passed" | "Failed";
  summary: VerificationSummary;
  samples: [EvaluationSampleResult, ...EvaluationSampleResult[]];
}
export interface EvaluationDatasetDefinition {
  kind: "EVALUATION_DATASET";
  name: QualityText;
  project_id: QualityId;
  purpose: DatasetPurpose;
  source_set_ref: QualityId;
  purpose_approval_ref: QualityId;
  scope_ref: QualityId;
  retention_policy_id: QualityId;
  passing_threshold: number;
  threshold_basis_ref: QualityId;
  source_time_partition_ref: QualityId;
  leakage_check_ref: QualityId;
}
export interface EvaluationFeedbackRuleDefinition {
  kind: "EVALUATION_FEEDBACK_RULE";
  name: QualityText;
  project_id: QualityOptionalId;
  sampling_ratio: number;
  trigger: EvaluationFeedbackTrigger;
  scope_ref: QualityId;
  purpose_approval_ref: QualityId;
  retention_policy_id: QualityId;
  enqueue_for_triage: boolean;
  target_dataset_id: QualityOptionalId;
}
export interface VerificationSummary {
  original_denominator: QualityVersion;
  required_count: QualityCount;
  passed_count: QualityCount;
  failed_count: QualityCount;
  not_run_count: QualityCount;
  pending_count: QualityCount;
  blocked_count: QualityCount;
  not_applicable_count: QualityCount;
  all_required_passed: boolean;
  evidence_complete: boolean;
  passed_ratio: number | null;
}
export interface QualityResourceMetadata {
  environment_id: QualityId;
  organization_id: QualityId;
  resource_id: QualityId;
  version: QualityVersion;
  revision: QualityVersion;
  owner_id: QualityId;
  source_ref: QualityId;
  created_by: QualityId;
  created_at: QualityTime;
  updated_at: QualityTime;
  [k: string]: unknown;
}
export interface EvaluationConfigurationSnapshot {
  environment_id: QualityId;
  organization_id: QualityId;
  evaluation_id: QualityId;
  project_id: QualityId;
  manifest_id: QualityId;
  dataset_version: QualityId;
  dataset_definition: EvaluationDatasetDefinition;
  evaluator_version: QualityId;
  evaluator_definition: EvaluatorDefinition;
  fixed_sample_set_ref: QualityId;
  original_denominator: QualityVersion;
  dependency_snapshot_ref: QualityId;
  snapshot_sha256: string;
  captured_at: QualityTime;
}
export interface EvaluationStartInput {
  version: QualityVersion;
  manifest_id: QualityId;
  dataset_version: QualityId;
  evaluator_version: QualityId;
  reason: QualityText;
}
export interface EvaluationAnnotationInput {
  version: QualityVersion;
  sample_id: QualityId;
  result_version: QualityVersion;
  evidence_support: EvidenceSupportDecision;
  answer_completeness: number;
  business_risk: EvaluationBusinessRisk;
  reason: QualityText;
  evidence_refs: [QualityRef, ...QualityRef[]];
}
export interface EvaluationAnnotation {
  environment_id: QualityId;
  organization_id: QualityId;
  annotation_id: QualityId;
  evaluation_id: QualityId;
  sample_id: QualityId;
  result_version: QualityVersion;
  evidence_support: EvidenceSupportDecision;
  answer_completeness: number;
  business_risk: EvaluationBusinessRisk;
  reason_ref: QualityId;
  evidence_refs: QualityRefs;
  annotated_by: QualityId;
  annotated_at: QualityTime;
}
export interface VerificationScopeItem {
  item_id: QualityId;
  category: VerificationCategory;
  required: boolean;
  original_assertion_ref: QualityId;
  original_assertion: QualityText;
  expected_result_ref: QualityId;
  source_ref: QualityId;
}
export interface VerificationItemView {
  definition: VerificationScopeItem;
  latest_result: VerificationItemResult | null;
}
export interface VerificationRecordInput {
  version: QualityVersion;
  scope_snapshot_ref: QualityId;
  items: [VerificationItemInput, ...VerificationItemInput[]];
}
export interface VerificationRemainingCondition {
  item_id: QualityId;
  owner_id: QualityId;
  condition: QualityText;
  deadline_at: QualityTime;
  evidence_refs: QualityRefs;
}
export interface VerificationReviewInput {
  version: QualityVersion;
  scope_snapshot_ref: QualityId;
  result_snapshot_ref: QualityId;
  decision: VerificationReviewDecision;
  reason: QualityText;
  evidence_refs: [QualityRef, ...QualityRef[]];
  usable_item_ids: QualityIds;
  limitations: QualityOptionalText;
  remaining_conditions: VerificationRemainingCondition[];
  deadline_at: QualityOptionalTime;
}
export interface VerificationReceiveInput {
  version: QualityVersion;
  scope_snapshot_ref: QualityId;
  decision_ref: QualityId;
  decision: "ACCEPT" | "RETURN";
  notes: QualityText;
}
export interface VerificationReceipt {
  environment_id: QualityId;
  organization_id: QualityId;
  receipt_id: QualityId;
  resource_id: QualityId;
  scope_snapshot_ref: QualityId;
  decision_ref: QualityId;
  state: "Received" | "Returned";
  received_by: QualityId;
  received_at: QualityTime;
  evidence_ref: QualityId;
  notes_ref: QualityId;
}
export interface AcceptanceDefinition {
  name: QualityText;
  use_case_id: QualityId;
  readiness_revision_id: QualityId;
  approved_scope_ref: QualityId;
  approved_scope_version: QualityVersion;
  task_set_version: QualityId;
  independent_dataset_version: QualityId;
  configuration_manifest_id: QualityId;
  target_environment_id: QualityId;
  purpose_approval_ref: QualityId;
  receiver_role_refs: [QualityId, ...QualityId[]];
  responsible_employee_id: QualityId;
  procurement_scope_ref: QualityOptionalId;
}
export interface AcceptanceCreateInput {
  definition: AcceptanceDefinition;
}
export interface AcceptancePatchInput {
  definition: AcceptanceDefinition;
}
export interface VerificationStartInput {
  version: QualityVersion;
  revision: QualityVersion;
  source_ref: QualityId;
  reason: QualityText;
}
export interface HandoverCreateInput {
  definition: HandoverDefinition;
}
export interface HandoverPatchInput {
  definition: HandoverDefinition;
}
export interface EvaluationPage {
  items: EvaluationView[];
  next_cursor: QualityOptionalRef;
}
export interface AcceptancePage {
  items: AcceptanceView[];
  next_cursor: QualityOptionalRef;
}
export interface HandoverPage {
  items: HandoverView[];
  next_cursor: QualityOptionalRef;
}
export interface EvaluationSamplePage {
  items: EvaluationSampleResult[];
  next_cursor: QualityOptionalRef;
  original_denominator: QualityVersion;
  result_snapshot_ref: QualityId;
}
export interface EvaluationAnnotationPage {
  items: EvaluationAnnotation[];
  next_cursor: QualityOptionalRef;
}
export interface VerificationItemPage {
  items: VerificationItemView[];
  next_cursor: QualityOptionalRef;
  scope_snapshot_ref: QualityId;
  original_denominator: QualityVersion;
}
export interface VerificationDecisionPage {
  items: VerificationDecision[];
  next_cursor: QualityOptionalRef;
}
export interface VerificationReceiptPage {
  items: VerificationReceipt[];
  next_cursor: QualityOptionalRef;
}
export interface EvaluationComparisonPage {
  project_id: QualityId;
  baseline_evaluation_id: QualityId;
  candidate_evaluation_id: QualityId;
  baseline_denominator: QualityVersion;
  candidate_denominator: QualityVersion;
  items: EvaluationComparisonItem[];
  next_cursor: QualityOptionalRef;
}
