from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class AcceptanceState(StrEnum):
    DRAFT = "Draft"
    RUNNING = "Running"
    REVIEW_PENDING = "ReviewPending"
    PASSED = "Passed"
    CONDITIONAL = "Conditional"
    REJECTED = "Rejected"
    BLOCKED = "Blocked"


class ItemState(StrEnum):
    PASSED = "Passed"
    FAILED = "Failed"
    NOT_RUN = "NOT_RUN"
    PENDING_REVIEW = "PendingReview"
    BLOCKED = "Blocked"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Independence(StrEnum):
    INDEPENDENT = "Independent"
    ASSISTED = "Assisted"
    SHARED_ACCOUNT = "SharedAccount"
    UNKNOWN = "Unknown"
    NOT_RUN = "NOT_RUN"


class HandoverState(StrEnum):
    DRAFT = "Draft"
    RUNNING = "Running"
    REVIEW_PENDING = "ReviewPending"
    RECEIVED = "Received"
    REJECTED = "Rejected"
    BLOCKED = "Blocked"


class SupportTerm(StrEnum):
    FIXED_TERM = "FIXED_TERM"
    ONGOING = "ONGOING"


STATE_LABELS = {
    AcceptanceState.DRAFT: "草稿",
    AcceptanceState.RUNNING: "执行中",
    AcceptanceState.REVIEW_PENDING: "待复核",
    AcceptanceState.PASSED: "已通过",
    AcceptanceState.CONDITIONAL: "有条件通过",
    AcceptanceState.REJECTED: "已退回",
    AcceptanceState.BLOCKED: "已阻断",
}

ITEM_LABELS = {
    ItemState.PASSED: "通过",
    ItemState.FAILED: "失败",
    ItemState.NOT_RUN: "待执行",
    ItemState.PENDING_REVIEW: "待复核",
    ItemState.BLOCKED: "阻塞",
    ItemState.NOT_APPLICABLE: "不适用",
}

HANDOVER_LABELS = {
    HandoverState.DRAFT: "草稿",
    HandoverState.RUNNING: "执行中",
    HandoverState.REVIEW_PENDING: "待复核",
    HandoverState.RECEIVED: "已接收",
    HandoverState.REJECTED: "已退回",
    HandoverState.BLOCKED: "已阻断",
}


class AcceptanceFailureCode(StrEnum):
    UNAVAILABLE = "ACCEPTANCE_RESOURCE_UNAVAILABLE"
    CONFLICT = "ACCEPTANCE_VERSION_CONFLICT"
    DENIED = "ACCEPTANCE_SCOPE_DENIED"
    INVALID = "ACCEPTANCE_INPUT_INVALID"
    DEPENDENCY = "ACCEPTANCE_DEPENDENCY_BLOCKED"


class AcceptanceCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    scene_title: str = Field(min_length=1, max_length=200, pattern="\\S")
    name: str = Field(min_length=1, max_length=200, pattern="\\S")
    approved_scope: str = Field(min_length=1, max_length=4000, pattern="\\S")
    config_version: str = Field(min_length=1, max_length=64, pattern="\\S")
    fixed_count: int = Field(ge=0)
    target_environment: str = Field(min_length=1, max_length=32, pattern="\\S")
    task_set_source: str = Field(min_length=1, max_length=4000, pattern="\\S")
    expected_conditions: str = Field(min_length=1, max_length=4000, pattern="\\S")
    approved_scope_ref: UUID | None = None


class AcceptanceReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_decision: str = Field(min_length=1, max_length=32, pattern="\\S")
    result_diff: str = Field(min_length=1, max_length=4000, pattern="\\S")
    evidence_ref: str = Field(min_length=1, max_length=200, pattern="\\S")
    handling_basis: str = Field(min_length=1, max_length=4000, pattern="\\S")
    remaining_conditions: str | None = Field(default=None, max_length=4000)


class VerificationItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str | None = None
    assertion: str = Field(min_length=1, max_length=4000, pattern="\\S")
    requested_result: ItemState
    actual_result_ref: str | None = Field(default=None, max_length=200)
    evidence_refs: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=4000)
    independence: Independence = Independence.NOT_RUN


class VerificationItemsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[VerificationItemInput] = Field(min_length=1)


class HandoverCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receiver_team: str = Field(min_length=1, max_length=4000, pattern="\\S")
    asset_package: str = Field(min_length=1, max_length=4000, pattern="\\S")
    independent_operations: str = Field(min_length=1, max_length=4000, pattern="\\S")
    support_term: SupportTerm
    support_ends_at: AwareDatetime | None = None
    evidence_ref: str = Field(min_length=1, max_length=200, pattern="\\S")
    handling_basis: str = Field(min_length=1, max_length=4000, pattern="\\S")


class AcceptanceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acceptance_id: str
    version: str
    scene_id: str
    scene_title: str
    name: str
    approved_scope: str
    approved_scope_ref: UUID | None = None
    owner_id: str
    owner_name: str
    config_version: str
    fixed_count: int
    target_environment: str
    task_set_source: str
    expected_conditions: str
    review_decision: str | None
    result_diff: str | None
    evidence_ref: str | None
    handling_basis: str | None
    state: str
    state_label: str
    full_scope_received: bool
    remaining_conditions: str | None
    created_at: AwareDatetime
    created_by: str
    updated_at: AwareDatetime


class AcceptancePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AcceptanceView]
    next_cursor: str | None = None


class VerificationItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str
    acceptance_id: str
    version: str
    assertion: str
    requested_result: str
    requested_result_label: str
    actual_result_ref: str | None
    evidence_refs: list[str]
    notes: str | None
    independence: str
    recorded_by: str
    recorded_at: AwareDatetime


class VerificationItemPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[VerificationItemView]
    next_cursor: str | None = None
    original_denominator: int


class HandoverView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    handover_id: str
    acceptance_id: str
    version: str
    receiver_team: str
    asset_package: str
    independent_operations: str
    support_term: str
    support_ends_at: AwareDatetime | None
    evidence_ref: str
    handling_basis: str
    state: str
    state_label: str
    created_at: AwareDatetime
    created_by: str
    updated_at: AwareDatetime
