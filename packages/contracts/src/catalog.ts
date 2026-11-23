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
export interface ApplicationSchemaDocument {
  schema: { [k: string]: unknown } | boolean;
}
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
  owner_display_name?: string | null;
  creator_display_name?: string | null;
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
  configuration_checksum?: string | null;
  evaluation_manifest_id?: string | null;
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
  business_domain_label?: string | null;
  development_team?: string | null;
  description?: string | null;
  purpose: CatalogPurpose;
  scope_ref: string;
  processing_region: string;
  budget_scope_id: string;
  service_objective_ref: string;
  onboarding_ref: string | null;
}

export interface ApplicationInferencePolicy {
  primary_model: Items;
  standby_model: Items;
  temperature: number;
  max_output_tokens: number;
  timeout_seconds: number;
  max_cost_cny: string;
}

export interface ApplicationDependencyBindings {
  skill: Items;
  knowledge: Items;
  read_tool: Items;
  tool_credential_ref: string;
}

export type WorkflowElementId = string;

export type WorkflowNodeKind =
  | "start"
  | "trigger-schedule"
  | "trigger-webhook"
  | "trigger-plugin"
  | "llm"
  | "knowledge-retrieval"
  | "knowledge-retrieval-v2"
  | "agent"
  | "agent-v2"
  | "question-classifier"
  | "parameter-extractor"
  | "if-else"
  | "iteration"
  | "loop"
  | "variable-aggregator"
  | "variable-assigner"
  | "assigner"
  | "list-operator"
  | "code"
  | "template-transform"
  | "document-extractor"
  | "http-request"
  | "tool"
  | "human-input"
  | "human-input-v2"
  | "answer"
  | "end"
  | "datasource"
  | "knowledge-index";

export interface WorkflowNode {
  id: WorkflowElementId;
  kind: WorkflowNodeKind;
  title: CatalogName;
  x: number;
  y: number;
  configuration?: { [k: string]: unknown };
  parent_id?: WorkflowElementId | null;
  failure_route?: "STOP" | "ERROR_EDGE";
  timeout_seconds?: number;
  max_iterations?: number;
  concurrency?: number;
}

export interface WorkflowEdge {
  id: WorkflowElementId;
  source_id: WorkflowElementId;
  target_id: WorkflowElementId;
  condition: CatalogName;
}

export type WorkflowNodes = WorkflowNode[];
export type WorkflowEdges = WorkflowEdge[];
export type WorkflowNotes = CatalogReason[];
export type WorkflowVariables = WorkflowVariable[];
export type WorkflowMode = "Workflow" | "Chatflow";

export interface WorkflowVariable {
  name: string;
  scope: "INPUT" | "ENVIRONMENT" | "SESSION" | "SYSTEM";
  type:
    | "string"
    | "number"
    | "integer"
    | "boolean"
    | "object"
    | "array"
    | "array[string]"
    | "secret"
    | "llm";
  required: boolean;
  purpose: string;
  default_value?: unknown;
  credential_ref?: string | null;
}
export interface WorkflowGraph {
  nodes: WorkflowNodes;
  edges: WorkflowEdges;
  notes?: WorkflowNotes;
  variables?: WorkflowVariables;
}

export interface ApplicationWorkflowInput {
  nodes: WorkflowNodes;
  edges: WorkflowEdges;
  notes?: WorkflowNotes;
  variables?: WorkflowVariables;
  mode?: WorkflowMode | null;
}

export interface ApplicationWorkflowView {
  application_id: string;
  application_revision: string;
  mode: WorkflowMode;
  workflow_revision_ref: string | null;
  asset_revision: string | null;
  checksum: string | null;
  workflow: WorkflowGraph | null;
  system_variables: WorkflowVariables;
}

export interface WorkflowPackageApplication {
  id?: string | null;
  name: string;
  mode: WorkflowMode;
}

export interface ChatflowFeatures {
  opening_message: string;
  suggested_questions: string[];
  follow_up_questions: boolean;
  voice_input: boolean;
  voice_output: boolean;
  file_upload: boolean;
  file_types: [string, ...string[]];
  max_files: number;
  show_citations: boolean;
  moderation: "KEYWORDS" | "CUSTOM_API" | "MODERATION";
  moderation_notice: string;
  annotated_replies: boolean;
  match_threshold: number;
  alternative_answers: boolean;
}

export type EmptyPackageFeatures = Record<string, never>;

export type WorkflowTriggerDraft =
  | ScheduleTriggerDraft
  | WebhookTriggerDraft
  | PluginTriggerDraft;
export type WorkflowTriggerDrafts = WorkflowTriggerDraft[];

export interface ScheduleTriggerDraft {
  name: string;
  enabled: boolean;
  kind: "SCHEDULE";
  cron: string;
  timezone: string;
}

export interface WebhookTriggerDraft {
  name: string;
  enabled: boolean;
  kind: "WEBHOOK";
  path: string;
  credential_variable: string;
}

