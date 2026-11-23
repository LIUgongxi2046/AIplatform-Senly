export type IdentityId = string;
export type IdentityOptionalId = string | null;
export type IdentityText = string;
export type IdentityTime = string;
export type IdentityOptionalTime = string | null;
export type IdentityVersion = string;
export type IdentityCount = string;
export type IdentityExportRequestKey = string;
export type IdentityIds = IdentityId[];
export type IdentityEvidence = [string, ...string[]];
export type OrganizationKind =
  | "GROUP"
  | "LEGAL_ENTITY"
  | "REGION"
  | "DEPARTMENT"
  | "STORE"
  | "WAREHOUSE"
  | "FRANCHISE";
export type IdentityLifecycle =
  | "Pending"
  | "Active"
  | "Disabled"
  | "Revoked"
  | "Superseded";
export type EmploymentState =
  | "Active"
  | "Probation"
  | "Departed"
  | "PendingActivation";
export type OrganizationView = IdentityMetadata & {
  definition: OrganizationDefinition;
  status: IdentityLifecycle;
  verification_ref: IdentityOptionalId;
  [k: string]: unknown;
};
export type Memberships = IdentityMembership[];
export type AllowedClientIds = [string, ...string[]];
export type IdentityMappingView = IdentityMetadata & {
  definition: IdentityMappingDefinition;
  principal_id: IdentityId;
  status: IdentityLifecycle;
  authentication_version: IdentityVersion;
  policy_version: IdentityVersion;
  tokens_valid_after: IdentityTime;
  verification_ref: IdentityOptionalId;
  superseded_by: IdentityOptionalId;
  [k: string]: unknown;
};
export type AuthorizationSubjectKind =
  | "EMPLOYEE"
  | "SERVICE"
  | "APPLICATION"
  | "TEAM"
  | "ROLE"
  | "EXTERNAL";
export type AuthorizationResourceKind =
  | "APPLICATION"
  | "MODEL"
  | "TOOL"
  | "WORKFLOW"
  | "SKILL"
  | "KNOWLEDGE"
  | "FILE"
  | "DATA_PRODUCT"
  | "BUSINESS_OBJECT"
  | "RUN"
  | "EVIDENCE"
  | "SCHEDULE"
  | "MEMORY"
  | "ARTIFACT"
  | "USAGE"
  | "DEVICE"
  | "CREDENTIAL"
  | "WORKSPACE"
  | "ORGANIZATION"
  | "API"
  | "ASSET_REVISION"
  | "SERVICE_IDENTITY";
