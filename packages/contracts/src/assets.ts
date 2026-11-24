export type AssetStatus =
  | "Draft"
  | "Validating"
  | "ReviewPending"
  | "Published"
  | "Disabled";
export type AssetRefs = string[];
export type AssetIds = string[];
export type AssetDependencies = {
  resource_id: string;
  version: string;
}[];
export type AllowedRoles = [string, ...string[]];
export type RequiredPermissions = string[];
export type SkillView = {
  environment_id: string;
  organization_id: string;
  skill_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  name: string;
  owner_id: string;
  revision: string;
  asset_revision_id: string;
  status: AssetStatus;
  definition: SkillDefinition;
  checksum: string;
  manifest_ref: string | null;
  evaluation_ref: string | null;
  import_ref: string | null;
  export_result_ref: string | null;
  delivery_result_ref: string | null;
};
export type ContextProfileView = {
  environment_id: string;
  organization_id: string;
  profile_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  name: string;
  owner_id: string;
  revision: string;
  asset_revision_id: string;
  status: AssetStatus;
  definition: ContextProfileDefinition;
  checksum: string;
  manifest_ref: string | null;
  evaluation_ref: string | null;
  import_ref: string | null;
  export_result_ref: string | null;
  delivery_result_ref: string | null;
};
export type ArtifactView = {
  environment_id: string;
  organization_id: string;
  artifact_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  owner_id: string;
  artifact_version: string;
  asset_revision_id: string;
  status: AssetStatus;
  purpose: string;
  object_ref: string;
  source_run_id: string;
  template_ref: string | null;
  source_refs: AssetIds;
  media_type: string;
  checksum: string;
  retention_policy_id: string;
  license_ref: string;
  validation_state: "Pending" | "Passed" | "Failed" | "Unknown";
  review_state: "Draft" | "PendingReview" | "Approved" | "Rejected";
  review_ref: string | null;
  export_result_ref: string | null;
  delivery_result_ref: string | null;
};