export interface PluginTriggerDraft {
  name: string;
  enabled: boolean;
  kind: "PLUGIN";
  plugin: "企业微信" | "飞书" | "GitHub";
  event: string;
  credential_variable: string;
}

export interface WorkflowPackageContent {
  graph: WorkflowGraph;
  input_variables?: WorkflowVariables;
  environment_variables?: WorkflowVariables;
  conversation_variables?: WorkflowVariables;
  system_variables?: WorkflowVariables;
  dependencies: Items[];
  triggers?: WorkflowTriggerDrafts;
  observability?: Observability;
  features?: ChatflowFeatures | EmptyPackageFeatures;
  settings?: Settings;
}

export interface Observability { [k: string]: unknown }
export interface Settings { [k: string]: unknown }

export interface WorkflowPackage {
  kind: "senly-workflow";
  version: "1.0" | "2.0";
  app: WorkflowPackageApplication;
  workflow: WorkflowPackageContent;
}

export interface LegacyGraphText {
  value: CatalogName;
  [k: string]: unknown;
}

export interface LegacyNodeProperties {
  kind: WorkflowNodeKind;
  config?: { [k: string]: unknown };
  parentNode?: WorkflowElementId | ("" | null);
  errorStrategy?: "终止运行" | "返回默认值" | "进入异常分支" | null;
  timeout?: number | null;
  retry?: number;
  defaultValue?: string | null;
  [k: string]: unknown;
}

export interface LegacyWorkflowNode {
  id: WorkflowElementId;
  type: "rect" | "diamond";
  x: number;
  y: number;
  text: CatalogName | LegacyGraphText;
  properties: LegacyNodeProperties;
  [k: string]: unknown;
}

export interface LegacyWorkflowEdge {
  id: WorkflowElementId;
  type: "polyline";
  sourceNodeId: WorkflowElementId;
  targetNodeId: WorkflowElementId;
  text?: CatalogName | LegacyGraphText | null;
  [k: string]: unknown;
}

export interface LegacyWorkflowGraph {
  nodes: [LegacyWorkflowNode, ...LegacyWorkflowNode[]];
  edges: LegacyWorkflowEdge[];
  notes?: WorkflowNotes;
}

export interface LegacyWorkflowVariable {
  name: string;
  scope?: "输入变量" | "环境变量" | "会话变量" | "系统变量" | null;
  type?: (
    | "string" | "number" | "integer" | "boolean" | "object" | "array"
    | "array[string]" | "secret" | "llm"
  ) | null;
  required?: boolean;
  description?: string;
  value?: unknown;
  credential_ref?: CatalogName | null;
}

export type LegacyWorkflowVariables = LegacyWorkflowVariable[];

export interface LegacyWorkflowDependency {
  id: CatalogName;
  type: "tool" | "model" | "knowledge" | "skill" | "credential";
  version: CatalogName;
  status?: CatalogName | null;
}

export interface LegacyWorkflowApplication {
  id?: CatalogName | null;
  name: CatalogName;
  mode: WorkflowMode;
}

export interface LegacyWorkflowContent {
  graph: LegacyWorkflowGraph;
  input_variables?: LegacyWorkflowVariables;
  environment_variables?: LegacyWorkflowVariables;
  conversation_variables?: LegacyWorkflowVariables;
  system_variables?: LegacyWorkflowVariables;
  dependencies?: LegacyWorkflowDependency[];
  triggers?: unknown[];
  observability?: Observability;
  features?: { [k: string]: unknown };
  settings?: Settings;
}

export interface LegacyWorkflowPackage {
  kind: "senly-workflow";
  version: "1.0" | "2.0" | 1 | 2;
  app: LegacyWorkflowApplication;
  workflow: LegacyWorkflowContent;
}

export interface LegacyDependencyReview {
  kind: "tool" | "model" | "knowledge" | "skill";
  name: CatalogName;
  source_version: CatalogName;
  binding: Items | null;
}

export interface LegacyWorkflowPreview {
  format: "logicflow";
  package: WorkflowPackage | null;
  dependency_review: LegacyDependencyReview[];
  issues: string[];
}

export type WorkflowPackagePreviewInput = WorkflowPackage | LegacyWorkflowPackage;
export type WorkflowPackagePreview = WorkflowPackage | LegacyWorkflowPreview;

export interface WorkflowPackageReplacement {
  package: WorkflowPackage;
  reviewed: true;
  credential_bindings: { [k: string]: string };
}

export interface WorkflowPackageCopy {
  application_id: string;
  name: string;
  package: WorkflowPackage;
  reviewed: true;
  credential_bindings: { [k: string]: string };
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
  inference_policy?: ApplicationInferencePolicy | null;
  dependency_bindings?: ApplicationDependencyBindings | null;
  workflow_revision_ref?: string | null;
  chatflow_features?: ChatflowFeatures | null;
  workflow_triggers?: WorkflowTriggerDrafts | null;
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
  template?: ProjectTemplateBinding | null;
}

export interface ProjectTemplateBinding {
  project_id: string;
  project_revision: string;
  application_id: string;
  application_revision: string;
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
