# 依据model-export.schema.json生成预览，通过文件编辑工具维护。
from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class ModelExportVersion(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class Status(Enum):
    Draft = "Draft"
    Verified = "Verified"
    Enabled = "Enabled"
    Retiring = "Retiring"
    Disabled = "Disabled"


class VerificationState(Enum):
    NOT_RUN = "NOT_RUN"
    Pending = "Pending"
    Passed = "Passed"
    Failed = "Failed"
    Unknown = "Unknown"


class ModelDirectoryExportHistory(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    basis: Annotated[str, Field(max_length=200, min_length=1)]
    prior_versions: list[ModelExportVersion]
    note: Annotated[str | None, Field(max_length=1000)]
    backfilled: bool


class ModelId(RootModel[UUID]):
    root: UUID


class Version(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class Capability(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[str, Field(max_length=64, min_length=1)]
    input_schema_ref: UUID
    output_schema_ref: UUID
    limits_ref: UUID


class Definition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    provider: Annotated[str, Field(max_length=100, min_length=1)]
    model_version: Annotated[str, Field(max_length=200, min_length=1)]
    endpoint_ref: UUID
    region: Annotated[str, Field(max_length=100, min_length=1)]
    credential_ref: UUID
    auth_policy_ref: UUID
    capabilities: Annotated[list[Capability], Field(min_length=1)]
    input_limits_ref: UUID
    output_limits_ref: UUID
    usage_schema_ref: UUID
    usage_mapping_ref: UUID
    pricing_version: UUID
    native_unit: Annotated[str, Field(max_length=32, min_length=1)]
    data_policy_ref: UUID
    retention_policy_id: UUID
    service_objective_ref: UUID
    timeout_ms: Annotated[int, Field(ge=1)]


class ExitPlan(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    effective_at: AwareDatetime
    existing_run_set_ref: UUID
    continuation_policy_ref: UUID
    owner_id: UUID
    decision_ref: UUID


class DefinitionModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    provider: Annotated[str, Field(max_length=100, min_length=1)]
    model_version: Annotated[str, Field(max_length=200, min_length=1)]
    endpoint_ref: UUID
    region: Annotated[str, Field(max_length=100, min_length=1)]
    credential_ref: UUID
    auth_policy_ref: UUID
    capabilities: Annotated[list[Capability], Field(min_length=1)]
    input_limits_ref: UUID
    output_limits_ref: UUID
    usage_schema_ref: UUID
    usage_mapping_ref: UUID
    pricing_version: UUID
    native_unit: Annotated[str, Field(max_length=32, min_length=1)]
    data_policy_ref: UUID
    retention_policy_id: UUID
    service_objective_ref: UUID
    timeout_ms: Annotated[int, Field(ge=1)]


class ActiveConfiguration(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: DefinitionModel
    verification_ref: UUID
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    activated_at: AwareDatetime
    activated_by: UUID


class Document(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    model_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: Definition
    status: Status
    verification_state: VerificationState
    verification_ref: UUID | None
    verification_revision: Version | None
    active_configuration: ActiveConfiguration | None
    exit_plan: ExitPlan | None
    last_access_request_ref: UUID | None
    impact_snapshot_ref: UUID | None


class ModelDirectoryExportModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    model_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    document: Document


class ModelDirectoryExportResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    export_id: UUID
    snapshot_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    scope_version: Annotated[int, Field(ge=1)]
    as_of: AwareDatetime
    watermark: Annotated[int, Field(ge=0)]
    filters: dict[str, str | None]
    purpose: Annotated[str, Field(max_length=200, min_length=1)]
    generated_at: AwareDatetime
    models: list[ModelDirectoryExportModel]
    history: ModelDirectoryExportHistory
