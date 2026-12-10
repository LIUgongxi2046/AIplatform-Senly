// 依据core.schema.json及已登记依赖生成预览，通过文件编辑工具维护。
export type WaitDecision =
  | { kind: "APPROVE" | "REJECT" }
  | { kind: "ANSWER"; answer: unknown };
export type NativeUsageEntry = {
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
export type UsageItem = {
  call_id: string;
  initiator_id: string;
  run_id: string;
  step_id: string;
  native_usage: NativeUsageEntry[];
  native_usage_ref: string | null;
  actual_amount: string | null;
  currency: string;
  pricing_version: string;
  usage_state: "Pending" | "Known" | "Unknown" | "Reconciled";
  created_at: string;
};
export interface PrincipalView {
  principal_id: string;
  kind: "EMPLOYEE" | "SERVICE";
  display_name: string;
  status: string;
}
export interface MembershipView {
  organization_id: string;
  organization_name?: string | null;
  valid_from: string;
  valid_until: string | null;
  membership_id?: string | null;
  position_id?: string | null;
  role_ids?: string[] | null;
}
export interface CapabilityView {
  environment_id: string;
  organization_id: string;
  resource_id: string;
  action: string;
  purpose: string;
}
export interface SessionView {
  principal: PrincipalView;
  memberships: MembershipView[];
  capabilities: CapabilityView[];
  policy_version: string;
  current_scope?: SessionScope | null;
}
export interface SessionScope {
  scope_id: string;
  scope_version: string;
  environment_id: string;
  organization_id: string;
  membership_id: string;
  position_id: string;
  purpose: string;
  policy_version: string;
  selected_at: string;
  expires_at: string;
}
export interface SessionScopeSelectionInput {
  environment_id: string;
  organization_id: string;
  membership_id: string;
  position_id: string;
  purpose: string;
  policy_version: string;
  expected_scope_version: string | null;
}
export interface WaitDecisionInput {
  decision: WaitDecision;
  parameter_hash: string;
  expected_version: string;
  evidence_refs: string[];
}
export interface WaitDecisionResult {
  decision_id: string;
  version: string;
}
export interface KnowledgeQueryInput {
  query: string;
  resource_ids: string[];
  profile_id: string;
  run_id: string;
  step_id: string;
}
export interface ReferenceResult {
  reference: {
    environment_id: string;
    organization_id: string;
    reference_id: string;
    doc_id: string;
    doc_version: string;
    chunk_id: string;
    source_ref: string;
    section_path: string[];
    locator:
      | { kind: "text"; text_start: number; text_end: number }
      | { kind: "pdf"; page: number; bbox: [number, number, number, number] };
    content_hash: string;
    acl_version: string;
    excerpt: string;
    retrieved_at: string;
    score: number | null;
  };
  source_access_ref: string;
}
export interface ControlledResult {
  result_ref: string;
  schema_id: string;
  schema_version: string;
  content: unknown;
}
export interface CreateUploadInput {
  name: string;
  media_type: string;
  size: string;
  checksum: string;
  purpose: string;
}
export interface CreateUploadResult {
  upload_id: string;
  write_url: string;
  expires_at: string;
}
export interface CompleteUploadInput {
  checksum: string;
}
export interface CompleteUploadResult {
  document_id: string;
  version: string;
  job_id: string;
}
export interface ExecuteActionRequest {
  expected_version: string;
  parameter_hash: string;
}
export interface DependencyVersion {
  resource_id: string;
  version: string;
}
export interface PublishReleaseInput {
  application_id: string;
  revision: string;
  evaluation_id: string;
  dependency_versions: [DependencyVersion, ...DependencyVersion[]];
}
export interface PublishReleaseResult {
  manifest_id: string;
}
export interface StartEvaluationInput {
  manifest_id: string;
  dataset_version: string;
  evaluator_version: string;
}
export interface StartEvaluationResult {
  evaluation_id: string;
  run_id: string;
}
export interface CreateContextGrantInput {
  device_session_id: string;
  types: [string, ...string[]];
  targets: [string, ...string[]];
  purpose: string;
  expires_at: string;
}
export interface CreateContextGrantResult {
  grant_id: string;
  version: string;
}
export interface StopDeviceActionInput {
  expected_version: string;
  reason: string;
}
export interface StopDeviceActionResult {
  stop_request_id: string;
  cloud_delivery_state: "Pending" | "Delivered" | "Failed";
  local_input_stopped: boolean | null;
}
export interface UsagePage {
  items: UsageItem[];
  next_cursor: string | null;
  as_of: string;
}
