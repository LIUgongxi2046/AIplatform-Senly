export type MeteringId = string;
export type MeteringOptionalId = string | null;
export type MeteringTime = string;
export type MeteringOptionalTime = string | null;
export type MeteringVersion = string;
export type MeteringAmount = string;
export type MeteringOptionalAmount = string | null;
export type MeteringCurrency = string;
export type MeteringText = string;
export type MeteringOptionalText = string | null;
export type MeteringEvidence = [MeteringId, ...MeteringId[]];
export type BudgetScopeKind =
  | "ENVIRONMENT"
  | "ORGANIZATION"
  | "DEPARTMENT"
  | "COST_CENTER"
  | "EMPLOYEE"
  | "SERVICE"
  | "APPLICATION"
  | "RUN"
  | "CALL_CLASS";
export type BudgetScopeState = "Draft" | "Active" | "Disabled" | "Expired";
export type BudgetScopeView = MeteringMetadata & {
  scope_id: MeteringId;
  parent_scope_id: MeteringOptionalId;
  scope_kind: BudgetScopeKind;
  subject_ref: MeteringId;
  currency: MeteringCurrency;
  limit_amount: MeteringOptionalAmount;
  confirmed_amount: MeteringAmount;
  reserved_amount: MeteringAmount;
  state: BudgetScopeState;
  valid_from: MeteringTime;
  valid_until: MeteringTime;
  approval_ref: MeteringOptionalId;
  approved_by: MeteringOptionalId;
  approved_at: MeteringOptionalTime;
  latest_adjustment_ref: MeteringId;
  [k: string]: unknown;
};
export type BudgetAdjustmentState =
  | "Pending"
  | "Approved"
  | "Rejected"
  | "Superseded";
export type BudgetAdjustmentView = MeteringMetadata & {
  adjustment_id: MeteringId;
  scope_id: MeteringId;
  expected_scope_version: MeteringVersion;
  requested_limit_amount: MeteringAmount;
  currency: MeteringCurrency;
  valid_from: MeteringTime;
  valid_until: MeteringTime;
  reason: MeteringText;
  evidence_refs: MeteringEvidence;
  state: BudgetAdjustmentState;
  reviewed_by: MeteringOptionalId;
  reviewed_at: MeteringOptionalTime;
  approval_ref: MeteringOptionalId;
  review_reason: MeteringOptionalText;
  [k: string]: unknown;
};
export type MeteringUsageState = "Known" | "Unknown" | "NotApplicable";
export type MeteringUsageRole =
  | "TOTAL"
  | "SUBSET"
  | "INDEPENDENT"
  | "UNKNOWN"
  | "NOT_APPLICABLE";
export type MeteringUsageCategory =
  | "INPUT"
  | "OUTPUT"
  | "TOTAL"
  | "CACHE_READ"
  | "CACHE_WRITE"
  | "REASONING"
  | "AUDIO"
  | "IMAGE"
  | "CHARACTER"
  | "REQUEST"
  | "OTHER";
export type MeteringNativeUsageEntry = {
  source_field: MeteringText;
  native_unit: string;
  quantity: MeteringOptionalAmount;
  state: MeteringUsageState;
  category: MeteringUsageCategory;
  accounting_role: MeteringUsageRole;
  included_in: MeteringText[];
  reason: MeteringOptionalText;
  evidence_ref: MeteringOptionalText;
};
export type ModelCallSendState =
  | "Prepared"
  | "Sending"
  | "Sent"
  | "NotSent"
  | "SendUnknown";
export type ModelCallUsageState =
  | "Pending"
  | "Known"
  | "Unknown"
  | "Reconciled";
