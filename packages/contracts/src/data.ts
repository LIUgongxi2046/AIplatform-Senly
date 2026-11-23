export type DataId = string;
export type DataVersion = string;
export type DataOptionalCount = string | null;
export type DataOptionalId = string | null;
export type DataOptionalRef = string | null;
export type DataRef = string;
export type DataText = string;
export type DataIds = DataId[];
export type DataRefs = DataRef[];
export type DataTime = string;
export type DataOptionalTime = string | null;
export type DataResourceKind =
  | "SOURCE_CONNECTION"
  | "DATA_PRODUCT"
  | "OBJECT"
  | "RULE";
export type DataResourceStatus =
  | "Draft"
  | "Validating"
  | "Ready"
  | "Publishing"
  | "Published"
  | "Restricted"
  | "Disabled"
  | "Failed";
export type DataQualityState =
  | "NOT_CHECKED"
  | "Passed"
  | "Failed"
  | "Expired"
  | "Unknown";
export type DataSourceKind = "REST_API" | "DATABASE_API" | "FILE" | "EVENT";
export type DataObjectOrigin = "SOURCE" | "DERIVED" | "WORKFLOW";
export type DataRelationDirection = "DIRECTED" | "UNDIRECTED";
export type DataCardinality =
  | "ZERO_OR_ONE"
  | "EXACTLY_ONE"
  | "ZERO_OR_MORE"
  | "ONE_OR_MORE";
export type DataCalculationMode = "PRECOMPUTED" | "QUERY_TIME";
export type DataInputChangePolicy = "RECOMPUTE" | "INVALIDATE";
export type DataSyncMode = "FULL" | "INCREMENTAL" | "BACKFILL" | "REPLAY";
export type DataConsumerKind =
  | "DATA_PRODUCT"
  | "OBJECT"
  | "RELATION"
  | "METRIC"
  | "RULE"
  | "ACTION"
  | "KNOWLEDGE"
  | "APPLICATION"
  | "SKILL"
  | "CONTEXT_PROFILE"
  | "RUN"
  | "CASE"
  | "PROJECT"
  | "TOOL"
  | "WORKFLOW"
  | "ARTIFACT"
  | "MEMORY"
  | "CACHE"
  | "EXPORT"
  | "BACKUP"
  | "INDEX";
export type DataCheckState = "Passed" | "Failed" | "NOT_RUN" | "NOT_APPLICABLE";
export type DataValidationState = "Passed" | "Failed" | "NOT_RUN";
export type DataSyncStatus =
  | "Created"
  | "Running"
  | "Succeeded"
  | "Partial"
  | "Failed"
  | "Unknown"
  | "Cancelled";
export type DataComputationState =
  | "Ready"
  | "Invalidated"
  | "Failed"
  | "Unknown";
export type DataQualitySeverity = "BLOCKING" | "WARNING";
export type DataQualityAction =
  | "RESTRICT_CONSUMPTION"
  | "QUARANTINE"
  | "NOTIFY_OWNER"
  | "MARK";

export type SourceConnectionDefinition = {
  name: DataText;
  source_id: DataId;
  source_kind: DataSourceKind;
  api_id: DataOptionalId;
  file_source_ref: DataOptionalId;
  event_subscription_ref: DataOptionalId;
  credential_ref: DataId;
  read_scope_ref: DataId;
  source_schema_ref: DataRef;
  order_policy_ref: DataId;
  update_policy_ref: DataId;
  license_ref: DataId;
  owner_id: DataId;
  frequency_seconds: number;
  mapping_bindings: DataDefinitionBinding[];
  quality_policy: DataQualityPolicy;
};

export type ObjectTypeDefinition = {
  kind: "OBJECT_TYPE";
  name: DataText;
  identifier: DataRef;
  origin_kind: DataObjectOrigin;
  source_ids: DataIds;
  identity_mapping_bindings: DataDefinitionBinding[];
  record_schema_ref: DataRef;
  unit_mapping_bindings: DataDefinitionBinding[];
  time_semantics_ref: DataId;
  lifecycle_policy_ref: DataId;
  row_access_policy_ref: DataId;
  scope_ref: DataId;
  owner_id: DataId;
};

export type ObjectDefinition =
  | ObjectTypeDefinition
  | RelationTypeDefinition
  | MetricDefinition
  | IdentityMappingDefinition;
export type RuleDefinition = ComputationRuleDefinition | ActionDefinition;

