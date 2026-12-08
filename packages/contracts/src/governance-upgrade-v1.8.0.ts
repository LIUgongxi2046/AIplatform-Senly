/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "Sha256Hex".
 */
export type Sha256Hex = string;
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "DecimalString".
 */
export type DecimalString = string;
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "Timestamp".
 */
export type Timestamp = string;
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "IdentifierCode".
 */
export type IdentifierCode = string;
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "NonEmptyText".
 */
export type NonEmptyText = string;
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HarnessProfileStatus".
 */
export type HarnessProfileStatus =
  "Draft" | "Validating" | "ReviewPending" | "Published" | "Canary" | "Active" | "Disabled";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "OfflineGateStatus".
 */
export type OfflineGateStatus = "Pending" | "Passed" | "Failed";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HookMountPoint".
 */
export type HookMountPoint =
  "InputAdmission" | "BeforeModelSend" | "PreToolUse" | "BeforeLocalInput" | "PostToolUse" | "BeforeAdoption";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HookDecision".
 */
export type HookDecision = "Allow" | "Ask" | "Deny";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HookAstComparator".
 */
export type HookAstComparator = "eq" | "ne" | "gt" | "gte" | "lt" | "lte" | "in" | "contains";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HookAstScalar".
 */
export type HookAstScalar = string | number | boolean | null;
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HookAstNode".
 */
export type HookAstNode =
  | {
      op: "all" | "any";
      /**
       * @minItems 1
       * @maxItems 32
       */
      children: [HookAstNode, ...HookAstNode[]];
    }
  | {
      op: "not";
      child: HookAstNode;
    }
  | {
      op: "cmp";
      field: string;
      comparator: HookAstComparator;
      value: HookAstScalar | HookAstScalar[];
    };
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PropertyDataType".
 */
export type PropertyDataType =
  "uuid" | "string" | "integer" | "decimal" | "boolean" | "date" | "datetime" | "json_object" | "legacy_text";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "SensitivityLevel".
 */
export type SensitivityLevel = "PUBLIC" | "ORG_SCOPED" | "CONFIDENTIAL";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "ActionProposalState".
 */
export type ActionProposalState =
  | "Staged"
  | "RuleValidated"
  | "ApprovalPending"
  | "Approved"
  | "Dispatching"
  | "Verified"
  | "Unknown"
  | "Rejected"
  | "Failed"
  | "Expired";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginPackageStatus".
 */
export type PluginPackageStatus = "Draft" | "Scanning" | "ScanFailed" | "ReviewPending" | "Published" | "Revoked";
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginInstallationState".
 */
export type PluginInstallationState = "Installing" | "Active" | "DriftBlocked" | "EmergencyDisabled" | "Uninstalled";

export interface SenlyV180 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HarnessProfileRevision".
 */