export interface AssetError {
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

export interface SkillDefinition {
  purpose: string;
  allowed_roles: AllowedRoles;
  instruction_ref: string;
  input_schema_ref: string;
  output_schema_ref: string;
  precondition_ref: string;
  workflow_ref: string;
  human_decision_ref: string;
  tool_versions: AssetDependencies;
  model_versions: AssetDependencies;
  knowledge_manifest: string | null;
  context_profile_ref: string;
  required_permissions: RequiredPermissions;
  budget_scope_id: string;
  completion_rule: string;
  exception_rule_ref: string;
  output_template_ref: string;
  supporting_files: AssetIds;
  business_evidence_refs: AssetRefs;
  sample_refs: AssetIds;
}

export interface ContextProfileDefinition {
  purpose: string;
  allowed_roles: [string, ...string[]];
  access_scope_ref: string;
  resource_versions: AssetDependencies;
  source_use_policy_ref: string;
  freshness_policy_ref: string;
  retention_policy_id: string;
  citation_policy_ref: string;
  sensitive_policy_ref: string;
  task_state_policy_ref: string;
  memory_policy_ref: string | null;
  budget_scope_id: string;
  max_context_tokens: number;
  output_reserved_tokens: number;
}

export interface AssetPackageFileDescriptor {
  path: string;
  resource_id: string;
  resource_version: string;
  media_type: string;
  encoding: "UTF8" | "BASE64";
  byte_length: string;
  checksum: string;
  license_ref: string;
}

export interface AssetPackageFile {
  path: string;
  resource_id: string;
  resource_version: string;
  media_type: string;
  encoding: "UTF8" | "BASE64";
  content: string;
  byte_length: string;
  checksum: string;
  license_ref: string;
}

export interface ContextProfilePackage {
  format_version: "1.0.0";
  kind: "CONTEXT_PROFILE";
  source_environment_id: string;
  source_organization_id: string;
  profile_id: string;
  version: string;
  owner: string;
  name: string;
  definition: ContextProfileDefinition;
  evaluation_ref: string | null;
  checksum: string;
  files: [AssetPackageFile, ...AssetPackageFile[]];
}

export interface SkillPackage {
  format_version: "1.0.0";
  kind: "SKILL";
  source_environment_id: string;
  source_organization_id: string;
  skill_id: string;
  version: string;
  owner: string;
  name: string;
  purpose: string;
  allowed_roles: AllowedRoles;
  instruction_ref: string;
  input_schema_ref: string;
  output_schema_ref: string;
  precondition_ref: string;
  workflow_ref: string;
  human_decision_ref: string;
  tool_versions: AssetDependencies;
  model_versions: AssetDependencies;
  knowledge_manifest: string | null;
  context_profile_ref: string;
  required_permissions: RequiredPermissions;
  budget_scope_id: string;
  completion_rule: string;
  exception_rule_ref: string;
  output_template_ref: string;
  supporting_files: AssetIds;
  business_evidence_refs: AssetRefs;
  sample_refs: AssetIds;
  evaluation_ref: string | null;
  checksum: string;
  context_profile: ContextProfilePackage;
  entrypoint: "SKILL.md";
  files: [AssetPackageFile, ...AssetPackageFile[]];
}

export interface SkillCreateInput {
  name: string;
  owner_id: string;
  revision: string;
  definition: SkillDefinition;
  import_ref: string | null;
}

export interface SkillPatchInput {
  name?: string;
  owner_id?: string;
  definition?: SkillDefinition;
}

export interface ContextProfileCreateInput {
  name: string;
  owner_id: string;
  revision: string;
  definition: ContextProfileDefinition;
  import_ref: string | null;
}

export interface ContextProfilePatchInput {
  name?: string;
  owner_id?: string;
  definition?: ContextProfileDefinition;
}

export interface ArtifactCreateInput {
  artifact_id: string | null;
  artifact_version: string;
  object_ref: string;
  source_run_id: string;
  template_ref: string | null;
  source_refs: AssetIds;
  purpose: string;
  retention_policy_id: string;
  license_ref: string;
}

export interface AssetPublishInput {
  revision: string;
  review_ref: string;
  evaluation_ref: string;
  dependency_versions: AssetDependencies;
}

export interface SkillExportInput {
  revision: string;
  format: "JSON_PACKAGE" | "SKILL_MD" | "TEMPLATE_MD" | "RESULT_MD";
  purpose: string;
}

export interface ContextProfileExportInput {
  revision: string;
  format: "JSON_PACKAGE";
  purpose: string;
}

export interface ArtifactExportInput {
  revision: string;
  format: "ORIGINAL_FILE";
  purpose: string;
}

export interface AssetDeliverInput {
  revision: string;
  artifact_id: string;
  version: string;
  run_id: string;
  receiver_id: string;
  purpose: string;
}

export interface AssetReceiveInput {
  delivery_id: string;
  revision: string;
  receiver_id: string;
  decision: "ACCEPT" | "REJECT";
  reason: string;
  evidence_refs: [string, ...string[]];
}

export interface AssetExportResult {
  environment_id: string;
  organization_id: string;
  export_id: string;
  resource_type: "SKILL" | "CONTEXT_PROFILE" | "ARTIFACT";
  resource_id: string;
  revision: string;
  run_id: string;
  job_id: string;
  format:
    | "JSON_PACKAGE"
    | "SKILL_MD"
    | "TEMPLATE_MD"
    | "RESULT_MD"
    | "ORIGINAL_FILE";
  status: "Pending" | "Ready" | "Failed" | "Unknown";
  object_ref: string | null;
  media_type: string | null;
  checksum: string | null;
  result_ref: string;
  error: AssetError | null;
}

export type AssetDeliveryReceipt = {
  environment_id: string;
  organization_id: string;
  delivery_id: string;
  origin_kind: "SKILL" | "CONTEXT_PROFILE" | "ARTIFACT";
  origin_resource_id: string;
  origin_revision: string;
  artifact_id: string;
  artifact_version: string;
  run_id: string;
  receiver_id: string;
  purpose: string;
  status: "Pending" | "Delivered" | "Received" | "Rejected" | "Failed";
  result_state: "Known" | "Unknown";
  source_receipt_ref: string | null;
  delivered_at: string | null;
  received_at: string | null;
  received_by: string | null;
  decision_ref: string | null;
  evidence_refs: AssetRefs;
  result_ref: string;
  error: AssetError | null;
};

export interface SkillPage {
  items: SkillView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ContextProfilePage {
  items: ContextProfileView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ArtifactPage {
  items: ArtifactView[];
  next_cursor: string | null;
  as_of: string;
}

export interface AssetDeliveryReceiptPage {
  items: AssetDeliveryReceipt[];
  next_cursor: string | null;
  as_of: string;
}

export interface ArtifactSourceBinding {
  result_ref: string;
  schema_id: string;
  schema_version: string;
  content_checksum: string;
}

export interface ArtifactDefinition {
  artifact_id: string;
  artifact_version: string;
  object_ref: string;
  source_run_id: string;
  template_ref: string | null;
  source_refs: AssetIds;
  source_bindings: ArtifactSourceBinding[];
  purpose: string;
  retention_policy_id: string;
  license_ref: string;
  media_type: string;
  checksum: string;
}