export type Actions = [string, ...string[]];
export type AuthorizationRoleView = IdentityMetadata & {
  definition: AuthorizationRoleDefinition;
  status: IdentityLifecycle;
  decision_ref: IdentityOptionalId;
  policy_version: string | null;
  [k: string]: unknown;
};
export type ServiceIdentityView = IdentityMetadata & {
  definition: ServiceIdentityDefinition;
  principal_id: IdentityId;
  status: IdentityLifecycle;
  authentication_version: IdentityVersion;
  policy_version: IdentityVersion;
  verification_ref: IdentityOptionalId;
  delegations: ServiceDelegationView[];
  [k: string]: unknown;
};
export type WorkspaceView = IdentityMetadata & {
  definition: WorkspaceDefinition;
  status: IdentityLifecycle;
  member_count: string;
  verification_ref: IdentityOptionalId;
  [k: string]: unknown;
};
export type AuthorizationEffectReceipt = {
  consumer_ref: IdentityText;
  policy_version: IdentityVersion;
  state: "Pending" | "Applied" | "Failed" | "Unknown";
  enforced_at: IdentityOptionalTime;
  verification_ref: IdentityOptionalId;
  audit_event_id: IdentityId;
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
};
export type ResourceAuthorizationView = IdentityMetadata & {
  grant_id: IdentityId;
  definition: ResourceAuthorizationInput;
  requested_by: IdentityId;
  requested_at: IdentityTime;
  status:
    | "Draft"
    | "Pending"
    | "Approved"
    | "Rejected"
    | "Revoked"
    | "Expired"
    | "Superseded";
  effective: boolean;
  policy_version: string | null;
  decision_ref: IdentityOptionalId;
  decided_by: IdentityOptionalId;
  decided_at: IdentityOptionalTime;
  approved_scope_ref: IdentityOptionalId;
  approved_expires_at: IdentityOptionalTime;
  verification_state: "NOT_RUN" | "Pending" | "Passed" | "Failed" | "Unknown";
  verification_ref: IdentityOptionalId;
  separation_check_ref: IdentityOptionalId;
  source_check_ref: IdentityOptionalId;
  verification_run_id?: IdentityOptionalId;
  verification_step_id?: IdentityOptionalId;
  verification_job_id?: IdentityOptionalId;
  revocation_ref: IdentityOptionalId;
  revoked_at: IdentityOptionalTime;
  consumer_set_snapshot_ref: IdentityOptionalId;
  effect_receipts: AuthorizationEffectReceipt[];
  [k: string]: unknown;
};
export type CredentialVersionView = {
  version_id: IdentityId;
  state: "Pending" | "Verified" | "Active" | "Retired" | "Revoked" | "Unknown";
  valid_from: IdentityTime;
  valid_until: IdentityTime;
  revoked_at: IdentityOptionalTime;
  verification_ref: IdentityOptionalId;
  rotation_ref: IdentityOptionalId;
};
export type CredentialReferenceView = IdentityMetadata & {
  definition: CredentialReferenceDefinition;
  state: "Pending" | "Active" | "RotationPending" | "Revoked" | "Unknown";
  current_version_id: IdentityOptionalId;
  pending_version_id: IdentityOptionalId;
  last_rotated_at: IdentityOptionalTime;
  next_rotation_at: IdentityOptionalTime;
  verification_ref: IdentityOptionalId;
  recovery_condition_ref: IdentityOptionalId;
  consumer_set_snapshot_ref: IdentityOptionalId;
  effect_receipts: AuthorizationEffectReceipt[];
  versions: CredentialVersionView[];
  [k: string]: unknown;
};
export interface IdentityMetadata {
  environment_id: IdentityId;
  organization_id: IdentityId;
  resource_id: IdentityId;
  version: IdentityVersion;
  created_by: IdentityId;
  created_at: IdentityTime;
  updated_at: IdentityTime;
  [k: string]: unknown;
}
export interface IdentitySource {
  source_system_id: IdentityId;
  external_id: string;
  source_version: IdentityText;
  source_record_ref: IdentityText;
}
export interface OrganizationDefinition {
  name: IdentityText;
  code: IdentityText;
  kind: OrganizationKind;
  parent_organization_id: IdentityOptionalId;
  legal_entity_id: IdentityOptionalId;
  region_ref: IdentityOptionalId;
  owner_id: IdentityId;
  source: IdentitySource;
}
export interface IdentityMembership {
  membership_id: IdentityId;
  organization_id: IdentityId;
  position_id: IdentityId;
  legal_entity_id: IdentityOptionalId;
  store_id: IdentityOptionalId;
  cost_center_id: IdentityOptionalId;
  role_ids: IdentityIds;
  valid_from: IdentityTime;
  valid_until: IdentityOptionalTime;
  source: IdentitySource;
  decision_ref: IdentityId;
}
export interface IdentityMappingDefinition {
  identity_provider_id: IdentityId;
  external_subject: string;
  employee_id: string;
  display_name: string;
  employment_state: EmploymentState;
  memberships: Memberships;
  allowed_client_ids: AllowedClientIds;
  source: IdentitySource;
}
export interface IdentityMappingPatchInput {
  display_name?: string;
  employment_state?: EmploymentState;
  memberships?: Memberships;
  allowed_client_ids?: AllowedClientIds;
  source?: IdentitySource;
}
export interface IdentityVerifyInput {
  expected_version: IdentityVersion;
  source_record_ref: IdentityText;
  verification_profile_ref: IdentityId;
  reason: IdentityText;
}
export interface IdentityStateInput {
  expected_version: IdentityVersion;
  decision_ref: IdentityId;
  reason: IdentityText;
  evidence_refs: IdentityEvidence;
}
export interface IdentityCorrectionInput {
  expected_version: IdentityVersion;
  replacement_mapping_ref: IdentityId;
  source_record_ref: IdentityText;
  decision_ref: IdentityId;
  reason: IdentityText;
  evidence_refs: IdentityEvidence;
}
export interface AuthorizationBoundary {
  subject_kind: AuthorizationSubjectKind;
  subject_id: IdentityId;
  resource_kind: AuthorizationResourceKind;
  resource_id: IdentityId;
  resource_revision: IdentityVersion;
  actions: Actions;
  scope_ref: IdentityId;
  purpose: string;
  valid_from: IdentityTime;
  expires_at: IdentityTime;
  source_permission_ref: IdentityOptionalId;
}
export interface AuthorizationRoleDefinition {
  name: IdentityText;
  owner_id: IdentityId;
  permission_set_ref: IdentityId;
  separation_policy_ref: IdentityId;
  grantable_scope_ref: IdentityId;
  definition_revision: IdentityVersion;
  reason: IdentityText;
}
export interface ServiceIdentityDefinition {
  name: string;
  external_subject: string;
  identity_provider_id: IdentityId;
  department_id: IdentityId;
  responsible_employee_id: IdentityId;
  cost_center_id: IdentityId;
  budget_scope_id: IdentityId;
  purpose: string;
  valid_from: IdentityTime;
  valid_until: IdentityTime;
  allowed_client_ids: AllowedClientIds;
  scope_ref: IdentityId;
  source: IdentitySource;
  approval_ref: IdentityId;
}
export interface ServiceDelegationInput {
  expected_version: IdentityVersion;
  initiator_id: IdentityId;
  resource_ids: [IdentityId, ...IdentityId[]];
  actions: Actions;
  scope_ref: IdentityId;
  purpose: string;
  valid_from: IdentityTime;
  valid_until: IdentityTime;
  approval_ref: IdentityId;
  reason: IdentityText;
}
export interface ServiceDelegationView {
  delegation_id: IdentityId;
  environment_id: IdentityId;
  organization_id: IdentityId;
  executor_id: IdentityId;
  initiator_id: IdentityId;
  initiator_authentication_version: IdentityVersion;
  executor_authentication_version: IdentityVersion;
  definition: ServiceDelegationInput;
  granted_by: IdentityId;
  granted_at: IdentityTime;
  revoked_at: IdentityOptionalTime;
}
export interface WorkspaceMember {
  principal_id: IdentityId;
  role_ids: IdentityIds;
  valid_from: IdentityTime;
  valid_until: IdentityOptionalTime;
  decision_ref: IdentityId;
}
export interface WorkspaceDefinition {
  name: IdentityText;
  owner_id: IdentityId;
  team_id: IdentityId;
  scope_ref: IdentityId;
  members: WorkspaceMember[];
  sharing_policy_ref: IdentityId;
  change_policy_ref: IdentityId;
  reason: IdentityText;
}
export interface ResourceAuthorizationInput {
  boundary: AuthorizationBoundary;
  approver_id: IdentityId;
  policy_ref: IdentityId;
  separation_policy_ref: IdentityId;
  replaces_grant_id: IdentityOptionalId;
  reason: IdentityText;
}
export interface CredentialReferenceDefinition {
  credential_ref: IdentityId;
  name: IdentityText;
  provider_ref: IdentityId;
  consumer_ids: [IdentityId, ...IdentityId[]];
  owner_id: IdentityId;
  purpose: string;
  scope_ref: IdentityId;
  valid_from: IdentityTime;
  valid_until: IdentityTime;
  rotation_policy_ref: IdentityId;
  retention_policy_ref: IdentityId;
}
export interface CredentialRotationInput {
  expected_version: IdentityVersion;
  current_version_id: IdentityOptionalId;
  target_version_id: IdentityId;
  verification_task_ref: IdentityId;
  recovery_condition_ref: IdentityId;
  decision_ref: IdentityId;
  reason: IdentityText;
}
export interface IdentityDirectoryFilter {
  search?: IdentityText;
  status?: IdentityLifecycle;
  employment_state?: EmploymentState;
  organization_id?: IdentityId;
  parent_organization_id?: IdentityId;
  region_ref?: IdentityId;
  position_id?: IdentityId;
  owner_id?: IdentityId;
  consumer_id?: IdentityId;
  kind?: OrganizationKind;
  state?: "Pending" | "Active" | "RotationPending" | "Revoked" | "Unknown";
  rotation_due_before?: IdentityTime;
}
export interface IdentityDirectoryExportInput {
  filters: IdentityDirectoryFilter;
  selected_ids: IdentityIds;
  purpose: string;
  expected_scope_version: IdentityVersion;
}
export interface IdentityDirectoryExportItem {
  resource_id: IdentityId;
  version: IdentityVersion;
  document: OrganizationView | IdentityMappingView | WorkspaceView | CredentialReferenceView;
}
export interface IdentityDirectoryExportResult {
  schema_version: "1.0.0";
  environment_id: IdentityId;
  organization_id: IdentityId;
  export_id: IdentityId;
  snapshot_id: IdentityId;
  run_id: IdentityId;
  step_id: IdentityId;
  job_id: IdentityId;
  scope_version: IdentityVersion;
  policy_version: IdentityVersion;
  resource_kind: "organizations" | "identity-mappings" | "workspaces" | "credential-references";
  filters: IdentityDirectoryFilter;
  selected_ids: IdentityIds;
  purpose: string;
  as_of: IdentityTime;
  generated_at: IdentityTime;
  items: IdentityDirectoryExportItem[];
}
export interface CredentialVerificationInput {
  expected_version: IdentityVersion;
  target_version_id: IdentityId;
  verification_task_ref: IdentityId;
  authentication_profile_ref: IdentityId;
  organization_scope_ref: IdentityId;
  routing_profile_ref: IdentityId;
  consumer_set_snapshot_ref: IdentityId;
}
export interface OrganizationPage {
  items: OrganizationView[];
  next_cursor: string | null;
  as_of: IdentityTime;
}
export interface IdentityMappingPage {
  items: IdentityMappingView[];
  next_cursor: string | null;
  as_of: IdentityTime;
  total_count?: IdentityCount | null;
}
export interface AuthorizationRolePage {
  items: AuthorizationRoleView[];
  next_cursor: string | null;
  as_of: IdentityTime;
}
export interface ServiceIdentityPage {
  items: ServiceIdentityView[];
  next_cursor: string | null;
  as_of: IdentityTime;
}
export interface WorkspacePage {
  items: WorkspaceView[];
  next_cursor: string | null;
  as_of: IdentityTime;
}
export interface ResourceAuthorizationPage {
  items: ResourceAuthorizationView[];
  next_cursor: string | null;
  as_of: IdentityTime;
}
export interface CredentialReferencePage {
  items: CredentialReferenceView[];
  next_cursor: string | null;
  as_of: IdentityTime;
  total_count?: IdentityCount | null;
}
export interface PermissionSetEntry {
  resource_kind: AuthorizationResourceKind;
  resource_id: IdentityId;
  resource_revision: IdentityVersion;
  actions: Actions;
  scope_ref: IdentityId;
  purpose: string;
  valid_from: IdentityTime;
  expires_at: IdentityTime;
  source_permission_ref: IdentityOptionalId;
}
export interface PermissionSetDefinition {
  kind: "PERMISSION_SET";
  name: IdentityText;
  role_id: IdentityId;
  owner_id: IdentityId;
  grantable_scope_ref: IdentityId;
  entries: [PermissionSetEntry, ...PermissionSetEntry[]];
  source_policy_ref: IdentityId;
}
export type SeparationRule = {
  rule_id: IdentityId;
  decision_domain:
    | "GENERAL"
    | "INDEPENDENT_ACCEPTANCE"
    | "PROFESSIONAL_DECISION"
    | "EXTERNAL_TRANSACTION";
  initiator_action: string;
  decision_action: string;
  role_ids: IdentityIds;
  scope_ref: IdentityId;
  require_distinct_principals: boolean;
  approved_compatibility_ref: IdentityOptionalId;
  evidence_refs: IdentityEvidence;
};
export interface SeparationPolicyDefinition {
  kind: "SEPARATION_POLICY";
  name: IdentityText;
  owner_id: IdentityId;
  scope_ref: IdentityId;
  source_policy_ref: IdentityId;
  rules: SeparationRule[];
}
export type IdentityPolicyVersionContent =
  | PermissionSetDefinition
  | SeparationPolicyDefinition;
