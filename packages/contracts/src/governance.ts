export type GovernanceId = string;
export type GovernanceOptionalId = string | null;
export type GovernanceText = string;
export type GovernanceTime = string;
export type GovernanceOptionalTime = string | null;
export type GovernanceVersion = string;
export type GovernanceEvidence = [string, ...string[]];
export type AuditEventView = GovernanceMetadata & {
  event_id: GovernanceId;
  event_type: GovernanceText;
  run_id: GovernanceOptionalId;
  step_id: GovernanceOptionalId;
  trace_id: string | null;
  span_id: string | null;
  parent_span_id: string | null;
  actor_id: GovernanceId;
  occurred_at: GovernanceTime;
  sequence: GovernanceVersion;
  object_ref: GovernanceText;
  object_version: GovernanceVersion;
  outcome: "Accepted" | "Succeeded" | "Rejected" | "Failed" | "Unknown";
  evidence_refs: string[];
  retention_policy_id: GovernanceId;
  correction_of: GovernanceOptionalId;
  correction_reason: string | null;
  integrity_state: "Pending" | "Complete" | "Gap";
  [k: string]: unknown;
};
export type IncidentState =
  | "Open"
  | "Acknowledged"
  | "Investigating"
  | "Recovered"
  | "Resolved";
export type IncidentView = GovernanceMetadata & {
  state: IncidentState;
  category: GovernanceText;
  severity: "INFO" | "WARNING" | "ERROR" | "CRITICAL";
  run_id: GovernanceOptionalId;
  step_id: GovernanceOptionalId;
  scope_ref: GovernanceId;
  condition_version: GovernanceId;
  owner_id: GovernanceId;
  response_deadline: GovernanceTime;
  escalation_policy_ref: GovernanceId;
  acknowledged_by: GovernanceOptionalId;
  acknowledged_at: GovernanceOptionalTime;
  recovered_at: GovernanceOptionalTime;
  resolved_by: GovernanceOptionalId;
  resolved_at: GovernanceOptionalTime;
  recovery_evidence_refs: string[];
  verification_ref: GovernanceOptionalId;
  unresolved_item_refs: GovernanceId[];
  [k: string]: unknown;
};
export type UsageCorrectionState =
  | "Pending"
  | "Verified"
  | "Rejected"
  | "Unknown";
export type Items = {
  source_field: string;
  native_unit: string;
  quantity: string | null;
  state: "Known" | "Unknown" | "NotApplicable";
  category?:
    | (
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
        | "OTHER"
      )
    | null;
  accounting_role?:
    | ("TOTAL" | "SUBSET" | "INDEPENDENT" | "UNKNOWN" | "NOT_APPLICABLE")
    | null;
  included_in?: string[] | null;
  reason?: string | null;
  evidence_ref?: string | null;
};
export type UsageCorrectionView = GovernanceMetadata & {
  call_id: GovernanceId;
  correction_version: GovernanceVersion;
  previous_correction_id: GovernanceOptionalId;
  reason: GovernanceText;
  evidence_refs: GovernanceEvidence;
  bill_ref: GovernanceId;
  original_usage_ref: GovernanceText;
  pricing_version: GovernanceId;
  corrected_usage: Items[];
  corrected_amount: string | null;
  currency: string;
  state: UsageCorrectionState;
  reviewed_by: GovernanceOptionalId;
  reviewed_at: GovernanceOptionalTime;
  review_ref: GovernanceOptionalId;
  [k: string]: unknown;
};
export interface GovernanceMetadata {
  environment_id: GovernanceId;
  organization_id: GovernanceId;
  resource_id: GovernanceId;
  version: GovernanceVersion;
  created_by: GovernanceId;
  created_at: GovernanceTime;
  [k: string]: unknown;
}
export interface AuditCorrectionInput {
  expected_version: GovernanceVersion;
  reason: GovernanceText;
  evidence_refs: GovernanceEvidence;
  corrected_result_ref: GovernanceText;
  policy_ref: GovernanceId;
}
export interface AuditExportInput {
  expected_version: GovernanceVersion;
  scope_ref: GovernanceId;
  purpose: GovernanceText;
  field_policy_ref: GovernanceId;
  retention_policy_id: GovernanceId;
}
export interface AuditPage {
  items: AuditEventView[];
  next_cursor: string | null;
  as_of: GovernanceTime;
}
export interface IncidentAcknowledgeInput {
  expected_version: GovernanceVersion;
  reason: GovernanceText;
  response_plan_ref: GovernanceId;
}
export interface IncidentResolveInput {
  expected_version: GovernanceVersion;
  reason: GovernanceText;
  recovery_evidence_refs: GovernanceEvidence;
  verification_ref: GovernanceId;
  unresolved_items_snapshot_ref: GovernanceId;
}
export interface IncidentPage {
  items: IncidentView[];
  next_cursor: string | null;
  as_of: GovernanceTime;
}
export interface GovernanceExportResult {
  export_id: GovernanceId;
  run_id: GovernanceId;
  job_id: GovernanceId;
  scope_snapshot_ref: GovernanceId;
  state: "Pending" | "Ready" | "Failed" | "Unknown";
  result_ref: string | null;
  checksum: string | null;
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
}
export interface UsageCorrectionReviewInput {
  expected_version: GovernanceVersion;
  decision: "VERIFY" | "REJECT" | "NEED_EVIDENCE";
  reason: GovernanceText;
  evidence_refs: GovernanceEvidence;
}
export interface UsageCorrectionInput {
  expected_version: GovernanceVersion;
  call_id: GovernanceId;
  correction_version: GovernanceVersion;
  reason: GovernanceText;
  evidence_refs: GovernanceEvidence;
  bill_ref: GovernanceId;
  pricing_version: GovernanceId;
  corrected_usage: Items[];
  corrected_amount: string | null;
  currency: string;
}
export interface UsageCorrectionPage {
  items: UsageCorrectionView[];
  next_cursor: string | null;
  as_of: GovernanceTime;
}
