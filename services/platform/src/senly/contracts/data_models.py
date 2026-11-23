from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class DataVersion(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class DataRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1, pattern="\\S")]


class DataResourceKind(Enum):
    SOURCE_CONNECTION = "SOURCE_CONNECTION"
    DATA_PRODUCT = "DATA_PRODUCT"
    OBJECT = "OBJECT"
    RULE = "RULE"


class DataResourceStatus(Enum):
    Draft = "Draft"
    Validating = "Validating"
    Ready = "Ready"
    Publishing = "Publishing"
    Published = "Published"
    Restricted = "Restricted"
    Disabled = "Disabled"
    Failed = "Failed"


class DataQualityState(Enum):
    NOT_CHECKED = "NOT_CHECKED"
    Passed = "Passed"
    Failed = "Failed"
    Expired = "Expired"
    Unknown = "Unknown"


class DataSourceKind(Enum):
    REST_API = "REST_API"
    DATABASE_API = "DATABASE_API"
    FILE = "FILE"
    EVENT = "EVENT"


class DataObjectOrigin(Enum):
    SOURCE = "SOURCE"
    DERIVED = "DERIVED"
    WORKFLOW = "WORKFLOW"


class DataRelationDirection(Enum):
    DIRECTED = "DIRECTED"
    UNDIRECTED = "UNDIRECTED"


class DataCardinality(Enum):
    ZERO_OR_ONE = "ZERO_OR_ONE"
    EXACTLY_ONE = "EXACTLY_ONE"
    ZERO_OR_MORE = "ZERO_OR_MORE"
    ONE_OR_MORE = "ONE_OR_MORE"


class DataCalculationMode(Enum):
    PRECOMPUTED = "PRECOMPUTED"
    QUERY_TIME = "QUERY_TIME"


class DataInputChangePolicy(Enum):
    RECOMPUTE = "RECOMPUTE"
    INVALIDATE = "INVALIDATE"


class DataSyncMode(Enum):
    FULL = "FULL"
    INCREMENTAL = "INCREMENTAL"
    BACKFILL = "BACKFILL"
    REPLAY = "REPLAY"


class DataConsumerKind(Enum):
    DATA_PRODUCT = "DATA_PRODUCT"
    OBJECT = "OBJECT"
    RELATION = "RELATION"
    METRIC = "METRIC"
    RULE = "RULE"
    ACTION = "ACTION"
    KNOWLEDGE = "KNOWLEDGE"
    APPLICATION = "APPLICATION"
    SKILL = "SKILL"
    CONTEXT_PROFILE = "CONTEXT_PROFILE"
    RUN = "RUN"
    CASE = "CASE"
    PROJECT = "PROJECT"
    TOOL = "TOOL"
    WORKFLOW = "WORKFLOW"
    ARTIFACT = "ARTIFACT"
    MEMORY = "MEMORY"
    CACHE = "CACHE"
    EXPORT = "EXPORT"
    BACKUP = "BACKUP"
    INDEX = "INDEX"


class DataCheckState(Enum):
    Passed = "Passed"
    Failed = "Failed"
    NOT_RUN = "NOT_RUN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class DataValidationState(Enum):
    Passed = "Passed"
    Failed = "Failed"
    NOT_RUN = "NOT_RUN"


class DataSyncStatus(Enum):
    Created = "Created"
    Running = "Running"
    Succeeded = "Succeeded"
    Partial = "Partial"
    Failed = "Failed"
    Unknown = "Unknown"
    Cancelled = "Cancelled"


class DataComputationState(Enum):
    Ready = "Ready"
    Invalidated = "Invalidated"
    Failed = "Failed"
    Unknown = "Unknown"


class DataQualitySeverity(Enum):
    BLOCKING = "BLOCKING"
    WARNING = "WARNING"