export type DataResourceMetadata = {
  environment_id: DataId;
  organization_id: DataId;
  resource_id: DataId;
  revision: DataVersion;
  version: DataVersion;
  status: DataResourceStatus;
  created_by: DataId;
  created_at: DataTime;
  updated_at: DataTime;
  validation_revision: DataVersion | null;
  validation_ref: DataOptionalRef;
  active_publication: DataPublicationRecord | null;
  quality_state: DataQualityState;
  watermark: DataOptionalTime;
  last_sync_ref: DataOptionalRef;
  operation_result_ref: DataOptionalRef;
  lineage_ref: DataOptionalId;
  consumer_set_ref: DataOptionalId;
  restriction_ref: DataOptionalId;
  [k: string]: unknown;
};

export type SourceConnectionView = DataResourceMetadata & {
  definition: SourceConnectionDefinition;
  [k: string]: unknown;
};
export type DataProductView = DataResourceMetadata & {
  definition: DataProductDefinition;
  [k: string]: unknown;
};
export type ObjectView = DataResourceMetadata & {
  definition: ObjectDefinition;
  [k: string]: unknown;
};
export type RuleView = DataResourceMetadata & {
  definition: RuleDefinition;
  [k: string]: unknown;
};

export interface RuleValidationSampleSet {
  kind: "RULE_VALIDATION_SAMPLE_SET";
  rule_id: DataId;
  rule_revision: DataVersion;
  purpose: DataRef;
  scope_ref: DataId;
  sample_refs: [DataRef, ...DataRef[]];
  source_versions: [DataSourceVersion, ...DataSourceVersion[]];
}

export interface RuleValidationProfile {
  kind: "RULE_VALIDATION_PROFILE";
  rule_id: DataId;
  rule_revision: DataVersion;
  definition_sha256: string;
  purpose: DataRef;
  scope_ref: DataId;
  sample_set_ref: DataId;
  sample_set_checksum: string;
  required_checks: [DataRef, ...DataRef[]];
}

export interface RuleValidationWorkInput {
  rule_id: DataId;
  request: DataValidateInput;
  definition_sha256: string;
  profile_revision: DataVersion;
  profile_checksum: string;
  sample_set_revision: DataVersion;
  sample_set_checksum: string;
}

export type DataCheckResult = {
  check_key: DataRef;
  required: boolean;
  state: DataCheckState;
  checked_at: DataOptionalTime;
  evidence_refs: DataRefs;
  not_applicable_reason: DataOptionalRef;
  error: DataError | null;
};

