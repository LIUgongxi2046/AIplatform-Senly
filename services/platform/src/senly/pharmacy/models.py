from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    PENDING_REVIEW = "待复核"
    COMPLETED = "已完成"
    PENDING = "待处理"
    RETURNED = "退回补件"
    PAUSED = "暂停处理"
    PENDING_PROFESSIONAL = "待专业复核"
    ARCHIVED = "已归档"


class ReviewConclusion(StrEnum):
    VERSION_CONSISTENT = "资料版本一致"
    SUPPLEMENT_REQUIRED = "需补充资料"
    TRANSFER = "转交专业岗位"


class ReviewDecision(StrEnum):
    CONFIRM = "确认当前记录"
    RETURN_FOR_SUPPLEMENT = "退回补充材料"
    DEFER = "暂缓处理"


class PharmacyFailureCode(StrEnum):
    UNAVAILABLE = "PHARMACY_RESOURCE_UNAVAILABLE"
    DENIED = "PHARMACY_SCOPE_DENIED"
    INVALID = "PHARMACY_INPUT_INVALID"
    CONFLICT = "PHARMACY_STATE_CONFLICT"


class TaskCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_number: str = Field(min_length=1, max_length=64, pattern="\\S")
    subject: str = Field(min_length=1, max_length=200, pattern="\\S")
    purpose: str = Field(min_length=1, max_length=64, pattern="\\S")
    material_id: str | None = Field(default=None, max_length=64)
    pharmacist_id: str = Field(min_length=1, max_length=36, pattern="\\S")
    pharmacist_name: str = Field(min_length=1, max_length=200, pattern="\\S")


class MaterialCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    material_version: str = Field(min_length=1, max_length=64, pattern="\\S")
    kind: str = Field(min_length=1, max_length=32, pattern="\\S")
    scope: str = Field(min_length=1, max_length=200, pattern="\\S")
    source: str = Field(min_length=1, max_length=200, pattern="\\S")
    document_ref: str = Field(min_length=1, max_length=200, pattern="\\S")
    pharmacist_id: str = Field(min_length=1, max_length=36, pattern="\\S")
    pharmacist_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    version_status: str = Field(default="当前有效", min_length=1, max_length=32)
    conflict: str = Field(default="未发现版本冲突", min_length=1, max_length=200)


class TaskView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    task_number: str
    subject: str
    purpose: str
    material_id: str | None
    case_id: str | None = None
    pharmacist_id: str
    pharmacist_name: str
    status: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class TaskPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[TaskView]
    next_cursor: str | None = None
    total: int


class MaterialView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: str
    material_name: str
    material_version: str
    kind: str
    scope: str
    source: str
    document_ref: str
    pharmacist_id: str
    pharmacist_name: str
    version_status: str
    conflict: str
    extracted_fields: dict[str, Any] | None = None
    updated_at: AwareDatetime


class QueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_kind: str = Field(min_length=1, max_length=32)
    purpose: str = Field(min_length=1, max_length=64)
    query_text: str = Field(min_length=1, max_length=4000, pattern="\\S")


class QueryCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    detail: str
    passed: bool


class QueryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material: MaterialView | None
    task: TaskView | None
    checks: list[QueryCheck]


class ReviewCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    conclusion: ReviewConclusion
    decision: ReviewDecision
    basis: str = Field(min_length=1, max_length=4000, pattern="\\S")
    verified: bool
    transfer_position: str | None = Field(default=None, max_length=200)


class ReviewView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_id: str
    material_id: str
    task_id: str
    conclusion: str
    decision: str
    basis: str
    verified: bool
    transfer_position: str | None
    reviewer_id: str
    reviewer_name: str
    reviewed_at: AwareDatetime


class ReviewContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material: MaterialView
    task: TaskView
    review: ReviewView | None


class IntakeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=200, pattern="\\S")
    material_kind: Literal["商品说明书审核资料", "处方材料完整性记录"] = "处方材料完整性记录"
    document_id: UUID
    filename: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


class IntakeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: TaskView
    material: MaterialView
