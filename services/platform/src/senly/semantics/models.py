from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class MetricStatus(StrEnum):
    DRAFT = "Draft"
    PUBLISHED = "Published"
    DISABLED = "Disabled"


class MappingStatus(StrEnum):
    PENDING_VERIFICATION = "PendingVerification"
    VERIFIED = "Verified"
    PUBLISHED = "Published"


METRIC_STATUS_LABELS = {
    MetricStatus.DRAFT: "草稿",
    MetricStatus.PUBLISHED: "已发布",
    MetricStatus.DISABLED: "已停用",
}

MAPPING_STATUS_LABELS = {
    MappingStatus.PENDING_VERIFICATION: "待核验",
    MappingStatus.VERIFIED: "已核验",
    MappingStatus.PUBLISHED: "已发布",
}


class SemanticsFailureCode(StrEnum):
    UNAVAILABLE = "SEMANTICS_RESOURCE_UNAVAILABLE"
    CONFLICT = "SEMANTICS_VERSION_CONFLICT"
    DENIED = "SEMANTICS_SCOPE_DENIED"
    INVALID = "SEMANTICS_INPUT_INVALID"
    IDENTIFIER_CONFLICT = "SEMANTICS_IDENTIFIER_CONFLICT"


class MetricCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    identifier: str = Field(min_length=1, max_length=64, pattern="\\S")
    formula: str = Field(min_length=1, max_length=4000, pattern="\\S")
    dimensions: str = Field(min_length=1, max_length=4000, pattern="\\S")
    unit: str = Field(min_length=1, max_length=64, pattern="\\S")
    currency: str = Field(min_length=1, max_length=16, pattern="\\S")
    time_boundary: str = Field(min_length=1, max_length=2000, pattern="\\S")
    timezone: str = Field(min_length=1, max_length=64, pattern="\\S")
    owner_id: str = Field(min_length=1, max_length=36, pattern="\\S")
    owner_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    source_ref: str = Field(min_length=1, max_length=200, pattern="\\S")
    source_version: str = Field(min_length=1, max_length=64, pattern="\\S")
    calculation_scope: str = Field(min_length=1, max_length=4000, pattern="\\S")


class MetricPatchInput(MetricCreateInput):
    pass


class MetricView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_id: str
    version: str
    name: str
    identifier: str
    formula: str
    dimensions: str
    unit: str
    currency: str
    time_boundary: str
    timezone: str
    owner_id: str
    owner_name: str
    source_ref: str
    source_version: str
    calculation_scope: str
    status: str
    status_label: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class MetricPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MetricView]
    next_cursor: str | None = None
    total: int


class MappingCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    identifier: str = Field(min_length=1, max_length=64, pattern="\\S")
    source_id: str = Field(min_length=1, max_length=200, pattern="\\S")
    unified_id: str = Field(min_length=1, max_length=200, pattern="\\S")
    unit_rule: str = Field(min_length=1, max_length=64, pattern="\\S")
    constraint_text: str = Field(min_length=1, max_length=4000, pattern="\\S")
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None = None
    source_ref: str = Field(min_length=1, max_length=200, pattern="\\S")
    source_version: str = Field(min_length=1, max_length=64, pattern="\\S")
    owner_id: str = Field(min_length=1, max_length=36, pattern="\\S")
    owner_name: str = Field(min_length=1, max_length=200, pattern="\\S")


class MappingView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping_id: str
    version: str
    name: str
    identifier: str
    source_id: str
    unified_id: str
    unit_rule: str
    constraint_text: str
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    source_ref: str
    source_version: str
    status: str
    status_label: str
    owner_id: str
    owner_name: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class MappingPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MappingView]
    next_cursor: str | None = None
    total: int


class DirectoryItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: str
    kind: str
    kind_label: str
    name: str
    identifier: str
    unit: str
    constraint_text: str
    source_version: str
    owner_name: str
    version: str
    status: str
    status_label: str


class DirectoryPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[DirectoryItemView]
    next_cursor: str | None = None
    total: int


class PublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class DisableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")
    impact_snapshot: str = Field(min_length=1, max_length=2000, pattern="\\S")
