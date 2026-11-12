export type ValueId = string;
export type ValueOptionalId = string | null;
export type ValueText = string;
export type ValueTime = string;
export type ValueVersion = string;
export type ValueCount = string | null;
export type ValueEvidence = [string, ...string[]];
export type AdoptionView = ValueMetadata & {
  definition: AdoptionCohortDefinition;
  summary: AdoptionSummary;
  verification_ref: ValueOptionalId;
  business_confirmation_ref: ValueOptionalId;
  [k: string]: unknown;
};
export type ValueRecordDefinition = {
  task_cohort_id: ValueId;
  scope_ref: ValueId;
  start_at: ValueTime;
  end_at: ValueTime;
  measurement_policy_ref: ValueId;
  baseline_ref: ValueOptionalId;
  comparison_ref: ValueOptionalId;
  full_time_ref: ValueOptionalId;
  cost_ref: ValueOptionalId;
  cash_benefit_ref: ValueOptionalId;
  released_hours_ref: ValueOptionalId;
  working_capital_ref: ValueOptionalId;
  incremental_revenue_ref: ValueOptionalId;
  profit_contribution_ref: ValueOptionalId;
  allocation_policy_ref: ValueId;
  attribution_limits: ValueText;
  measurement_kind: "ACTUAL" | "ESTIMATE";
  assumptions_ref: ValueOptionalId;
};
export type ValueRecordView = ValueMetadata & {
  definition: ValueRecordDefinition;
  calculation_state:
    | "INSUFFICIENT_EVIDENCE"
    | "OBSERVED"
    | "CONFIRMED"
    | "REJECTED";
  calculation_result_ref: ValueOptionalId;
  verification_ref: ValueOptionalId;
  finance_decision_ref: ValueOptionalId;
  confirmed_by: ValueOptionalId;
  confirmed_at: string | null;
  [k: string]: unknown;
};
export type SupportItemView = ValueMetadata & {
  definition: SupportDefinition;
  requester_id: ValueId;
  owner_id: ValueOptionalId;
  state:
    | "Open"
    | "Assigned"
    | "Resolved"
    | "VerificationFailed"
    | "Verified"
    | "Closed";
  resolution_ref: ValueOptionalId;
  asset_version_ref: ValueOptionalId;
  support_effort_ref: ValueOptionalId;
  notification_ref: ValueOptionalId;
  verification_ref: ValueOptionalId;
  confirmation_ref: ValueOptionalId;
  confirmed_by: ValueOptionalId;
  [k: string]: unknown;
};
export interface ValueMetadata {
  environment_id: ValueId;
  organization_id: ValueId;
  resource_id: ValueId;
  version: ValueVersion;
  created_by: ValueId;
  created_at: ValueTime;
  [k: string]: unknown;
}
export interface AdoptionCohortDefinition {
  name: ValueText;
  scope_ref: ValueId;
  use_case_id: ValueOptionalId;
  start_at: ValueTime;
  end_at: ValueTime;
  task_set_snapshot_ref: ValueId;
  eligibility_rule_version: ValueId;
  baseline_ref: ValueOptionalId;
  comparison_ref: ValueOptionalId;
  measurement_policy_ref: ValueId;
}
export type AdoptionTaskInput = {
  expected_version: ValueVersion;
  business_key: ValueText;
  source_task_ref: ValueText;
  run_id: ValueOptionalId;
  eligible: boolean;
  entered_ai: boolean;
  adoption:
    | "UNUSED"
    | "ORIGINAL"
    | "MODIFIED"
    | "ABANDONED"
    | "REFUSED"
    | "ASSISTED";
  business_complete: boolean;
  quality_accepted: boolean;
  reason: ValueText;
  evidence_refs: ValueEvidence;
  occurred_at: ValueTime;
  supersedes_record_id: ValueOptionalId;
};
export interface AdoptionTaskRecord {
  record_id: ValueId;
  task_cohort_id: ValueId;
  recorded_by: ValueId;
  recorded_at: ValueTime;
  observation: AdoptionTaskInput;
}
export interface AdoptionTaskPage {
  items: AdoptionTaskRecord[];
  next_cursor: string | null;
  as_of: ValueTime;
}
export interface ValueCheckInput {
  expected_version: ValueVersion;
  snapshot_ref: ValueId;
  decision: "CONFIRM" | "NEED_EVIDENCE" | "REJECT";
  reason: ValueText;
  evidence_refs: ValueEvidence;
}
export interface AdoptionSummary {
  task_set_snapshot_ref: ValueId;
  all_tasks: ValueCount;
  eligible: ValueCount;
  entered_ai: ValueCount;
  adopted_original: ValueCount;
  adopted_modified: ValueCount;
  adopted_completed: ValueCount;
  completed: ValueCount;
  quality_accepted: ValueCount;
  unused: ValueCount;
  abandoned: ValueCount;
  refused: ValueCount;
  assisted: ValueCount;
  cancelled: ValueCount;
  failed: ValueCount;
  waiting: ValueCount;
  timed_out: ValueCount;
  unknown: ValueCount;
  metric_result_ref: ValueOptionalId;
}
export interface ValueRecordInput {
  expected_version: ValueVersion;
  definition: ValueRecordDefinition;
  evidence_refs: ValueEvidence;
}
export interface SupportDefinition {
  category:
    | "CONTENT"
    | "DATA"
    | "RULE"
    | "INTERFACE"
    | "PERMISSION"
    | "PRODUCT"
    | "DEVICE"
    | "VOICE"
    | "USAGE"
    | "TRAINING";
  description: ValueText;
  scope_ref: ValueId;
  run_id: ValueOptionalId;
  device_id: ValueOptionalId;
  task_cohort_id: ValueOptionalId;
  evidence_permission_ref: ValueOptionalId;
  contact_ref: ValueId;
}
export interface SupportRecordInput {
  expected_version: ValueVersion;
  owner_id: ValueId;
  asset_version_ref: ValueId;
  resolution_ref: ValueId;
  support_effort_ref: ValueId;
  notification_ref: ValueId;
  evidence_refs: ValueEvidence;
}
export interface SupportVerifyInput {
  expected_version: ValueVersion;
  run_id: ValueId;
  independent_operation_ref: ValueId;
  business_receipt_ref: ValueOptionalId;
  decision: "PASSED" | "FAILED" | "NEED_EVIDENCE";
  evidence_refs: ValueEvidence;
}
export interface AdoptionPage {
  items: AdoptionView[];
  next_cursor: string | null;
  as_of: ValueTime;
}
export interface ValueRecordPage {
  items: ValueRecordView[];
  next_cursor: string | null;
  as_of: ValueTime;
}
export interface SupportItemPage {
  items: SupportItemView[];
  next_cursor: string | null;
  as_of: ValueTime;
}
