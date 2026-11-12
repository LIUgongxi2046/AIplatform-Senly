export type CatalogStatus =
  | "Draft"
  | "Validating"
  | "ReviewPending"
  | "Published"
  | "Disabled";
export type CatalogReviewState =
  | "Draft"
  | "PendingReview"
  | "Approved"
  | "Rejected";
export type ApplicationKind =
  | "Prompt"
  | "Workflow"
  | "Chatflow"
  | "CodeAgent"
  | "ExternalAgent";
export type CatalogName = string;
export type CatalogReason = string;
export type CatalogPurpose = string;
export type CatalogIds = string[];
export type CatalogDependencies = [Items, ...Items[]];
export interface AssetContentInput {
  kind: string;
  schema_version: string;
  content: { [k: string]: unknown };
}
export interface AssetContentView {
  environment_id: string;
  organization_id: string;
  content_id: string;
  kind: string;
  schema_version: string;
  schema_ref: string;
  content: { [k: string]: unknown };
  checksum: string;
  created_at: string;
  created_by: string;
}
export interface AssetContentPage {
  items: AssetContentView[];
  next_cursor: string | null;
  as_of: string;
}
export interface AssetValidationInput {
  revision: string;
  dependency_versions: DependencyVersions;
}
export interface AssetValidationView {
  environment_id: string;
  organization_id: string;
  validation_id: string;
  asset_revision_id: string;
  checksum: string;
  checks: [string, ...string[]];
  dependency_versions: DependencyVersions;
  passed: boolean;
  created_at: string;
  created_by: string;
}
export interface AssetRevisionContentView {
  revision: AssetRevisionView;
  content: AssetContentView;
}
export type ProjectDevelopmentState =
  | "DEVELOPING"
  | "INTEGRATION_BLOCKED"
  | "READY_TO_RELEASE"
  | "BUSINESS_REVIEW"
  | "RESTORED"
  | "ACCEPTANCE"
  | "EVALUATION_BLOCKED"
  | "RUNNING"
  | "BUILD_FAILED"
  | "CANARY";
export type ProjectSort = "UPDATED_DESC" | "NAME_ASC" | "DEBUG_RUNS_DESC";
export type ProjectView = {
  environment_id: string;
  organization_id: string;
  project_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  name: CatalogName;
  owner_id: string;
  revision: string;
  definition: ProjectDefinition;
  status: CatalogStatus;
  development_state?: ProjectDevelopmentState | null;
  development_blocked?: boolean | null;
  debug_run_count?: string | null;
  review_state: CatalogReviewState;
  review_ref: string | null;
  evaluation_ref: string | null;
  release_refs: CatalogIds;
};
export type ApplicationView = {
  environment_id: string;
  organization_id: string;
  application_id: string;
  project_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  name: CatalogName;
  owner_id: string;
  revision: string;
  definition: ApplicationDefinition;
  status: CatalogStatus;
  review_state: CatalogReviewState;
  review_ref: string | null;
  evaluation_ref: string | null;
  release_pointer: ReleasePointerView | null;
};
export type AssetRevisionView = {
  environment_id: string;
  organization_id: string;
  asset_revision_id: string;
  asset_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  revision: string;
  kind: string;
  schema_version: string;
  content_ref: string;
  checksum: string;
  status: CatalogStatus;
  review_state: CatalogReviewState;
  review_ref: string | null;
  evaluation_ref: string | null;
  manifest_ref: string | null;
};
export type DependencyVersions = Items[];

export interface Items {
  resource_id: string;
  version: string;
}

export interface ProjectDefinition {
  business_domain_ref?: string | null;
  purpose: CatalogPurpose;
  scope_ref: string;
  processing_region: string;
  budget_scope_id: string;
  service_objective_ref: string;
  onboarding_ref: string | null;
}

export interface ApplicationDefinition {
  kind: ApplicationKind;
  purpose: CatalogPurpose;
  configuration_revision_id: string;
  input_schema_ref: string;
  output_schema_ref: string;
  dependency_versions: CatalogDependencies;
  required_permissions: string[];
  budget_scope_id: string;
  processing_region: string;
  service_objective_ref: string;
  channel_config_refs: CatalogIds;
  sdk_compatibility_ref: string;
}

export interface ReleaseManifestView {
  environment_id: string;
  organization_id: string;
  manifest_id: string;
  application_id: string;
  revision: string;
  dependency_versions: CatalogDependencies;
  dependency_digest: string;
  approved_evaluation_id: string;
  review_ref: string;
  content_ref: string;
  checksum: string;
  published_at: string;
  published_by: string;
}

export interface ReleasePointerView {
  environment_id: string;
  organization_id: string;
  application_id: string;
  manifest_id: string;
  version: string;
  status: "ACTIVE" | "DISABLED";
  effective_at: string;
}

export interface ProjectCreateInput {
  name: CatalogName;
  owner_id: string;
  definition: ProjectDefinition;
}

export interface ProjectPatchInput {
  name?: CatalogName;
  owner_id?: string;
  definition?: ProjectDefinition;
}

export interface ApplicationCreateInput {
  project_id: string;
  name: CatalogName;
  owner_id: string;
  definition: ApplicationDefinition;
}

export interface ApplicationPatchInput {
  name?: CatalogName;
  owner_id?: string;
  definition?: ApplicationDefinition;
}

export interface AssetRevisionCreateInput {
  asset_id: string | null;
  revision: string;
  kind: string;
  schema_version: string;
  content_ref: string;
}

export interface CatalogSubmitInput {
  revision: string;
  reason: CatalogReason;
  evaluation_ref: string | null;
  dependency_versions: DependencyVersions;
}

export interface CatalogReviewInput {
  revision: string;
  reason: CatalogReason;
  evaluation_ref: string;
  decision: "APPROVE" | "REJECT";
  evidence_refs: [string, ...string[]];
}

export interface CatalogPublishInput {
  application_id: string;
  revision: string;
  evaluation_id: string;
  dependency_versions: [Items, ...Items[]];
  review_ref: string;
  reason: CatalogReason;
}

export interface AssetRevisionPublishInput {
  revision: string;
  review_ref: string;
  evaluation_ref: string;
  dependency_versions: DependencyVersions;
  reason: CatalogReason;
}

export interface CatalogDisableInput {
  revision: string;
  reason: CatalogReason;
  effective_at: string;
  open_work_snapshot_ref: string;
  handoff_ref: string | null;
}

export interface ProjectPage {
  items: ProjectView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ApplicationPage {
  items: ApplicationView[];
  next_cursor: string | null;
  as_of: string;
}

export interface AssetRevisionPage {
  items: AssetRevisionView[];
  next_cursor: string | null;
  as_of: string;
}
