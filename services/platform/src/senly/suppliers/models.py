from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class SupplierStatus(StrEnum):
    VERIFIED = "已核查"
    PENDING_REVIEW = "待复核"


class ReviewDecision(StrEnum):
    CONFIRM = "确认当前记录"
    RETURN_FOR_SUPPLEMENT = "退回补充材料"
    DEFER = "暂缓处理"


class SubmissionStatus(StrEnum):
    PENDING = "待提交"
    SUBMITTED = "已提交"
    UNKNOWN = "结果未知"


class SuppliersFailureCode(StrEnum):
    UNAVAILABLE = "SUPPLIERS_RESOURCE_UNAVAILABLE"
    DENIED = "SUPPLIERS_SCOPE_DENIED"
    INVALID = "SUPPLIERS_INPUT_INVALID"
    CONFLICT = "SUPPLIERS_STATE_CONFLICT"
    EXPIRED = "SUPPLIERS_MATERIAL_EXPIRED"


class ProfileCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    archive_number: str = Field(min_length=1, max_length=64, pattern="\\S")
    material_count: int = Field(ge=0)
    qualification_expiry: str = Field(min_length=1, max_length=32, pattern="\\S")


class ProfileView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: str
    supplier_name: str
    archive_number: str
    material_count: int
    qualification_expiry: str
    status: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class ProfilePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ProfileView]
    next_cursor: str | None = None
    total: int


class MaterialCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    material_type: str = Field(min_length=1, max_length=64, pattern="\\S")
    material_version: str = Field(min_length=1, max_length=64, pattern="\\S")
    expiry: str = Field(min_length=1, max_length=32, pattern="\\S")
    check_result: str = Field(min_length=1, max_length=64, pattern="\\S")
    source_location: str = Field(min_length=1, max_length=200, pattern="\\S")
    extracted_value: str = Field(min_length=1, max_length=200, pattern="\\S")
    audited_value: str = Field(min_length=1, max_length=200, pattern="\\S")


class MaterialView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: str
    supplier_id: str
    supplier_name: str
    archive_number: str
    material_type: str
    material_version: str
    expiry: str
    check_result: str
    source_location: str
    extracted_value: str
    audited_value: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class MaterialPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MaterialView]
    next_cursor: str | None = None
    total: int


class ReviewCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    decision: ReviewDecision
    basis: str = Field(min_length=1, max_length=4000, pattern="\\S")


class ReviewView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_id: str
    supplier_id: str
    material_id: str
    decision: str
    basis: str
    reviewer_id: str
    reviewer_name: str
    reviewed_at: AwareDatetime


class SubmissionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    material_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    scope: str = Field(min_length=1, max_length=4000, pattern="\\S")
    condition: str = Field(min_length=1, max_length=4000, pattern="\\S")


class SubmissionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: str
    supplier_id: str
    supplier_name: str
    material_id: str
    material_version: str
    confirmant_name: str
    conclusion: str
    original_application: str
    request_number: str
    scope: str
    condition: str
    status: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class SubmissionContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: ProfileView
    material: MaterialView
    review: ReviewView | None
    submission: SubmissionView | None