class DataQualityAction(Enum):
    RESTRICT_CONSUMPTION = "RESTRICT_CONSUMPTION"
    QUARANTINE = "QUARANTINE"
    NOTIFY_OWNER = "NOTIFY_OWNER"
    MARK = "MARK"


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class DataError(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class DataDefinitionBinding(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    resource_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class DataSourceVersion(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    source_id: UUID
    source_version: Annotated[str, Field(min_length=1, pattern="\\S")]
    order_policy_ref: UUID


class DataQualityRule(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    rule_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    expression_ref: UUID
    threshold_source: Annotated[str, Field(min_length=1, pattern="\\S")]
    severity: DataQualitySeverity
    owner_id: UUID
    action: DataQualityAction
    evidence_ref: UUID


class DataQualityPolicy(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    watermark_field: Annotated[str, Field(min_length=1, pattern="\\S")]
    key_fields: Annotated[list[DataRef], Field(min_length=1)]
    required_fields: Annotated[list[DataRef], Field(min_length=1)]
    null_ratio_limit: Annotated[str, Field(pattern="^(0(\\.[0-9]+)?|1(\\.0+)?)$")]
    duplicate_ratio_limit: Annotated[str, Field(pattern="^(0(\\.[0-9]+)?|1(\\.0+)?)$")]
    maximum_age_seconds: Annotated[int, Field(ge=1)]
    deletion_policy_ref: UUID
    failure_policy_ref: UUID
    quality_rules: Annotated[list[DataQualityRule], Field(min_length=1)]


class SourceConnectionDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    source_id: UUID
    source_kind: DataSourceKind
    api_id: UUID | None
    file_source_ref: UUID | None
    event_subscription_ref: UUID | None
    credential_ref: UUID
    read_scope_ref: UUID
    source_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    order_policy_ref: UUID
    update_policy_ref: UUID
    license_ref: UUID
    owner_id: UUID
    frequency_seconds: Annotated[int, Field(ge=1)]
    mapping_bindings: list[DataDefinitionBinding]
    quality_policy: DataQualityPolicy


class DataProductDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    source_ids: Annotated[list[UUID], Field(min_length=1)]
    transform_bindings: list[DataDefinitionBinding]
    output_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    identity_mapping_bindings: list[DataDefinitionBinding]
    unit_mapping_bindings: list[DataDefinitionBinding]
    quality_policy: DataQualityPolicy
    acl_policy_ref: UUID
    retention_policy_ref: UUID
    owner_id: UUID


class ObjectTypeDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["OBJECT_TYPE"]
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    identifier: Annotated[str, Field(min_length=1, pattern="\\S")]
    origin_kind: DataObjectOrigin
    source_ids: list[UUID]
    identity_mapping_bindings: list[DataDefinitionBinding]
    record_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    unit_mapping_bindings: list[DataDefinitionBinding]
    time_semantics_ref: UUID
    lifecycle_policy_ref: UUID
    row_access_policy_ref: UUID
    scope_ref: UUID
    owner_id: UUID


class RelationTypeDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["RELATION_TYPE"]
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    identifier: Annotated[str, Field(min_length=1, pattern="\\S")]
    subject_binding: DataDefinitionBinding
    object_binding: DataDefinitionBinding
    direction: DataRelationDirection
    subject_cardinality: DataCardinality
    object_cardinality: DataCardinality
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    source_mapping_binding: DataDefinitionBinding
    record_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    evidence_policy_ref: UUID
    scope_ref: UUID
    owner_id: UUID


class MetricDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["METRIC"]
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    identifier: Annotated[str, Field(min_length=1, pattern="\\S")]
    formula_ref: UUID
    input_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    output_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    dimension_bindings: list[DataDefinitionBinding]
    unit_mapping_binding: DataDefinitionBinding
    source_ids: Annotated[list[UUID], Field(min_length=1)]
    returns_policy_ref: UUID
    tax_policy_ref: UUID
    channel_mapping_ref: UUID
    time_boundary_ref: UUID
    timezone: Annotated[str, Field(min_length=1, pattern="\\S")]
    late_data_policy_ref: UUID
    recompute_policy_ref: UUID
    scope_ref: UUID
    owner_id: UUID


class IdentityMappingDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["IDENTITY_MAPPING"]
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    source_id: UUID
    source_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    source_key_fields: Annotated[list[DataRef], Field(min_length=1)]
    unified_type_binding: DataDefinitionBinding
    unified_key_fields: Annotated[list[DataRef], Field(min_length=1)]
    unit_mapping_ref: UUID
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    scope_ref: UUID
    owner_id: UUID


class ComputationRuleDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["COMPUTATION_RULE"]
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    description: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    condition_ref: UUID
    computation_ref: UUID
    input_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    output_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    error_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    calculation_mode: DataCalculationMode
    input_change_policy: DataInputChangePolicy
    dependency_bindings: Annotated[list[DataDefinitionBinding], Field(min_length=1)]
    scope_ref: UUID
    owner_id: UUID


class ActionDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["ACTION"]
    name: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    description: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    allowed_subject_policy_ref: UUID
    current_state_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    parameter_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    precondition_ref: UUID
    approval_policy_ref: UUID
    idempotency_policy_ref: UUID
    business_key_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    tool_binding: DataDefinitionBinding
    source_id: UUID
    completion_evidence_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    scope_ref: UUID
    owner_id: UUID


class DataPublicationRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    definition_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    validation_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    compatibility_ref: UUID
    impact_snapshot_ref: UUID
    migration_ref: UUID | None
    review_ref: UUID
    published_by: UUID
    published_at: AwareDatetime


class DataResourceMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: DataResourceStatus
    created_by: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime
    validation_revision: DataVersion | None
    validation_ref: Annotated[str | None, Field(min_length=1)]
    active_publication: DataPublicationRecord | None
    quality_state: DataQualityState
    watermark: AwareDatetime | None
    last_sync_ref: Annotated[str | None, Field(min_length=1)]
    operation_result_ref: Annotated[str | None, Field(min_length=1)]
    lineage_ref: UUID | None
    consumer_set_ref: UUID | None
    restriction_ref: UUID | None


class SourceConnectionView(DataResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: SourceConnectionDefinition


class DataProductView(DataResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: DataProductDefinition


class ObjectView(DataResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: (
        ObjectTypeDefinition | RelationTypeDefinition | MetricDefinition | IdentityMappingDefinition
    )


class RuleView(DataResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: ComputationRuleDefinition | ActionDefinition


class SourceConnectionCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: SourceConnectionDefinition


class SourceConnectionPatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: SourceConnectionDefinition


class DataProductCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: DataProductDefinition


class DataProductPatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: DataProductDefinition


class ObjectCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: (
        ObjectTypeDefinition | RelationTypeDefinition | MetricDefinition | IdentityMappingDefinition
    )


class ObjectPatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: (
        ObjectTypeDefinition | RelationTypeDefinition | MetricDefinition | IdentityMappingDefinition
    )


class RuleCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: ComputationRuleDefinition | ActionDefinition


class RulePatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: ComputationRuleDefinition | ActionDefinition


class SourceConnectionPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[SourceConnectionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class DataProductPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[DataProductView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class ObjectPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[ObjectView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class RulePage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[RuleView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class DataSyncInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    mode: DataSyncMode
    source_versions: Annotated[list[DataSourceVersion], Field(min_length=1)]
    cursor_ref: UUID | None
    range_ref: UUID | None
    backfill_approval_ref: UUID | None
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class DataValidateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_id: UUID
    sample_set_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class DataPublishInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    validation_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    compatibility_ref: UUID
    impact_snapshot_ref: UUID
    migration_ref: UUID | None
    review_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class DataDisableInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    impact_snapshot_ref: UUID
    handling_plan_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class DataConsumer(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    consumer_id: UUID
    consumer_kind: DataConsumerKind
    consumer_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    open_work_set_ref: UUID | None
    impact_ref: UUID


class DataSyncCheckpoint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    connection_id: UUID
    partition_key: Annotated[str, Field(max_length=256, min_length=1)]
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    cursor_ref: UUID
    source_version: DataSourceVersion
    sync_job_id: UUID
    watermark: AwareDatetime
    verification_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    verified_at: AwareDatetime


class DataLineageRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    lineage_id: UUID
    source_versions: Annotated[list[DataSourceVersion], Field(min_length=1)]
    sync_job_id: UUID
    transform_bindings: list[DataDefinitionBinding]
    producer_binding: DataDefinitionBinding
    consumer_set: list[DataConsumer]
    content_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    owner_id: UUID
    produced_at: AwareDatetime


class DataSyncCounts(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    read: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    accepted: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    quarantined: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    deduplicated: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    superseded: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    deleted: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]


class BusinessObjectRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    object_id: UUID
    object_type_binding: DataDefinitionBinding
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    origin_kind: DataObjectOrigin
    origin_ref: UUID
    source_id: UUID | None
    external_id: Annotated[str | None, Field(min_length=1)]
    source_version: Annotated[str | None, Field(min_length=1)]
    content_ref: Annotated[str | None, Field(min_length=1)]
    content_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    unit_mapping_bindings: list[DataDefinitionBinding]
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    deleted: bool
    row_access_policy_ref: UUID
    lineage_ref: UUID


class BusinessRelationRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    relation_id: UUID
    relation_type_binding: DataDefinitionBinding
    subject_id: UUID
    object_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    evidence_refs: Annotated[list[DataRef], Field(min_length=1)]
    scope_ref: UUID
    lineage_ref: UUID


class DataErrorModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class DataCheckResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    check_key: Annotated[str, Field(min_length=1, pattern="\\S")]
    required: bool
    state: DataCheckState
    checked_at: AwareDatetime | None
    evidence_refs: list[DataRef]
    not_applicable_reason: Annotated[str | None, Field(min_length=1)]
    error: DataErrorModel | None


class DataValidationResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    resource_kind: DataResourceKind
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_id: UUID
    run_id: UUID
    source_versions: list[DataSourceVersion]
    state: DataValidationState
    checks: list[DataCheckResult]
    consumer_set: list[DataConsumer]
    impact_snapshot_ref: UUID | None
    compatibility_ref: UUID | None
    validated_at: AwareDatetime | None
    error: DataErrorModel | None


class RuleValidationSampleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["RULE_VALIDATION_SAMPLE_SET"]
    rule_id: UUID
    rule_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    purpose: Annotated[str, Field(min_length=1, pattern="\\S")]
    scope_ref: UUID
    sample_refs: Annotated[list[DataRef], Field(min_length=1)]
    source_versions: Annotated[list[DataSourceVersion], Field(min_length=1)]


class RuleValidationProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["RULE_VALIDATION_PROFILE"]
    rule_id: UUID
    rule_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    purpose: Annotated[str, Field(min_length=1, pattern="\\S")]
    scope_ref: UUID
    sample_set_ref: UUID
    sample_set_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    required_checks: Annotated[list[DataRef], Field(min_length=1)]


class RuleValidationWorkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: UUID
    request: DataValidateInput
    definition_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    profile_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    sample_set_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    sample_set_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class DataSyncResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    sync_job_id: UUID
    run_id: UUID
    resource_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    mode: DataSyncMode
    source_versions: Annotated[list[DataSourceVersion], Field(min_length=1)]
    partition_key: Annotated[str, Field(max_length=256, min_length=1)]
    cursor_ref: UUID | None
    watermark: AwareDatetime | None
    status: DataSyncStatus
    counts: DataSyncCounts | None
    counts_reconciled: bool
    quality_state: DataQualityState
    quality_result_ref: Annotated[str | None, Field(min_length=1)]
    rejected_records_ref: Annotated[str | None, Field(min_length=1)]
    affected_scope_ref: UUID | None
    transform_bindings: list[DataDefinitionBinding]
    lineage_ref: UUID | None
    consumer_set: list[DataConsumer]
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    execute_business_actions: Literal[False]
    evidence_refs: list[DataRef]
    error: DataErrorModel | None


class RuleComputationResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    rule_id: UUID
    rule_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    input_bindings: Annotated[list[DataDefinitionBinding], Field(min_length=1)]
    calculation_mode: DataCalculationMode
    input_watermark: AwareDatetime | None
    computed_at: AwareDatetime | None
    state: DataComputationState
    output_ref: Annotated[str | None, Field(min_length=1)]
    output_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    invalidation_ref: UUID | None
    evidence_refs: list[DataRef]
    error: DataErrorModel | None


class DataSyncBatchView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    sync_job_id: UUID
    connection_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result: DataSyncResult


class DataSyncBatchPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[DataSyncBatchView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