export interface DataError {
  code: string;
  request_id: DataId;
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

export interface DataDefinitionBinding {
  resource_id: DataId;
  revision: DataVersion;
}

export interface DataSourceVersion {
  source_id: DataId;
  source_version: DataRef;
  order_policy_ref: DataId;
}

export interface DataQualityRule {
  rule_id: DataId;
  revision: DataVersion;
  scope_ref: DataId;
  expression_ref: DataId;
  threshold_source: DataRef;
  severity: DataQualitySeverity;
  owner_id: DataId;
  action: DataQualityAction;
  evidence_ref: DataId;
}

export interface DataQualityPolicy {
  watermark_field: DataRef;
  key_fields: [DataRef, ...DataRef[]];
  required_fields: [DataRef, ...DataRef[]];
  null_ratio_limit: string;
  duplicate_ratio_limit: string;
  maximum_age_seconds: number;
  deletion_policy_ref: DataId;
  failure_policy_ref: DataId;
  quality_rules: [DataQualityRule, ...DataQualityRule[]];
}

export interface DataProductDefinition {
  name: DataText;
  source_ids: [DataId, ...DataId[]];
  transform_bindings: DataDefinitionBinding[];
  output_schema_ref: DataRef;
  identity_mapping_bindings: DataDefinitionBinding[];
  unit_mapping_bindings: DataDefinitionBinding[];
  quality_policy: DataQualityPolicy;
  acl_policy_ref: DataId;
  retention_policy_ref: DataId;
  owner_id: DataId;
}

export interface RelationTypeDefinition {
  kind: "RELATION_TYPE";
  name: DataText;
  identifier: DataRef;
  subject_binding: DataDefinitionBinding;
  object_binding: DataDefinitionBinding;
  direction: DataRelationDirection;
  subject_cardinality: DataCardinality;
  object_cardinality: DataCardinality;
  valid_from: DataTime;
  valid_until: DataOptionalTime;
  source_mapping_binding: DataDefinitionBinding;
  record_schema_ref: DataRef;
  evidence_policy_ref: DataId;
  scope_ref: DataId;
  owner_id: DataId;
}

export interface MetricDefinition {
  kind: "METRIC";
  name: DataText;
  identifier: DataRef;
  formula_ref: DataId;
  input_schema_ref: DataRef;
  output_schema_ref: DataRef;
  dimension_bindings: DataDefinitionBinding[];
  unit_mapping_binding: DataDefinitionBinding;
  source_ids: [DataId, ...DataId[]];
  returns_policy_ref: DataId;
  tax_policy_ref: DataId;
  channel_mapping_ref: DataId;
  time_boundary_ref: DataId;
  timezone: DataRef;
  late_data_policy_ref: DataId;
  recompute_policy_ref: DataId;
  scope_ref: DataId;
  owner_id: DataId;
}

export interface IdentityMappingDefinition {
  kind: "IDENTITY_MAPPING";
  name: DataText;
  source_id: DataId;
  source_schema_ref: DataRef;
  source_key_fields: [DataRef, ...DataRef[]];
  unified_type_binding: DataDefinitionBinding;
  unified_key_fields: [DataRef, ...DataRef[]];
  unit_mapping_ref: DataId;
  valid_from: DataTime;
  valid_until: DataOptionalTime;
  scope_ref: DataId;
  owner_id: DataId;
}

export interface ComputationRuleDefinition {
  kind: "COMPUTATION_RULE";
  name: DataText;
  description: DataText;
  condition_ref: DataId;
  computation_ref: DataId;
  input_schema_ref: DataRef;
  output_schema_ref: DataRef;
  error_schema_ref: DataRef;
  calculation_mode: DataCalculationMode;
  input_change_policy: DataInputChangePolicy;
  dependency_bindings: [DataDefinitionBinding, ...DataDefinitionBinding[]];
  scope_ref: DataId;
  owner_id: DataId;
}

export interface ActionDefinition {
  kind: "ACTION";
  name: DataText;
  description: DataText;
  allowed_subject_policy_ref: DataId;
  current_state_schema_ref: DataRef;
  parameter_schema_ref: DataRef;
  precondition_ref: DataId;
  approval_policy_ref: DataId;
  idempotency_policy_ref: DataId;
  business_key_schema_ref: DataRef;
  tool_binding: DataDefinitionBinding;
  source_id: DataId;
  completion_evidence_schema_ref: DataRef;
  scope_ref: DataId;
  owner_id: DataId;
}

export interface DataPublicationRecord {
  revision: DataVersion;
  definition_ref: DataRef;
  definition_sha256: string;
  validation_ref: DataRef;
  compatibility_ref: DataId;
  impact_snapshot_ref: DataId;
  migration_ref: DataOptionalId;
  review_ref: DataId;
  published_by: DataId;
  published_at: DataTime;
}

export interface SourceConnectionCreateInput {
  definition: SourceConnectionDefinition;
}
export interface SourceConnectionPatchInput {
  definition: SourceConnectionDefinition;
}
export interface DataProductCreateInput {
  definition: DataProductDefinition;
}
export interface DataProductPatchInput {
  definition: DataProductDefinition;
}
export interface ObjectCreateInput {
  definition: ObjectDefinition;
}
export interface ObjectPatchInput {
  definition: ObjectDefinition;
}
export interface RuleCreateInput {
  definition: RuleDefinition;
}
export interface RulePatchInput {
  definition: RuleDefinition;
}
export interface SourceConnectionPage {
  items: SourceConnectionView[];
  next_cursor: DataOptionalRef;
}
export interface DataProductPage {
  items: DataProductView[];
  next_cursor: DataOptionalRef;
}
export interface ObjectPage {
  items: ObjectView[];
  next_cursor: DataOptionalRef;
}
export interface RulePage {
  items: RuleView[];
  next_cursor: DataOptionalRef;
}

export interface DataSyncInput {
  revision: DataVersion;
  mode: DataSyncMode;
  source_versions: [DataSourceVersion, ...DataSourceVersion[]];
  cursor_ref: DataOptionalId;
  range_ref: DataOptionalId;
  backfill_approval_ref: DataOptionalId;
  reason: DataText;
}
export interface DataValidateInput {
  revision: DataVersion;
  profile_id: DataId;
  sample_set_ref: DataId;
  reason: DataText;
}
export interface DataPublishInput {
  revision: DataVersion;
  validation_ref: DataRef;
  compatibility_ref: DataId;
  impact_snapshot_ref: DataId;
  migration_ref: DataOptionalId;
  review_ref: DataId;
  reason: DataText;
}
export interface DataDisableInput {
  revision: DataVersion;
  impact_snapshot_ref: DataId;
  handling_plan_ref: DataId;
  reason: DataText;
}

export interface DataConsumer {
  environment_id: DataId;
  organization_id: DataId;
  consumer_id: DataId;
  consumer_kind: DataConsumerKind;
  consumer_revision: DataVersion;
  owner_id: DataId;
  open_work_set_ref: DataOptionalId;
  impact_ref: DataId;
}
export interface DataValidationResult {
  environment_id: DataId;
  organization_id: DataId;
  resource_id: DataId;
  resource_kind: DataResourceKind;
  revision: DataVersion;
  profile_id: DataId;
  run_id: DataId;
  source_versions: DataSourceVersion[];
  state: DataValidationState;
  checks: DataCheckResult[];
  consumer_set: DataConsumer[];
  impact_snapshot_ref: DataOptionalId;
  compatibility_ref: DataOptionalId;
  validated_at: DataOptionalTime;
  error: DataError | null;
}
export interface DataSyncCheckpoint {
  environment_id: DataId;
  organization_id: DataId;
  connection_id: DataId;
  partition_key: string;
  version: DataVersion;
  cursor_ref: DataId;
  source_version: DataSourceVersion;
  sync_job_id: DataId;
  watermark: DataTime;
  verification_ref: DataRef;
  verified_at: DataTime;
}
export interface DataLineageRecord {
  environment_id: DataId;
  organization_id: DataId;
  lineage_id: DataId;
  source_versions: [DataSourceVersion, ...DataSourceVersion[]];
  sync_job_id: DataId;
  transform_bindings: DataDefinitionBinding[];
  producer_binding: DataDefinitionBinding;
  consumer_set: DataConsumer[];
  content_ref: DataRef;
  owner_id: DataId;
  produced_at: DataTime;
}
export interface DataSyncCounts {
  read: DataOptionalCount;
  accepted: DataOptionalCount;
  quarantined: DataOptionalCount;
  deduplicated: DataOptionalCount;
  superseded: DataOptionalCount;
  deleted: DataOptionalCount;
}
export type DataSyncResult = {
  environment_id: DataId;
  organization_id: DataId;
  sync_job_id: DataId;
  run_id: DataId;
  resource_id: DataId;
  revision: DataVersion;
  mode: DataSyncMode;
  source_versions: [DataSourceVersion, ...DataSourceVersion[]];
  partition_key: string;
  cursor_ref: DataOptionalId;
  watermark: DataOptionalTime;
  status: DataSyncStatus;
  counts: DataSyncCounts | null;
  counts_reconciled: boolean;
  quality_state: DataQualityState;
  quality_result_ref: DataOptionalRef;
  rejected_records_ref: DataOptionalRef;
  affected_scope_ref: DataOptionalId;
  transform_bindings: DataDefinitionBinding[];
  lineage_ref: DataOptionalId;
  consumer_set: DataConsumer[];
  started_at: DataOptionalTime;
  finished_at: DataOptionalTime;
  execute_business_actions: false;
  evidence_refs: DataRefs;
  error: DataError | null;
};
export interface BusinessObjectRecord {
  environment_id: DataId;
  organization_id: DataId;
  object_id: DataId;
  object_type_binding: DataDefinitionBinding;
  version: DataVersion;
  origin_kind: DataObjectOrigin;
  origin_ref: DataId;
  source_id: DataOptionalId;
  external_id: DataOptionalRef;
  source_version: DataOptionalRef;
  content_ref: DataOptionalRef;
  content_schema_ref: DataRef;
  unit_mapping_bindings: DataDefinitionBinding[];
  valid_from: DataTime;
  valid_until: DataOptionalTime;
  deleted: boolean;
  row_access_policy_ref: DataId;
  lineage_ref: DataId;
}
export interface BusinessRelationRecord {
  environment_id: DataId;
  organization_id: DataId;
  relation_id: DataId;
  relation_type_binding: DataDefinitionBinding;
  subject_id: DataId;
  object_id: DataId;
  version: DataVersion;
  valid_from: DataTime;
  valid_until: DataOptionalTime;
  evidence_refs: [DataRef, ...DataRef[]];
  scope_ref: DataId;
  lineage_ref: DataId;
}
export interface RuleComputationResult {
  environment_id: DataId;
  organization_id: DataId;
  rule_id: DataId;
  rule_revision: DataVersion;
  input_bindings: [DataDefinitionBinding, ...DataDefinitionBinding[]];
  calculation_mode: DataCalculationMode;
  input_watermark: DataOptionalTime;
  computed_at: DataOptionalTime;
  state: DataComputationState;
  output_ref: DataOptionalRef;
  output_schema_ref: DataRef;
  invalidation_ref: DataOptionalId;
  evidence_refs: DataRefs;
  error: DataError | null;
}
export interface DataSyncBatchView {
  environment_id: DataId;
  organization_id: DataId;
  sync_job_id: DataId;
  connection_id: DataId;
  version: DataVersion;
  result: DataSyncResult;
}
export interface DataSyncBatchPage {
  items: DataSyncBatchView[];
  next_cursor: string | null;
  as_of: DataTime;
}
