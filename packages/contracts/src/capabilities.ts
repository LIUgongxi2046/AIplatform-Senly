export type ToolStatus = "Draft" | "Verified" | "Enabled" | "Disabled";
export type ModelStatus =
  | "Draft"
  | "Verified"
  | "Enabled"
  | "Retiring"
  | "Disabled";
export type VerificationState =
  | "NOT_RUN"
  | "Pending"
  | "Passed"
  | "Failed"
  | "Unknown";
export type GrantStatus =
  | "Draft"
  | "Pending"
  | "Approved"
  | "Rejected"
  | "Revoked"
  | "Expired"
  | "Superseded";
export type GrantResourceKind = "API" | "TOOL" | "MODEL";
export type CapabilityRefs = string[];
export type CapabilityIds = string[];
export type CapabilityName = string;
export type CapabilityReason = string;
export type ToolConfiguration = {
  identifier: string;
  protocol: "REST" | "MCP";
  api_id: string | null;
  mcp_service_ref: string | null;
  operation_id: string;
  endpoint_ref: string;
  credential_ref: string | null;
  auth_policy_ref: string;
  input_schema_ref: string;
  output_schema_ref: string;
  result_schema_ref: string;
  side_effect: "READ" | "PLATFORM_WRITE" | "EXTERNAL_WRITE";
  timeout_ms: number;
  scope_ref: string;
  approval_policy_ref: string | null;
  idempotency_policy_ref: string | null;
  business_key_schema_ref: string | null;
  result_query_ref: string | null;
  postcondition_ref: string;
  service_objective_ref: string;
  cost_policy_ref: string;
};
export type ToolView = {
  environment_id: string;
  organization_id: string;
  tool_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  name: CapabilityName;
  owner_id: string;
  revision: string;
  definition: ToolConfiguration;
  status: ToolStatus;
  verification_state: VerificationState;
  verification_ref: string | null;
  verification_revision: string | null;
  active_configuration: ToolActiveConfiguration | null;
  last_access_request_ref: string | null;
  impact_snapshot_ref: string | null;
};
export type ModelView = {
  environment_id: string;
  organization_id: string;
  model_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  name: CapabilityName;
  owner_id: string;
  revision: string;
  definition: ModelConfiguration;
  status: ModelStatus;
  verification_state: VerificationState;
  verification_ref: string | null;
  verification_revision: string | null;
  active_configuration: ModelActiveConfiguration | null;
  exit_plan: ModelExitPlan | null;
  last_access_request_ref: string | null;
  impact_snapshot_ref: string | null;
};
export type GrantRequestDefinition = {
  resource_kind: GrantResourceKind;
  resource_id: string;
  resource_revision: string;
  consumer: GrantConsumer;
  scope_ref: string;
  actions: Actions;
  purpose: string;
  budget_scope_id: string | null;
  quota_policy_ref: string;
  valid_from: string;
  expires_at: string;
  policy_ref: string;
  replaces_grant_id: string | null;
  reason: CapabilityReason;
};
export type Actions = [string, ...string[]];
export type AccessGrantView = {
  environment_id: string;
  organization_id: string;
  grant_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  definition: AccessGrantRequestInput;
  requested_by: string;
  requested_at: string | null;
  request_ref: string;
  status: GrantStatus;
  enforcement_state: "ENABLED" | "DISABLED";
  verification_state: VerificationState;
  verification_ref: string | null;
  effective: boolean;
  decision_ref: string | null;
  decided_by: string | null;
  decided_at: string | null;
  approved_scope_ref: string | null;
  approved_expires_at: string | null;
  policy_version: string | null;
  revocation_ref: string | null;
  revoked_by: string | null;
  revoked_at: string | null;
  superseded_by: string | null;
};
export type ModelAccessView = {
  environment_id: string;
  organization_id: string;
  grant_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  definition: ModelAccessRequestInput;
  requested_by: string;
  requested_at: string | null;
  request_ref: string;
  status: GrantStatus;
  enforcement_state: "ENABLED" | "DISABLED";
  verification_state: VerificationState;
  verification_ref: string | null;
  effective: boolean;
  decision_ref: string | null;
  decided_by: string | null;
  decided_at: string | null;
  approved_scope_ref: string | null;
  approved_expires_at: string | null;
  policy_version: string | null;
  revocation_ref: string | null;
  revoked_by: string | null;
  revoked_at: string | null;
  superseded_by: string | null;
};
export type CapabilityVerificationCheck = {
  check_id: string;
  required: boolean;
  status:
    | "Pending"
    | "Passed"
    | "Failed"
    | "NOT_RUN"
    | "Unknown"
    | "NOT_APPLICABLE";
  checked_at: string | null;
  evidence_refs: CapabilityRefs;
  reason_ref: string | null;
  error: CapabilityError | null;
};
export type McpCapabilityDescriptor = {
  kind: "TOOL" | "RESOURCE" | "PROMPT";
  name: string;
  description_ref: string | null;
  input_schema_ref: string | null;
  output_schema_ref: string | null;
  resource_uri: string | null;
  content_ref: string | null;
  registration_ref: string | null;
};

export interface CapabilityError {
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
}

export interface ModelCapability {
  name: string;
  input_schema_ref: string;
  output_schema_ref: string;
  limits_ref: string;
}

export interface ModelConfiguration {
  provider: string;
  model_version: string;
  endpoint_ref: string;
  region: string;
  credential_ref: string;
  auth_policy_ref: string;
  capabilities: [ModelCapability, ...ModelCapability[]];
  input_limits_ref: string;
  output_limits_ref: string;
  usage_schema_ref: string;
  usage_mapping_ref: string;
  pricing_version: string;
  native_unit: string;
  data_policy_ref: string;
  retention_policy_id: string;
  service_objective_ref: string;
  timeout_ms: number;
}

