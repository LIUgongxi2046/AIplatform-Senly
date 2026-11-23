from enum import Enum
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel

from .workflow_feature_models import ChatflowFeatures
from .workflow_trigger_models import WorkflowTriggerDrafts


class CatalogStatus(Enum):
    Draft = "Draft"
    Validating = "Validating"
    ReviewPending = "ReviewPending"
    Published = "Published"
    Disabled = "Disabled"


class CatalogReviewState(Enum):
    Draft = "Draft"
    PendingReview = "PendingReview"
    Approved = "Approved"
    Rejected = "Rejected"


class ApplicationKind(Enum):
    Prompt = "Prompt"
    Workflow = "Workflow"
    Chatflow = "Chatflow"
    CodeAgent = "CodeAgent"
    ExternalAgent = "ExternalAgent"


class ProjectDevelopmentState(Enum):
    DEVELOPING = "DEVELOPING"
    INTEGRATION_BLOCKED = "INTEGRATION_BLOCKED"
    READY_TO_RELEASE = "READY_TO_RELEASE"
    BUSINESS_REVIEW = "BUSINESS_REVIEW"
    RESTORED = "RESTORED"
    ACCEPTANCE = "ACCEPTANCE"
    EVALUATION_BLOCKED = "EVALUATION_BLOCKED"
    RUNNING = "RUNNING"
    BUILD_FAILED = "BUILD_FAILED"
    CANARY = "CANARY"


class ProjectSort(Enum):
    UPDATED_DESC = "UPDATED_DESC"
    NAME_ASC = "NAME_ASC"
    DEBUG_RUNS_DESC = "DEBUG_RUNS_DESC"


class RequiredPermission(RootModel[str]):
    root: Annotated[str, Field(max_length=64, min_length=1)]


class Status(Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class Decision(Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class CatalogDependency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class ProjectDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_domain_ref: UUID | None = None
    business_domain_label: Annotated[str | None, Field(min_length=1, max_length=128)] = None
    development_team: Annotated[str | None, Field(min_length=1, max_length=128)] = None
    description: Annotated[str | None, Field(min_length=1, max_length=2000)] = None
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    scope_ref: UUID
    processing_region: Annotated[str, Field(max_length=128, min_length=1)]
    budget_scope_id: UUID
    service_objective_ref: UUID
    onboarding_ref: UUID | None


class ApplicationInferencePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    primary_model: CatalogDependency
    standby_model: CatalogDependency
    temperature: Annotated[float, Field(ge=0, le=2)]
    max_output_tokens: Annotated[int, Field(ge=256, le=131072, strict=True)]
    timeout_seconds: Annotated[int, Field(ge=1, le=600, strict=True)]
    max_cost_cny: Annotated[str, Field(
        pattern=r"^(?:0\.(?:0[1-9]|[1-9][0-9])|[1-9][0-9]?\.[0-9]{2}|100\.00)$",
    )]


class ApplicationDependencyBindings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill: CatalogDependency
    knowledge: CatalogDependency
    read_tool: CatalogDependency
    tool_credential_ref: Annotated[str, Field(
        min_length=2, max_length=128, pattern=r"^[A-Za-z][A-Za-z0-9._:/-]+$",
    )]


class ApplicationDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ApplicationKind
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    configuration_revision_id: UUID
    input_schema_ref: UUID
    output_schema_ref: UUID
    dependency_versions: Annotated[list[CatalogDependency], Field(min_length=1)]
    required_permissions: list[RequiredPermission]
    budget_scope_id: UUID
    processing_region: Annotated[str, Field(max_length=128, min_length=1)]
    service_objective_ref: UUID
    channel_config_refs: list[UUID]
    sdk_compatibility_ref: UUID
    inference_policy: ApplicationInferencePolicy | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    dependency_bindings: ApplicationDependencyBindings | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    workflow_revision_ref: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    chatflow_features: ChatflowFeatures | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    workflow_triggers: WorkflowTriggerDrafts | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class ReleaseManifestView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    manifest_id: UUID
    application_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    dependency_versions: Annotated[list[CatalogDependency], Field(min_length=1)]
    dependency_digest: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    approved_evaluation_id: UUID
    review_ref: UUID
    content_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    published_at: AwareDatetime
    published_by: UUID


class ReleasePointerView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    application_id: UUID
    manifest_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: Status
    effective_at: AwareDatetime


class ProjectView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    project_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    owner_display_name: str | None = None
    creator_display_name: str | None = None
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ProjectDefinition
    status: CatalogStatus
    development_state: ProjectDevelopmentState | None = None
    development_blocked: bool | None = None
    debug_run_count: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")] = None
    review_state: CatalogReviewState
    review_ref: UUID | None
    evaluation_ref: UUID | None
    release_refs: list[UUID]


class ApplicationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    application_id: UUID
    project_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ApplicationDefinition
    configuration_checksum: Annotated[str | None, Field(pattern="^[a-f0-9]{64}$")] = None
    evaluation_manifest_id: UUID | None = None
    status: CatalogStatus
    review_state: CatalogReviewState
    review_ref: UUID | None
    evaluation_ref: UUID | None
    release_pointer: ReleasePointerView | None


class AssetRevisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    asset_revision_id: UUID
    asset_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    content_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    status: CatalogStatus
    review_state: CatalogReviewState
    review_ref: UUID | None
    evaluation_ref: UUID | None
    manifest_ref: UUID | None


class ProjectTemplateBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    project_revision: Annotated[str, Field(pattern="^[1-9][0-9]{0,18}$")]
    application_id: UUID
    application_revision: Annotated[str, Field(pattern="^[1-9][0-9]{0,18}$")]


class ProjectCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    definition: ProjectDefinition
    template: ProjectTemplateBinding | None = None


class ProjectPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ProjectDefinition | None = None


class ApplicationCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    definition: ApplicationDefinition


class ApplicationPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ApplicationDefinition | None = None


class AssetRevisionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID | None
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    content_ref: UUID


class CatalogReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evaluation_ref: UUID
    decision: Decision
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]


class CatalogDisableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    effective_at: AwareDatetime
    open_work_snapshot_ref: UUID
    handoff_ref: UUID | None


class ProjectPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ProjectView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ApplicationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ApplicationView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class AssetRevisionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssetRevisionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ItemsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class CatalogSubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evaluation_ref: UUID | None
    dependency_versions: list[ItemsModel]


class CatalogPublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evaluation_id: UUID
    dependency_versions: Annotated[list[ItemsModel], Field(min_length=1)]
    review_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class AssetRevisionPublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    review_ref: UUID
    evaluation_ref: UUID
    dependency_versions: list[ItemsModel]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class AssetContentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    content: Annotated[dict[str, Any], Field(min_length=1)]


class Check(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class AssetContentView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    content_id: UUID
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    schema_ref: Annotated[str, Field(max_length=256, min_length=1)]
    content: Annotated[dict[str, Any], Field(min_length=1)]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    created_at: AwareDatetime
    created_by: UUID


class AssetContentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssetContentView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class AssetValidationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    validation_id: UUID
    asset_revision_id: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    checks: Annotated[list[Check], Field(min_length=1)]
    dependency_versions: list[ItemsModel]
    passed: bool
    created_at: AwareDatetime
    created_by: UUID


class AssetRevisionContentView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: AssetRevisionView
    content: AssetContentView


class AssetValidationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    dependency_versions: list[ItemsModel]
