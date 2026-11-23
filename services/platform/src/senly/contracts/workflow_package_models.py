from typing import Annotated, Literal
from uuid import UUID

from pydantic import UUID4, BaseModel, ConfigDict, Field, JsonValue

from .catalog_models import CatalogDependency
from .workflow_feature_models import ChatflowFeatures, EmptyPackageFeatures
from .workflow_models import WorkflowGraph, WorkflowLabel, WorkflowMode, WorkflowVariable
from .workflow_trigger_models import WorkflowTriggerDraft, WorkflowTriggerDrafts

PACKAGE_CREDENTIAL_MARKER = "UNBOUND"
type PackageVariables = Annotated[list[WorkflowVariable], Field(max_length=100)]


class WorkflowPackageApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID | None = None
    name: WorkflowLabel
    mode: WorkflowMode


class WorkflowPackageContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    graph: WorkflowGraph
    input_variables: PackageVariables = Field(default_factory=list[WorkflowVariable])
    environment_variables: PackageVariables = Field(default_factory=list[WorkflowVariable])
    conversation_variables: PackageVariables = Field(default_factory=list[WorkflowVariable])
    system_variables: PackageVariables = Field(default_factory=list[WorkflowVariable])
    dependencies: list[CatalogDependency]
    triggers: WorkflowTriggerDrafts = Field(default_factory=list[WorkflowTriggerDraft])
    observability: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    features: ChatflowFeatures | EmptyPackageFeatures = Field(default_factory=EmptyPackageFeatures)
    settings: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])


class WorkflowPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["senly-workflow"]
    version: Literal["1.0", "2.0"]
    app: WorkflowPackageApplication
    workflow: WorkflowPackageContent


class LegacyDependencyReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["tool", "model", "knowledge", "skill"]
    name: WorkflowLabel
    source_version: WorkflowLabel
    binding: CatalogDependency | None


class LegacyWorkflowPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["logicflow"] = "logicflow"
    package: WorkflowPackage | None
    dependency_review: list[LegacyDependencyReview]
    issues: list[str]


class WorkflowPackageReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    package: WorkflowPackage
    reviewed: Literal[True]
    credential_bindings: Annotated[dict[str, UUID], Field(max_length=100)]


class WorkflowPackageCopy(WorkflowPackageReplacement):
    application_id: UUID4
    name: WorkflowLabel