export interface HarnessProfileRevision {
  profile_id: string;
  environment_id: string;
  organization_id: string;
  code: IdentifierCode;
  name: NonEmptyText;
  revision: string;
  version: string;
  status: HarnessProfileStatus;
  offline_gate_status: OfflineGateStatus;
  canary_pct: number;
  max_turns: number;
  max_tool_calls: number;
  max_wall_sec: number;
  no_progress_limit: number;
  context_token_budget: number;
  sandbox_profile_id: string;
  hook_policy_ids: string[];
  bound_application_count: number;
  created_by: string;
  created_at: Timestamp;
  updated_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HarnessProfilePatchInput".
 */
export interface HarnessProfilePatchInput {
  expected_version: string;
  canary_pct?: number;
  max_turns?: number;
  max_tool_calls?: number;
  max_wall_sec?: number;
  no_progress_limit?: number;
  context_token_budget?: number;
  sandbox_profile_id?: string;
}
export interface HookPolicyDefinition {
  policy_id: string;
  environment_id: string;
  organization_id: string;
  code: IdentifierCode;
  name: NonEmptyText;
  mount_point: HookMountPoint;
  priority: number;
  scope: "ENTERPRISE_MANDATORY" | "ORG_POLICY" | "APP_TEMPLATE";
  mandatory: boolean;
  decision: HookDecision;
  ast: HookAstNode;
  enabled: boolean;
  version: string;
  updated_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "HookDecisionRecord".
 */
export interface HookDecisionRecord {
  record_id: string;
  environment_id: string;
  organization_id: string;
  run_id: string;
  step_id: string;
  mount_point: HookMountPoint;
  policy_id: string | null;
  policy_version: string | null;
  decision: HookDecision;
  reason_code: string;
  audit_event_id: string | null;
  latency_ms: number;
  recorded_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "SandboxProfileDefinition".
 */
export interface SandboxProfileDefinition {
  sandbox_profile_id: string;
  environment_id: string;
  code: IdentifierCode;
  runtime_kind: "OSS07_GVISOR_PY312" | "OSS07_GVISOR_DOC" | "OSS07_GVISOR_NODE";
  image_digest: Sha256Hex;
  cpu_millicores: number;
  memory_mib: number;
  network_policy: "EGRESS_DENY" | "ALLOWLIST_ONLY";
  timeout_sec: number;
  enabled: boolean;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "SandboxExecutionRecord".
 */
export interface SandboxExecutionRecord {
  job_id: string;
  environment_id: string;
  organization_id: string;
  sandbox_profile_id: string;
  run_id: string;
  step_id: string;
  exit_code: number | null;
  cleanup_status: "Pending" | "Cleaned" | "CleanupFailed";
  started_at: Timestamp;
  finished_at: string | null;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "TrajectoryStepObservation".
 */
export interface TrajectoryStepObservation {
  step_index: number;
  step_id: string;
  node_name: NonEmptyText;
  mount_point: HookMountPoint | null;
  hook_decision: HookDecision;
  observation_digest: Sha256Hex;
  summary: NonEmptyText;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "TrajectorySnapshot".
 */
export interface TrajectorySnapshot {
  snapshot_id: string;
  environment_id: string;
  organization_id: string;
  run_id: string;
  profile_id: string;
  profile_revision: string;
  final_status: "Succeeded" | "Failed" | "Rejected" | "Expired" | "Cancelled";
  total_tokens: number;
  snapshot_checksum: Sha256Hex;
  /**
   * @minItems 1
   */
  steps: [TrajectoryStepObservation, ...TrajectoryStepObservation[]];
  recorded_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "TrajectoryReplayRequest".
 */
export interface TrajectoryReplayRequest {
  snapshot_id: string;
  target_profile_id: string;
  fix_tool_observations: boolean;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "TrajectoryReplayDiff".
 */
export interface TrajectoryReplayDiff {
  replay_id: string;
  snapshot_id: string;
  base_profile_id: string;
  target_profile_id: string;
  external_write_count: 0;
  token_delta: number;
  step_diffs: {
    step_index: number;
    diff_kind: "MATCHED" | "CHANGED" | "BLOCKED";
    base_summary: NonEmptyText;
    replay_summary: NonEmptyText;
  }[];
  completed_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "OnlineEvalRule".
 */
export interface OnlineEvalRule {
  rule_id: string;
  environment_id: string;
  organization_id: string;
  application_id: string;
  sample_rate_pct: number;
  daily_token_budget: number;
  used_tokens_today: number;
  enabled: boolean;
  version: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "GoldenSampleCandidate".
 */
export interface GoldenSampleCandidate {
  candidate_id: string;
  environment_id: string;
  organization_id: string;
  source_run_id: string;
  score: DecimalString;
  sanitized_confirmed: true;
  sanitized_input_preview: NonEmptyText;
  expected_behavior: NonEmptyText;
  target_dataset_id: string;
  target_draft_revision: string | null;
  status: "SanitizedCandidate" | "ApprovedForDataset" | "Rejected";
  version: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "CandidateReviewInput".
 */
export interface CandidateReviewInput {
  expected_version: string;
  decision: "ApprovedForDataset" | "Rejected";
  expected_behavior: NonEmptyText;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "StrongTypedProperty".
 */
export interface StrongTypedProperty {
  field_name: string;
  data_type: PropertyDataType;
  unit: string;
  is_primary_key: boolean;
  is_temporal: boolean;
  sensitivity_level: SensitivityLevel;
  source_column: NonEmptyText;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "ObjectTypeDefinition".
 */
export interface ObjectTypeDefinition {
  object_type_id: string;
  environment_id: string;
  organization_id: string;
  code: IdentifierCode;
  name: NonEmptyText;
  mode: "StrongTyped" | "LegacyTextReadonly";
  revision: string;
  version: string;
  implements_interfaces: IdentifierCode[];
  /**
   * @minItems 1
   */
  properties: [StrongTypedProperty, ...StrongTypedProperty[]];
  status: "Draft" | "Published" | "Disabled";
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "LinkTypeDefinition".
 */
export interface LinkTypeDefinition {
  link_type_id: string;
  environment_id: string;
  organization_id: string;
  code: IdentifierCode;
  source_object_type_id: string;
  target_object_type_id: string;
  cardinality: "ONE_TO_ONE" | "ONE_TO_MANY" | "MANY_TO_ONE" | "MANY_TO_MANY";
  version: string;
  status: "Draft" | "Published" | "Disabled";
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "InterfaceDefinition".
 */
export interface InterfaceDefinition {
  interface_id: string;
  environment_id: string;
  code: IdentifierCode;
  name: NonEmptyText;
  /**
   * @minItems 1
   */
  required_fields: [StrongTypedProperty, ...StrongTypedProperty[]];
  version: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "ActionTypeDefinition".
 */
export interface ActionTypeDefinition {
  action_type_id: string;
  environment_id: string;
  organization_id: string;
  code: IdentifierCode;
  target_object_type_id: string;
  input_schema: {
    [k: string]: unknown;
  };
  requires_approval: boolean;
  version: string;
  status: "Draft" | "Published" | "Disabled";
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "OntologyPack".
 */
export interface OntologyPack {
  pack_id: IdentifierCode;
  version: string;
  schema_standard: "senly-ontology-v2";
  contains_credentials: false;
  /**
   * @minItems 1
   */
  object_types: [ObjectTypeDefinition, ...ObjectTypeDefinition[]];
  link_types: LinkTypeDefinition[];
  interfaces: InterfaceDefinition[];
  action_types: ActionTypeDefinition[];
  package_digest: Sha256Hex;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "SecurityMarkingRule".
 */
export interface SecurityMarkingRule {
  marking_id: string;
  environment_id: string;
  organization_id: string;
  target_scope: "OBJECT" | "PROPERTY" | "LINK";
  target_ref: NonEmptyText;
  /**
   * @minItems 1
   */
  allowed_roles: [IdentifierCode, ...IdentifierCode[]];
  deny_policy: "REDACT_FIELD" | "DENY_403_TRUNCATE";
  version: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "SecuritySimulationRequest".
 */
export interface SecuritySimulationRequest {
  persona_code: IdentifierCode;
  object_type_id: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "SecuritySimulationResult".
 */
export interface SecuritySimulationResult {
  persona_code: IdentifierCode;
  object_type_id: string;
  visible_fields: string[];
  redacted_fields: string[];
  cross_link_allowed: boolean;
  denial_code: string | null;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "LineageEdge".
 */
export interface LineageEdge {
  edge_id: string;
  environment_id: string;
  organization_id: string;
  upstream_kind: "SOURCE" | "PRODUCT" | "ONTOLOGY" | "RULE" | "PLUGIN";
  upstream_id: string;
  upstream_revision: string;
  downstream_kind: "PRODUCT" | "ONTOLOGY" | "PLUGIN" | "SKILL" | "WORKFLOW" | "APPLICATION";
  downstream_id: string;
  downstream_revision: string;
  revalidation_state: "VALID" | "REVALIDATION_REQUIRED";
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "ActionProposal".
 */
export interface ActionProposal {
  proposal_id: string;
  environment_id: string;
  organization_id: string;
  run_id: string;
  step_id: string;
  action_type_ref: IdentifierCode;
  target_object_id: string;
  staged_source_version: string;
  current_source_version: string;
  business_key: string;
  params_digest: Sha256Hex;
  parameters: {
    [k: string]: unknown;
  };
  precheck_status: "Passed" | "Failed";
  state: ActionProposalState;
  approver_id: string;
  wait_id: string | null;
  cp03_action_id: string | null;
  source_receipt_ref: string | null;
  version: string;
  created_at: Timestamp;
  updated_at: Timestamp;
}
export interface ActionProposalDecisionInput {
  expected_version: string;
  decision: "Approved" | "Rejected";
  reason: string | null;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "QueryOntologyGraphInput".
 */
export interface QueryOntologyGraphInput {
  object_type_ref: IdentifierCode;
  filters: {
    [k: string]: unknown;
  };
  /**
   * @minItems 1
   * @maxItems 64
   */
  property_fields: [string, ...string[]];
  as_of: string | null;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "QueryOntologyGraphOutput".
 */
export interface QueryOntologyGraphOutput {
  object_type_ref: IdentifierCode;
  records: {
    [k: string]: unknown;
  }[];
  redacted_fields: string[];
  evidence_state: "COMPLETE" | "PARTIAL_REDACTED" | "EMPTY";
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "TraverseOntologyLinksInput".
 */
export interface TraverseOntologyLinksInput {
  start_object_id: string;
  start_version: string;
  /**
   * @minItems 1
   * @maxItems 8
   */
  link_type_refs:
    | [IdentifierCode]
    | [IdentifierCode, IdentifierCode]
    | [IdentifierCode, IdentifierCode, IdentifierCode]
    | [IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode]
    | [IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode]
    | [IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode]
    | [IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode, IdentifierCode]
    | [
        IdentifierCode,
        IdentifierCode,
        IdentifierCode,
        IdentifierCode,
        IdentifierCode,
        IdentifierCode,
        IdentifierCode,
        IdentifierCode
      ];
  max_depth: number;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "TraverseOntologyLinksOutput".
 */
export interface TraverseOntologyLinksOutput {
  paths: {
    [k: string]: unknown;
  }[];
  truncated_reasons: string[];
  evidence_state: "COMPLETE" | "SCOPE_TRUNCATED" | "EMPTY";
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "StageOntologyActionInput".
 */
export interface StageOntologyActionInput {
  action_type_ref: IdentifierCode;
  target_object_id: string;
  expected_version: string;
  parameters: {
    [k: string]: unknown;
  };
  reason: NonEmptyText;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "StageOntologyActionOutput".
 */
export interface StageOntologyActionOutput {
  proposal_id: string;
  state: ActionProposalState;
  staged_source_version: string;
  business_key: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginManifest".
 */
export interface PluginManifest {
  plugin_code: IdentifierCode;
  version: string;
  entrypoint: "SKILL.md";
  /**
   * @minItems 1
   */
  skill_refs: [IdentifierCode, ...IdentifierCode[]];
  mcp_tool_refs: IdentifierCode[];
  context_profile_ref: IdentifierCode;
  ontology_deps: string[];
  outbound_allowlist: string[];
  rfc8785_digest: Sha256Hex;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginPackage".
 */
export interface PluginPackage {
  plugin_id: string;
  environment_id: string;
  organization_id: string;
  category: "StarterPack" | "OrgPrivate" | "PendingReview";
  name: NonEmptyText;
  status: PluginPackageStatus;
  visibility_scope: "PLATFORM_ALL" | "ORG_ONLY" | "ROLE_SCOPED";
  manifest: PluginManifest;
  signature: string;
  submitted_by: string;
  reviewed_by: string | null;
  version: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginScanIssue".
 */
export interface PluginScanIssue {
  issue_id: string;
  plugin_id: string;
  rule_code:
    | "SCHEMA_STRICT_OBJECT"
    | "TOOL_DESC_INJECTION"
    | "FORBIDDEN_SHELL_SQL_HTTP"
    | "ALLOWLIST_VIOLATION"
    | "ENTRYPOINT_SKILL_MD";
  severity: "BLOCKING" | "PASS";
  target_path: NonEmptyText;
  detail: NonEmptyText;
  fixed: boolean;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginInstallation".
 */
export interface PluginInstallation {
  installation_id: string;
  environment_id: string;
  organization_id: string;
  plugin_id: string;
  plugin_version: string;
  canary_pct: number;
  state: PluginInstallationState;
  rollback_version: string | null;
  credential_binding_id: string | null;
  version: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginInstallRequest".
 */
export interface PluginInstallRequest {
  plugin_id: string;
  target_organization_id: string;
  canary_pct: number;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "EmergencyDisableRequest".
 */
export interface EmergencyDisableRequest {
  expected_version: string;
  scope: "GLOBAL" | "ORGANIZATION";
  reason: NonEmptyText;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "McpDriftRecord".
 */
export interface McpDriftRecord {
  drift_id: string;
  environment_id: string;
  organization_id: string;
  installation_id: string;
  mcp_service_id: string;
  mcp_service_name: NonEmptyText;
  drift_kind: "TOOL_ADDED_REMOVED" | "SCHEMA_CHANGED" | "DESCRIPTION_TAMPERED" | "DISCOVERY_UNAVAILABLE";
  baseline_digest: Sha256Hex;
  remote_digest: Sha256Hex;
  /**
   * @minItems 1
   */
  diffs: [
    {
      change_type: "add" | "del" | "mod";
      path: NonEmptyText;
      detail: NonEmptyText;
    },
    ...{
      change_type: "add" | "del" | "mod";
      path: NonEmptyText;
      detail: NonEmptyText;
    }[]
  ];
  status: "DriftBlocked" | "Active" | "EmergencyDisabled";
  detected_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "McpDriftDecisionInput".
 */
export interface McpDriftDecisionInput {
  expected_version: string;
  decision: "APPROVE_BASELINE" | "REVOKE_SERVICE";
  reason: NonEmptyText;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "CredentialBrokerBindingInput".
 */
export interface CredentialBrokerBindingInput {
  expected_version: string;
  plugin_id: string;
  token_endpoint: string;
  /**
   * @minItems 1
   */
  delegated_scopes: [string, ...string[]];
  client_id: IdentifierCode;
  client_secret: string;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "CredentialBrokerBindingView".
 */
export interface CredentialBrokerBindingView {
  binding_id: string;
  environment_id: string;
  organization_id: string;
  plugin_id: string;
  token_endpoint: string;
  /**
   * @minItems 1
   */
  delegated_scopes: [string, ...string[]];
  client_id: IdentifierCode;
  secret_mask: string;
  kms_key_ref: NonEmptyText;
  version: string;
  updated_at: Timestamp;
}
/**
 * This interface was referenced by `SenlyV180`'s JSON-Schema
 * via the `definition` "PluginMetricSummary".
 */
export interface PluginMetricSummary {
  plugin_id: string;
  call_count: number;
  p95_ms: number;
  error_rate_pct: DecimalString;
  hook_deny_rate_pct: DecimalString;
  oauth_failures: number;
  circuit_state: "Closed" | "HalfOpen" | "Open" | "EmergencyDisabled";
}
