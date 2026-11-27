from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class NoticeStatus(StrEnum):
    PENDING_SCOPE = "PendingScope"
    SCOPE_CONFIRMED = "ScopeConfirmed"
    ASSIGNED = "Assigned"
    PARTIALLY_DISPOSED = "PartiallyDisposed"
    COMPLETED = "Completed"


NOTICE_STATUS_LABELS = {
    NoticeStatus.PENDING_SCOPE: "待确认范围",
    NoticeStatus.SCOPE_CONFIRMED: "范围已确认",
    NoticeStatus.ASSIGNED: "已分配处置",
    NoticeStatus.PARTIALLY_DISPOSED: "部分处置中",
    NoticeStatus.COMPLETED: "已完成",
}


class RecallFailureCode(StrEnum):
    UNAVAILABLE = "RECALL_RESOURCE_UNAVAILABLE"
    DENIED = "RECALL_SCOPE_DENIED"
    INVALID = "RECALL_INPUT_INVALID"
    CONFLICT = "RECALL_STATE_CONFLICT"
    TRACE_GAP = "RECALL_TRACE_GAP_UNRESOLVED"
    SCOPE_NOT_CONFIRMED = "RECALL_SCOPE_NOT_CONFIRMED"
    MODEL_UNAVAILABLE = "MODEL_ADAPTER_UNAVAILABLE"


class StoreTargetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_id: str = Field(min_length=1, max_length=64, pattern="\\S")
    store_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    assignee_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    target_qty: int = Field(ge=1)


class NoticeCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recall_number: str = Field(min_length=1, max_length=64, pattern="\\S")
    notice_version: str = Field(default="v1.0", min_length=1, max_length=32, pattern="\\S")
    product_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    sku: str = Field(min_length=1, max_length=64, pattern="\\S")
    batch_number: str = Field(min_length=1, max_length=64, pattern="\\S")
    has_trace_gap: bool = False
    trace_gap_detail: str = Field(default="已核查全部流向", min_length=1, max_length=2000)
    stores: list[StoreTargetInput] = Field(min_length=1, max_length=50)


class ResolveGapInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_basis: str = Field(min_length=1, max_length=4000, pattern="\\S")


class ScopeConfirmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    basis: str = Field(min_length=1, max_length=4000, pattern="\\S")


class TaskAssignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignee_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    deadline_at: str = Field(min_length=1, max_length=64, pattern="\\S")
    requirement: str = Field(min_length=1, max_length=2000, pattern="\\S")
    task_ids: list[str] | None = None


class DisposalRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disposed_qty: int = Field(ge=0)
    quarantined_qty: int = Field(ge=0)
    evidence_note: str = Field(min_length=1, max_length=2000, pattern="\\S")
    source_disposal_ref: str | None = Field(default=None, min_length=1, max_length=64)


class StoreTaskView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    recall_id: str
    store_id: str
    store_name: str
    assignee_id: str
    assignee_name: str
    target_qty: int
    disposed_qty: int
    quarantined_qty: int
    acceptance_status: str
    disposal_status: str
    source_disposal_ref: str | None
    evidence_note: str | None
    deadline_at: str
    requirement: str
    case_id: str | None
    updated_at: AwareDatetime


class NoticeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recall_id: str
    recall_number: str
    notice_version: str
    product_name: str
    sku: str
    batch_number: str
    affected_store_count: int
    pending_task_count: int
    completed_task_count: int
    has_trace_gap: bool
    trace_gap_detail: str
    scope_confirmed: bool
    scope_confirmed_by: str | None
    scope_confirmed_at: AwareDatetime | None
    scope_confirm_basis: str | None
    status: str
    status_label: str
    tasks: list[StoreTaskView]
    version: int
    created_at: AwareDatetime
    updated_at: AwareDatetime


class NoticePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[NoticeView]
    next_cursor: str | None = None
    total: int


class RecallAnalyzeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recall_id: str
    summary: str
    unresolved_gaps: list[str]
    model_run_id: str | None = None
    model_call_id: str | None = None
    model_version: str | None = None