export interface ToolActiveConfiguration {
  revision: string;
  definition: ToolConfiguration;
  verification_ref: string;
  policy_version: string;
  activated_at: string;
  activated_by: string;
}

export interface ModelActiveConfiguration {
  revision: string;
  definition: ModelConfiguration;
  verification_ref: string;
  policy_version: string;
  activated_at: string;
  activated_by: string;
}

export interface ModelExitPlan {
  effective_at: string;
  existing_run_set_ref: string;
  continuation_policy_ref: string;
  owner_id: string;
  decision_ref: string;
}

export interface ToolCreateInput {
  name: CapabilityName;
  owner_id: string;
  definition: ToolConfiguration;
}

export interface ToolPatchInput {
  name?: CapabilityName;
  owner_id?: string;
  definition?: ToolConfiguration;
}

export interface ModelCreateInput {
  name: CapabilityName;
  owner_id: string;
  definition: ModelConfiguration;
}

export interface ModelPatchInput {
  name?: CapabilityName;
  owner_id?: string;
  definition?: ModelConfiguration;
}

export interface ToolVerificationInput {
  revision: string;
  profile_ref: string;
  input_ref: string;
  scope_ref: string;
  budget_scope_id: string | null;
}

export interface ModelVerificationInput {
  revision: string;
  profile_ref: string;
  input_ref: string;
  scope_ref: string;
  budget_scope_id: string;
}

export interface CapabilityEnableInput {
  revision: string;
  verification_ref: string;
  scope_ref: string;
  policy_ref: string;
  reason: CapabilityReason;
}

export interface ToolDisableInput {
  revision: string;
  scope_ref: string;
  policy_ref: string;
  impact_snapshot_ref: string;
  reason: CapabilityReason;
}

export interface ModelDisableInput {
  revision: string;
  mode: "NORMAL_EXIT" | "EMERGENCY";
  scope_ref: string;
  policy_ref: string;
  impact_snapshot_ref: string;
  effective_at: string | null;
  existing_run_set_ref: string | null;
  continuation_policy_ref: string | null;
  owner_id: string;
  reason: CapabilityReason;
}

export interface GrantConsumer {
  kind: "PROJECT" | "TEAM" | "APPLICATION" | "SERVICE";
  consumer_id: string;
}

export interface AccessGrantRequestInput {
  resource_kind: "API" | "TOOL";
  resource_id: string;
  resource_revision: string;
  consumer: GrantConsumer;
  scope_ref: string;
  actions: Actions;
  purpose: string;
  budget_scope_id: string | null;
  quota_policy_ref: string;
  valid_from: string;
  expires_at: string;
  policy_ref: string;
  replaces_grant_id: string | null;
  reason: CapabilityReason;
}

export interface ModelAccessRequestInput {
  resource_kind: "MODEL";
  resource_id: string;
  resource_revision: string;
  consumer: GrantConsumer;
  scope_ref: string;
  actions: Actions;
  purpose: string;
  budget_scope_id: string;
  quota_policy_ref: string;
  valid_from: string;
  expires_at: string;
  policy_ref: string;
  replaces_grant_id: string | null;
  reason: CapabilityReason;
}

export interface GrantRecord {
  environment_id: string;
  organization_id: string;
  grant_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  definition: GrantRequestDefinition;
  requested_by: string;
  requested_at: string | null;
  request_ref: string;
  status: GrantStatus;
  enforcement_state: "ENABLED" | "DISABLED";
  verification_state: VerificationState;
  verification_ref: string | null;
  effective: boolean;
  decision_ref: string | null;
  decided_by: string | null;
  decided_at: string | null;
  approved_scope_ref: string | null;
  approved_expires_at: string | null;
  policy_version: string | null;
  revocation_ref: string | null;
  revoked_by: string | null;
  revoked_at: string | null;
  superseded_by: string | null;
}

export interface GrantVerificationInput {
  grant_id: string;
  request_version: string;
  profile_ref: string;
  scope_ref: string;
}

export interface GrantEnableInput {
  grant_id: string;
  request_version: string;
  verification_ref: string;
  scope_ref: string;
  policy_ref: string;
  reason: CapabilityReason;
}

export interface GrantStateInput {
  grant_id: string;
  request_version: string;
  scope_ref: string;
  policy_ref: string;
  reason: CapabilityReason;
}

export interface GrantDecisionInput {
  grant_id: string;
  request_version: string;
  resource_revision: string;
  decision: "APPROVE" | "REJECT";
  scope_ref: string | null;
  expires_at: string | null;
  reason: CapabilityReason;
  evidence_refs: [string, ...string[]];
}

export interface CapabilityVerificationResult {
  environment_id: string;
  organization_id: string;
  verification_id: string;
  resource_kind: "TOOL" | "MODEL" | "ACCESS_GRANT" | "MODEL_ACCESS";
  resource_id: string;
  revision: string;
  profile_ref: string;
  run_id: string;
  call_ids: CapabilityIds;
  status: VerificationState;
  checks: CapabilityVerificationCheck[];
  result_ref: string;
  error: CapabilityError | null;
}

export interface McpDiscoveryResult {
  environment_id: string;
  organization_id: string;
  service_ref: string;
  protocol_version: string;
  transport: "STREAMABLE_HTTP" | "STDIO";
  capabilities: McpCapabilityDescriptor[];
  result_ref: string;
}

export interface ToolPage {
  items: ToolView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ModelPage {
  items: ModelView[];
  next_cursor: string | null;
  as_of: string;
}

export interface AccessGrantPage {
  items: AccessGrantView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ModelAccessPage {
  items: ModelAccessView[];
  next_cursor: string | null;
  as_of: string;
}
