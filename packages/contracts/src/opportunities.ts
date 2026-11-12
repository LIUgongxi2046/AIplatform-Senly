export type PlanningReason = string;
export type PlanningStatus = string;
export type PlanningRefs = string[];
export type Hypothesis = string;
export type ScoreDimension = {
  rating: number | null;
  state: "Known" | "Unknown";
  evidence_refs: PlanningRefs;
  reason: string | null;
};
export type DiagnosticFinding = {
  state: "Known" | "Unknown";
  finding: string | null;
  evidence_refs: PlanningRefs;
};
export type ReadinessCheckKind =
  | "ACCOUNT_ENVIRONMENT"
  | "DATA_LICENSE"
  | "INTERFACE"
  | "BUSINESS_BASELINE"
  | "REAL_SAMPLES"
  | "ACCEPTANCE_THRESHOLDS"
  | "SUPPORT_PERSONNEL"
  | "BUSINESS_RECEIVER"
  | "COMMITTED_RESOURCES";
export type ReadinessDecision =
  | "PENDING_EVIDENCE"
  | "PENDING_REVIEW"
  | "APPROVED"
  | "REJECTED";
export type ReadinessCheckResult = {
  kind: ReadinessCheckKind;
  status: "MISSING" | "VERIFYING" | "SATISFIED" | "FAILED" | "STALE";
  evidence_refs: PlanningRefs;
  owner_id: string | null;
  checked_at: string | null;
  expires_at: string | null;
  reason: PlanningReason;
};
export type ReadinessCheckInputs =
  | []
  | [ReadinessCheckInput]
  | [ReadinessCheckInput, ReadinessCheckInput]
  | [ReadinessCheckInput, ReadinessCheckInput, ReadinessCheckInput]
  | [
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
    ]
  | [
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
    ]
  | [
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
    ]
  | [
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
    ]
  | [
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
    ]
  | [
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
      ReadinessCheckInput,
    ];
export type OpportunityView = {
  environment_id: string;
  organization_id: string;
  opportunity_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  domain: string;
  source_ref: string;
  title: string;
  owner_id: string;
  scope_ref: string;
  status: PlanningStatus;
  definition: OpportunityDefinition;
  weighted_score: string | null;
  score_state: "Known" | "Unknown";
  readiness_ref: string | null;
  value_record_ref: string | null;
  decision_ref: string | null;
  next_receiver_id: string | null;
  exit_request_ref: string | null;
};
export type ReadinessView = {
  environment_id: string;
  organization_id: string;
  readiness_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  use_case_id: string;
  revision: string;
  owner_id: string;
  scope_ref: string;
  evidence_ref: string;
  checks: [
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
    ReadinessCheckResult,
  ];
  decision: ReadinessDecision;
  decision_ref: string | null;
  effective: boolean;
  exit_request_ref: string | null;
};

export interface OpportunityScores {
  value: ScoreDimension;
  frequency_coverage: ScoreDimension;
  data_readiness: ScoreDimension;
  feasibility: ScoreDimension;
  reusability: ScoreDimension;
  measurability: ScoreDimension;
}

export interface OpportunityDefinition {
  problem: PlanningReason;
  hypotheses: [Hypothesis, ...Hypothesis[]];
  process_ref: string | null;
  baseline_ref: string | null;
  interview_refs: string[];
  expected_result: PlanningReason;
  success_criteria_ref: string | null;
  scores: OpportunityScores | null;
}

export interface FiveElements {
  user_type: string | null;
  interface: string | null;
  decision: string | null;
  decision_inputs: [string, ...string[]] | null;
  action: string | null;
}

export interface UseCaseDiagnosis {
  personnel: DiagnosticFinding;
  collaboration: DiagnosticFinding;
  technology: DiagnosticFinding;
}

export interface UseCaseDefinition {
  five_elements: FiveElements;
  trigger: PlanningReason;
  process_ref: string | null;
  exception_rules_ref: string | null;
  final_receiver_id: string | null;
  business_completion_ref: string | null;
  diagnosis: UseCaseDiagnosis | null;
  baseline_ref: string | null;
  sample_dataset_ref: string | null;
  acceptance_scope_ref: string | null;
  responsibility_ref: string | null;
  resource_plan_ref: string | null;
}

export interface ReadinessCheckInput {
  kind: ReadinessCheckKind;
  evidence_refs: PlanningRefs;
  owner_id: string | null;
}

export interface UseCaseView {
  environment_id: string;
  organization_id: string;
  use_case_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  opportunity_id: string;
  title: string;
  owner_id: string;
  scope_ref: string;
  status: PlanningStatus;
  definition: UseCaseDefinition;
  readiness_ref: string | null;
  decision_ref: string | null;
  exit_request_ref: string | null;
}

export interface OpportunityCreateInput {
  domain: string;
  source_ref: string;
  title: string;
  owner_id: string;
  scope_ref: string;
  definition: OpportunityDefinition;
}

export interface OpportunityPatchInput {
  title?: string;
  owner_id?: string;
  scope_ref?: string;
  definition?: OpportunityDefinition;
}

export interface UseCaseCreateInput {
  opportunity_id: string;
  title: string;
  owner_id: string;
  scope_ref: string;
  definition: UseCaseDefinition;
}

export interface UseCasePatchInput {
  title?: string;
  owner_id?: string;
  scope_ref?: string;
  definition?: UseCaseDefinition;
}

export interface ReadinessCreateInput {
  use_case_id: string;
  revision: string;
  owner_id: string;
  scope_ref: string;
  evidence_ref: string;
  checks: ReadinessCheckInputs;
}

export interface ReadinessPatchInput {
  owner_id?: string;
  scope_ref?: string;
  evidence_ref?: string;
  checks?: ReadinessCheckInputs;
}

export interface PlanningReviewInput {
  decision: "CONTINUE" | "REQUEST_CHANGES" | "DEFER" | "REJECT";
  evidence_refs: [string, ...string[]];
  owner_id: string;
  scope_ref: string;
  reason: PlanningReason;
}

export interface PlanningApproveInput {
  readiness_ref: string;
  readiness_revision: string;
  evidence_refs: [string, ...string[]];
  owner_id: string;
  scope_ref: string;
  reason: PlanningReason;
}

export interface PlanningExitInput {
  effective_at: string;
  open_items_snapshot_ref: string;
  handoff_refs: string[];
  readiness_ref: string | null;
  value_record_ref: string | null;
  evidence_refs: [string, ...string[]];
  owner_id: string;
  scope_ref: string;
  reason: PlanningReason;
}

export interface OpportunityPage {
  items: OpportunityView[];
  next_cursor: string | null;
  as_of: string;
}

export interface UseCasePage {
  items: UseCaseView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ReadinessPage {
  items: ReadinessView[];
  next_cursor: string | null;
  as_of: string;
}