export type ModelCallAttribution = {
  initiator_type: "EMPLOYEE" | "SERVICE";
  initiator_id: MeteringId;
  executor_id: MeteringId;
  initiator_employee_id: MeteringOptionalId;
  service_principal_id: MeteringOptionalId;
  owner_org_id: MeteringId;
  department_id: MeteringOptionalId;
  responsible_employee_id: MeteringOptionalId;
  cost_center_id: MeteringOptionalId;
  organization_snapshot_ref: MeteringId;
  trigger_origin:
    | "INTERACTIVE"
    | "PERSONAL_SCHEDULE"
    | "DEPARTMENT_SCHEDULE"
    | "EVALUATION"
    | "KNOWLEDGE_IMPORT"
    | "AGENT"
    | "SYSTEM";
  schedule_id: MeteringOptionalId;
  delegation_id: MeteringOptionalId;
};
export type BudgetReservationState = "Open" | "Settled" | "Released";
export type BudgetReservationView = {
  scope_id: MeteringId;
  call_id: MeteringId;
  amount: MeteringAmount;
  currency: MeteringCurrency;
  status: BudgetReservationState;
  version: MeteringVersion;
  estimate_basis_ref: MeteringId;
  settled_amount: MeteringOptionalAmount;
  resolution_ref: MeteringOptionalId;
};
export type ModelCallView = MeteringMetadata & {
  call_id: MeteringId;
  run_id: MeteringId;
  step_id: MeteringId;
  parent_call_id: MeteringOptionalId;
  application_id: MeteringId;
  execution_manifest_id: MeteringId;
  attribution: ModelCallAttribution;
  configuration: ModelCallConfiguration;
  purpose: string;
  request_id: MeteringId;
  trace_id: string;
  span_id: string;
  provider_request_id: string | null;
  send_state: ModelCallSendState;
  usage_state: ModelCallUsageState;
  sent_at: MeteringOptionalTime;
  finished_at: MeteringOptionalTime;
  request_ref: MeteringText;
  response_ref: MeteringOptionalText;
  raw_usage_ref: MeteringOptionalText;
  usage_definition_ref: MeteringId;
  native_usage: MeteringNativeUsageEntry[];
  actual_amount: MeteringOptionalAmount;
  currency: MeteringCurrency;
  cost_source_ref: MeteringOptionalText;
  reservations: [BudgetReservationView, ...BudgetReservationView[]];
  reconciliation_ref: MeteringOptionalId;
  correction_refs: MeteringId[];
  error: null | {
    code: string;
    request_id: string;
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
  };
  [k: string]: unknown;
};
export type MeteringCostKind = "PROVIDER_USAGE" | "RESOURCE_ALLOCATION";
export type PricingRate = {
  source_field: MeteringText;
  native_unit: string;
  unit_amount: MeteringAmount;
  units_per_rate: string;
  cost_kind: MeteringCostKind;
  allocation_rule_ref: MeteringOptionalId;
};
export type PricingVersionView = MeteringMetadata & {
  pricing_version: MeteringId;
  model_id: MeteringId;
  currency: MeteringCurrency;
  rates: [PricingRate, ...PricingRate[]];
  valid_from: MeteringTime;
  valid_until: MeteringOptionalTime;
  source_ref: MeteringText;
  approval_ref: MeteringId;
  [k: string]: unknown;
};
export type BillLineState = "Matched" | "Unmatched" | "Disputed";
export type BillLineView = MeteringMetadata & {
  bill_line_id: MeteringId;
  bill_id: MeteringId;
  call_id: MeteringOptionalId;
  provider_request_id: string | null;
  pricing_version: MeteringId;
  currency: MeteringCurrency;
  amount: MeteringAmount;
  native_usage: MeteringNativeUsageEntry[];
  cost_kind: MeteringCostKind;
  allocation_rule_ref: MeteringOptionalId;
  period_start: MeteringTime;
  period_end: MeteringTime;
  source_ref: MeteringText;
  source_version: MeteringText;
  received_at: MeteringTime;
  state: BillLineState;
  [k: string]: unknown;
};
export type UsageReconciliationState =
  | "Pending"
  | "Matched"
  | "CorrectionRequired"
  | "Unknown"
  | "NotApplicable";
export type UsageReconciliationView = MeteringMetadata & {
  reconciliation_id: MeteringId;
  call_id: MeteringId;
  call_version: MeteringVersion;
  pricing_version: MeteringId;
  bill_line_refs: MeteringId[];
  original_usage_ref: MeteringOptionalText;
  assessed_usage: MeteringNativeUsageEntry[];
  assessed_amount: MeteringOptionalAmount;
  currency: MeteringCurrency;
  state: UsageReconciliationState;
  reason: MeteringText;
  evidence_refs: MeteringEvidence;
  correction_refs: MeteringId[];
  reviewed_by: MeteringOptionalId;
  reviewed_at: MeteringOptionalTime;
  review_ref: MeteringOptionalId;
  [k: string]: unknown;
};

export interface MeteringMetadata {
  schema_version: "1.0.0";
  environment_id: MeteringId;
  organization_id: MeteringId;
  version: MeteringVersion;
  created_at: MeteringTime;
  created_by: MeteringId;
  updated_at: MeteringTime;
  [k: string]: unknown;
}
export interface BudgetScopeInput {
  parent_scope_id: MeteringOptionalId;
  scope_kind: BudgetScopeKind;
  subject_ref: MeteringId;
  currency: MeteringCurrency;
  requested_limit_amount: MeteringAmount;
  valid_from: MeteringTime;
  valid_until: MeteringTime;
  reason: MeteringText;
  evidence_refs: MeteringEvidence;
}
export interface BudgetAdjustmentInput {
  expected_version: MeteringVersion;
  requested_limit_amount: MeteringAmount;
  valid_from: MeteringTime;
  valid_until: MeteringTime;
  reason: MeteringText;
  evidence_refs: MeteringEvidence;
}
export interface BudgetApprovalInput {
  expected_version: MeteringVersion;
  expected_scope_version: MeteringVersion;
  decision: "APPROVE" | "REJECT";
  reason: MeteringText;
  evidence_refs: MeteringEvidence;
}
export interface ModelCallConfiguration {
  model_id: MeteringId;
  model_revision: MeteringVersion;
  model_version: string;
  configuration_ref: MeteringId;
  pricing_version: MeteringId;
  provider: string;
  endpoint_ref: MeteringId;
  region: string;
  credential_ref: MeteringId;
  credential_version: MeteringId;
}
export interface BudgetScopePage {
  items: BudgetScopeView[];
  next_cursor: MeteringOptionalText;
  as_of: MeteringTime;
}
export interface BudgetAdjustmentPage {
  items: BudgetAdjustmentView[];
  next_cursor: MeteringOptionalText;
  as_of: MeteringTime;
}
export interface ModelCallPage {
  items: ModelCallView[];
  next_cursor: MeteringOptionalText;
  as_of: MeteringTime;
}
export interface PricingVersionPage {
  items: PricingVersionView[];
  next_cursor: MeteringOptionalText;
  as_of: MeteringTime;
}
export interface BillLinePage {
  items: BillLineView[];
  next_cursor: MeteringOptionalText;
  as_of: MeteringTime;
}
export interface UsageReconciliationPage {
  items: UsageReconciliationView[];
  next_cursor: MeteringOptionalText;
  as_of: MeteringTime;
}
