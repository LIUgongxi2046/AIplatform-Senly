from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class AssetStatus(Enum):
    Draft = "Draft"
    Validating = "Validating"
    ReviewPending = "ReviewPending"
    Published = "Published"
    Disabled = "Disabled"


class AssetRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class AllowedRole(RootModel[str]):
    root: Annotated[str, Field(max_length=128, min_length=1)]


class RequiredPermission(RootModel[str]):
    root: Annotated[str, Field(max_length=64, min_length=1)]


class Encoding(Enum):
    UTF8 = "UTF8"
    BASE64 = "BASE64"


class ValidationState(Enum):
    Pending = "Pending"
    Passed = "Passed"
    Failed = "Failed"
    Unknown = "Unknown"


class ReviewState(Enum):
    Draft = "Draft"
    PendingReview = "PendingReview"
    Approved = "Approved"
    Rejected = "Rejected"


class Format(Enum):
    JSON_PACKAGE = "JSON_PACKAGE"
    SKILL_MD = "SKILL_MD"
    TEMPLATE_MD = "TEMPLATE_MD"
    RESULT_MD = "RESULT_MD"


class Decision(Enum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class ResourceType(Enum):
    SKILL = "SKILL"
    CONTEXT_PROFILE = "CONTEXT_PROFILE"
    ARTIFACT = "ARTIFACT"


class Format1(Enum):
    JSON_PACKAGE = "JSON_PACKAGE"
    SKILL_MD = "SKILL_MD"
    TEMPLATE_MD = "TEMPLATE_MD"
    RESULT_MD = "RESULT_MD"
    ORIGINAL_FILE = "ORIGINAL_FILE"


class Status(Enum):
    Pending = "Pending"
    Ready = "Ready"
    Failed = "Failed"
    Unknown = "Unknown"


class OriginKind(Enum):
    SKILL = "SKILL"
    CONTEXT_PROFILE = "CONTEXT_PROFILE"
    ARTIFACT = "ARTIFACT"


class Status1(Enum):
    Pending = "Pending"
    Delivered = "Delivered"
    Received = "Received"
    Rejected = "Rejected"
    Failed = "Failed"


class ResultState(Enum):
    Known = "Known"
    Unknown = "Unknown"


class AssetDependency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class AssetError(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class SkillDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    allowed_roles: Annotated[list[AllowedRole], Field(min_length=1)]
    instruction_ref: UUID
    input_schema_ref: UUID
    output_schema_ref: UUID
    precondition_ref: UUID
    workflow_ref: UUID
    human_decision_ref: UUID
    tool_versions: list[AssetDependency]
    model_versions: list[AssetDependency]
    knowledge_manifest: UUID | None
    context_profile_ref: UUID
    required_permissions: list[RequiredPermission]
    budget_scope_id: UUID
    completion_rule: UUID
    exception_rule_ref: UUID
    output_template_ref: UUID
    supporting_files: list[UUID]
    business_evidence_refs: list[AssetRef]
    sample_refs: list[UUID]


class ContextProfileDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    allowed_roles: Annotated[list[AllowedRole], Field(min_length=1)]
    access_scope_ref: UUID
    resource_versions: list[AssetDependency]
    source_use_policy_ref: UUID
    freshness_policy_ref: UUID
    retention_policy_id: UUID
    citation_policy_ref: UUID
    sensitive_policy_ref: UUID
    task_state_policy_ref: UUID
    memory_policy_ref: UUID | None
    budget_scope_id: UUID
    max_context_tokens: Annotated[int, Field(ge=1)]
    output_reserved_tokens: Annotated[int, Field(ge=1)]


class AssetPackageFileDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Annotated[str, Field(max_length=512, min_length=1)]
    resource_id: UUID
    resource_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    media_type: Annotated[str, Field(max_length=128, min_length=1)]
    encoding: Encoding
    byte_length: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    license_ref: UUID


class AssetPackageFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Annotated[str, Field(max_length=512, min_length=1)]
    resource_id: UUID
    resource_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    media_type: Annotated[str, Field(max_length=128, min_length=1)]
    encoding: Encoding
    content: str
    byte_length: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    license_ref: UUID


class ContextProfilePackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format_version: Literal["1.0.0"]
    kind: Literal["CONTEXT_PROFILE"]
    source_environment_id: UUID
    source_organization_id: UUID
    profile_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner: UUID
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    definition: ContextProfileDefinition
    evaluation_ref: UUID | None
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    files: Annotated[list[AssetPackageFile], Field(min_length=1)]


class SkillView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    skill_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    asset_revision_id: UUID
    status: AssetStatus
    definition: SkillDefinition
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    manifest_ref: UUID | None
    evaluation_ref: UUID | None
    import_ref: UUID | None
    export_result_ref: Annotated[str | None, Field(min_length=1)]
    delivery_result_ref: Annotated[str | None, Field(min_length=1)]


class ContextProfileView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    profile_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    asset_revision_id: UUID
    status: AssetStatus
    definition: ContextProfileDefinition
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    manifest_ref: UUID | None
    evaluation_ref: UUID | None
    import_ref: UUID | None
    export_result_ref: Annotated[str | None, Field(min_length=1)]
    delivery_result_ref: Annotated[str | None, Field(min_length=1)]


class ArtifactView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    artifact_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    owner_id: UUID
    artifact_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    asset_revision_id: UUID
    status: AssetStatus
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    object_ref: UUID
    source_run_id: UUID
    template_ref: UUID | None
    source_refs: list[UUID]
    media_type: Annotated[str, Field(max_length=128, min_length=1)]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    retention_policy_id: UUID
    license_ref: UUID
    validation_state: ValidationState
    review_state: ReviewState
    review_ref: UUID | None
    export_result_ref: Annotated[str | None, Field(min_length=1)]
    delivery_result_ref: Annotated[str | None, Field(min_length=1)]


class SkillCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: SkillDefinition
    import_ref: UUID | None


class SkillPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: SkillDefinition | None = None


class ContextProfileCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ContextProfileDefinition
    import_ref: UUID | None


class ContextProfilePatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ContextProfileDefinition | None = None


class ArtifactCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_id: UUID | None
    artifact_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    object_ref: UUID
    source_run_id: UUID
    template_ref: UUID | None
    source_refs: list[UUID]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    retention_policy_id: UUID
    license_ref: UUID


class AssetPublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    review_ref: UUID
    evaluation_ref: UUID
    dependency_versions: list[AssetDependency]


class SkillExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    format: Format
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class ContextProfileExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    format: Literal["JSON_PACKAGE"]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class ArtifactExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    format: Literal["ORIGINAL_FILE"]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class AssetDeliverInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    artifact_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    run_id: UUID
    receiver_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class AssetReceiveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delivery_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    receiver_id: UUID
    decision: Decision
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]


class SkillPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[SkillView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ContextProfilePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ContextProfileView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ArtifactPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ArtifactView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class AssetErrorModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class SkillPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format_version: Literal["1.0.0"]
    kind: Literal["SKILL"]
    source_environment_id: UUID
    source_organization_id: UUID
    skill_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner: UUID
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    allowed_roles: Annotated[list[AllowedRole], Field(min_length=1)]
    instruction_ref: UUID
    input_schema_ref: UUID
    output_schema_ref: UUID
    precondition_ref: UUID
    workflow_ref: UUID
    human_decision_ref: UUID
    tool_versions: list[AssetDependency]
    model_versions: list[AssetDependency]
    knowledge_manifest: UUID | None
    context_profile_ref: UUID
    required_permissions: list[RequiredPermission]
    budget_scope_id: UUID
    completion_rule: UUID
    exception_rule_ref: UUID
    output_template_ref: UUID
    supporting_files: list[UUID]
    business_evidence_refs: list[AssetRef]
    sample_refs: list[UUID]
    evaluation_ref: UUID | None
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    context_profile: ContextProfilePackage
    entrypoint: Literal["SKILL.md"]
    files: Annotated[list[AssetPackageFile], Field(min_length=1)]


class AssetExportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    export_id: UUID
    resource_type: ResourceType
    resource_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    run_id: UUID
    job_id: UUID
    format: Format1
    status: Status
    object_ref: UUID | None
    media_type: Annotated[str | None, Field(max_length=128, min_length=1)]
    checksum: Annotated[str | None, Field(pattern="^[a-f0-9]{64}$")]
    result_ref: Annotated[str, Field(min_length=1)]
    error: AssetErrorModel | None


class AssetDeliveryReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    delivery_id: UUID
    origin_kind: OriginKind
    origin_resource_id: UUID
    origin_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    artifact_id: UUID
    artifact_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    run_id: UUID
    receiver_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    status: Status1
    result_state: ResultState
    source_receipt_ref: Annotated[str | None, Field(min_length=1)]
    delivered_at: AwareDatetime | None
    received_at: AwareDatetime | None
    received_by: UUID | None
    decision_ref: UUID | None
    evidence_refs: list[AssetRef]
    result_ref: Annotated[str, Field(min_length=1)]
    error: AssetErrorModel | None


class AssetDeliveryReceiptPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssetDeliveryReceipt]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ArtifactSourceBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_ref: UUID
    schema_id: AnyUrl
    schema_version: Annotated[str, Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")]
    content_checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class ArtifactDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_id: UUID
    artifact_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    object_ref: UUID
    source_run_id: UUID
    template_ref: UUID | None
    source_refs: list[UUID]
    source_bindings: list[ArtifactSourceBinding]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    retention_policy_id: UUID
    license_ref: UUID
    media_type: Annotated[str, Field(max_length=128, min_length=1)]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
