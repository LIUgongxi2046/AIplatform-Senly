from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .catalog_wire_models import (
    ApplicationKind as ApplicationKind,
)
from .catalog_wire_models import (
    ApplicationSchemaDocument as ApplicationSchemaDocument,
)
from .catalog_wire_models import (
    AssetContentInput as AssetContentInput,
)
from .catalog_wire_models import (
    AssetContentPage as AssetContentPage,
)
from .catalog_wire_models import (
    AssetContentView as AssetContentView,
)
from .catalog_wire_models import (
    AssetRevisionContentView as AssetRevisionContentView,
)
from .catalog_wire_models import (
    AssetRevisionCreateInput as AssetRevisionCreateInput,
)
from .catalog_wire_models import (
    AssetRevisionPage as AssetRevisionPage,
)
from .catalog_wire_models import (
    AssetRevisionPublishInput as AssetRevisionPublishInput,
)
from .catalog_wire_models import (
    AssetRevisionView as AssetRevisionView,
)
from .catalog_wire_models import (
    AssetValidationInput as AssetValidationInput,
)
from .catalog_wire_models import (
    AssetValidationView as AssetValidationView,
)
from .catalog_wire_models import (
    CatalogDependency as CatalogDependency,
)
from .catalog_wire_models import (
    CatalogDisableInput as CatalogDisableInput,
)
from .catalog_wire_models import (
    CatalogPublishInput as CatalogPublishInput,
)
from .catalog_wire_models import (
    CatalogReviewInput as CatalogReviewInput,
)
from .catalog_wire_models import (
    CatalogReviewState as CatalogReviewState,
)
from .catalog_wire_models import (
    CatalogStatus as CatalogStatus,
)
from .catalog_wire_models import (
    CatalogSubmitInput as CatalogSubmitInput,
)
from .catalog_wire_models import (
    Check as Check,
)
from .catalog_wire_models import (
    Decision as Decision,
)
from .catalog_wire_models import (
    EvidenceRef as EvidenceRef,
)
from .catalog_wire_models import (
    ItemsModel as ItemsModel,
)
from .catalog_wire_models import (
    ProjectCreateInput as ProjectCreateInput,
)
from .catalog_wire_models import (
    ProjectDefinition as ProjectDefinition,
)
from .catalog_wire_models import (
    ProjectDevelopmentState as ProjectDevelopmentState,
)
from .catalog_wire_models import (
    ProjectPage as ProjectPage,
)
from .catalog_wire_models import (
    ProjectPatchInput as ProjectPatchInput,
)
from .catalog_wire_models import (
    ProjectSort as ProjectSort,
)
from .catalog_wire_models import (
    ProjectTemplateBinding as ProjectTemplateBinding,
)
from .catalog_wire_models import (
    ProjectView as ProjectView,
)
from .catalog_wire_models import (
    ReleaseManifestView as ReleaseManifestView,
)
from .catalog_wire_models import (
    ReleasePointerView as ReleasePointerView,
)
from .catalog_wire_models import (
    RequiredPermission as RequiredPermission,
)
from .catalog_wire_models import (
    Status as Status,
)
from .workflow_feature_models import ChatflowFeatures
from .workflow_trigger_models import WorkflowTriggerDrafts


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


class ApplicationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ApplicationView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
