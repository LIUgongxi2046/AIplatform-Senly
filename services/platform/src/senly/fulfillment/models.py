from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class SubmissionState(StrEnum):
    PREPARED = "Prepared"
    SUBMITTING = "Submitting"
    ACCEPTED = "Accepted"
    UNKNOWN = "Unknown"
    REJECTED = "Rejected"
    FAILED = "Failed"


class DocumentState(StrEnum):
    PENDING_OUTBOUND = "PendingOutbound"
    SHIPPED = "Shipped"
    PARTIALLY_RECEIVED = "PartiallyReceived"
    RECEIVED = "Received"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class FulfillmentStatus(StrEnum):
    PENDING = "Pending"
    SHIPPED = "Shipped"
    PARTIALLY_RECEIVED = "PartiallyReceived"
    RECEIVED = "Received"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"
    DIFFERENCED = "Differenced"


class DifferenceKind(StrEnum):
    QUANTITY = "Quantity"
    QUALITY = "Quality"
    CANCEL = "Cancel"


class DifferenceStatus(StrEnum):
    PENDING = "Pending"
    IN_REVIEW = "InReview"
    RESOLVED = "Resolved"
    REJECTED = "Rejected"


class AcceptanceDecision(StrEnum):
    ACCEPTED = "Accepted"
    DEFERRED = "Deferred"


SUBMISSION_LABELS = {
    SubmissionState.PREPARED: "待提交",
    SubmissionState.SUBMITTING: "提交中",
    SubmissionState.ACCEPTED: "已接收",
    SubmissionState.UNKNOWN: "结果未知",
    SubmissionState.REJECTED: "已拒绝",
    SubmissionState.FAILED: "提交失败",
}
DOCUMENT_LABELS = {
    DocumentState.PENDING_OUTBOUND: "待出库",
    DocumentState.SHIPPED: "运输中",
    DocumentState.PARTIALLY_RECEIVED: "部分签收",
    DocumentState.RECEIVED: "已签收",
    DocumentState.COMPLETED: "已完成",
    DocumentState.CANCELLED: "已取消",
}
FULFILLMENT_LABELS = {
    FulfillmentStatus.PENDING: "待执行",
    FulfillmentStatus.SHIPPED: "运输中",
    FulfillmentStatus.PARTIALLY_RECEIVED: "部分签收",
    FulfillmentStatus.RECEIVED: "已签收",
    FulfillmentStatus.COMPLETED: "已完成",
    FulfillmentStatus.CANCELLED: "已取消",
    FulfillmentStatus.DIFFERENCED: "存在差异",
}
DIFFERENCE_LABELS = {
    DifferenceKind.QUANTITY: "数量差异",
    DifferenceKind.QUALITY: "质量差异",
    DifferenceKind.CANCEL: "撤销申请",
}
DIFFERENCE_STATUS_LABELS = {
    DifferenceStatus.PENDING: "待处理",
    DifferenceStatus.IN_REVIEW: "处理中",
    DifferenceStatus.RESOLVED: "已处理",
    DifferenceStatus.REJECTED: "已退回",
}
ACCEPTANCE_LABELS = {
    AcceptanceDecision.ACCEPTED: "已接收",
    AcceptanceDecision.DEFERRED: "暂缓接收",
}


class CheckView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1, max_length=100)]
    detail: Annotated[str, Field(min_length=1, max_length=500)]
    passed: bool


class SourceDocumentView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: str
    document_number: str
    source_system: str
    source_event_id: str
    source_version: str
    state: DocumentState
    state_label: str
    quantity: str
    unit: str
    issued_at: AwareDatetime


class ReceiptCheckView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1, max_length=100)]
    passed: bool
    detail: Annotated[str, Field(min_length=1, max_length=500)]


class ReceiptEvidenceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str
    request_id: str
    document_id: str | None
    source_event_id: str
    request_number: str
    input_summary: str
    output_summary: str
    result_at: AwareDatetime
    checks: list[ReceiptCheckView]
    passed_count: int
    total_count: int
    integrity_state: str
    integrity_label: str
    evidence_ref: str


class SubmissionView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: str
    organization_id: str
    request_id: str | None
    request_number: str
    version: str
    created_at: AwareDatetime | None
    created_by: str | None
    updated_at: AwareDatetime | None
    state: SubmissionState
    state_label: str
    case_id: str
    case_number: str
    approval_id: str
    approval_number: str
    approval_status: str
    approval_status_label: str
    approval_parameter_digest: str
    approval_valid_until: AwareDatetime
    approval_decided_at: AwareDatetime
    approver_id: str
    approver_name: str
    sku: str
    product_name: str
    store_id: str
    store_name: str
    quantity: str
    unit: str
    unit_price: str
    amount: str
    current_stock: str
    current_stock_unit: str
    stock_source_version: str
    idempotency_key: str
    parameter_digest: str
    attempt_count: int
    run_ref: str | None
    submitted_at: AwareDatetime | None
    last_error_code: str | None
    last_error_message: str | None
    checks: list[CheckView]
    can_submit: bool
    duplicate: bool
    document: SourceDocumentView | None
    latest_receipt: ReceiptEvidenceView | None


class ExecutionEventView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    sequence: str
    kind: str
    title: str
    detail: str
    state_label: str
    occurred_at: AwareDatetime
    actor_id: str
    source_event_id: str | None
    source_version: str | None
    applied: bool
    evidence_ref: str | None


class ExecutionRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: SubmissionView
    events: list[ExecutionEventView]
    receipt: ReceiptEvidenceView | None


class DifferenceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    difference_id: str
    difference_number: str
    kind: DifferenceKind
    kind_label: str
    quantity: str
    unit: str
    reason: str
    status: DifferenceStatus
    status_label: str
    responsible_id: str
    responsible_name: str
    created_at: AwareDatetime
    resolved_at: AwareDatetime | None
    source_flow: str


class FulfillmentEventView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    source_event_id: str
    source_version: str
    kind: str
    kind_label: str
    shipped_quantity: str | None
    received_quantity: str | None
    occurred_at: AwareDatetime
    detail: str
    applied: bool
    ignore_reason: str | None


class FulfillmentView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: str
    organization_id: str
    fulfillment_id: str
    version: str
    fulfillment_number: str
    request_id: str | None
    document_id: str | None
    document_number: str
    case_id: str | None
    case_number: str | None
    sku: str
    product_name: str
    store_id: str
    store_name: str
    warehouse: str
    unit: str
    ordered_quantity: str
    shipped_quantity: str
    received_quantity: str
    status: FulfillmentStatus
    status_label: str
    quality_state: str
    quality_label: str
    quality_note: str | None
    expected_arrival: AwareDatetime | None
    source_version: str
    source_system: str
    responsible_id: str
    responsible_name: str
    cancel_requested: bool
    open_difference_count: int
    created_at: AwareDatetime
    updated_at: AwareDatetime
    last_event_at: AwareDatetime
    differences: list[DifferenceView]
    events: list[FulfillmentEventView]
    can_receive: bool
    can_apply_difference: bool


class FulfillmentPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[FulfillmentView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class PartialCompletionPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[FulfillmentView]
    pending_items: list[str]
    as_of: AwareDatetime


class AcceptanceRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    acceptance_id: str
    run_ref: str
    request_id: str | None
    decision: AcceptanceDecision
    decision_label: str
    reason: str
    evidence: list[str]
    confirmed_by: str
    confirmed_name: str
    created_at: AwareDatetime


class BusinessAcceptanceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_ref: str
    execution_state: str | None
    execution_label: str
    business_state: str | None
    business_label: str
    metering_state: str | None
    metering_label: str
    audit_state: str | None
    audit_label: str
    not_available_reason: str | None
    request: SubmissionView | None
    acceptance: AcceptanceRecordView | None
    evidence_refs: list[str]
    can_confirm: bool


class RecoveryRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str
    subject_type: str
    subject_id: str
    reason: str
    result: str
    actor_id: str
    actor_name: str
    created_at: AwareDatetime


class DuplicateCheckView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: SubmissionView
    documents: list[SourceDocumentView]
    events: list[ExecutionEventView]
    same_key_count: int
    write_attempts: int
    duplicate: bool
    records: list[RecoveryRecordView]


class BusinessObjectPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[SubmissionView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class SubmissionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_number: Annotated[str, Field(min_length=1, max_length=32)]
    approval_id: str
    approval_parameter_digest: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    verified: bool
    run_ref: Annotated[str | None, Field(max_length=64)] = None


class SubmissionQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class FulfillmentCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_number: Annotated[str, Field(min_length=1, max_length=64)]
    warehouse: Annotated[str, Field(min_length=1, max_length=200)]
    ordered_quantity: Annotated[Decimal, Field(gt=0)]
    expected_arrival: AwareDatetime | None = None
    responsible_id: str
    responsible_name: Annotated[str, Field(min_length=1, max_length=200)]
    source_system: Annotated[str, Field(min_length=1, max_length=64)]


class ReceiptCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    received_quantity: Annotated[Decimal, Field(ge=0)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    verified: bool
    quality_state: Annotated[str | None, Field(max_length=24)] = None
    quality_note: Annotated[str | None, Field(max_length=2000)] = None
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class DifferenceCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: DifferenceKind
    quantity: Annotated[Decimal, Field(ge=0)]
    unit: Annotated[str, Field(min_length=1, max_length=16)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    verified: bool
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]

    @model_validator(mode="after")
    def validate_quantity(self) -> "DifferenceCreateInput":
        if self.kind is not DifferenceKind.CANCEL and self.quantity <= 0:
            raise ValueError("数量或质量差异必须填写大于零的数量")
        return self


class SourceEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_event_id: Annotated[str, Field(min_length=1, max_length=64)]
    source_version: Annotated[int, Field(ge=1)]
    kind: Literal["shipped", "received", "completed", "cancelled"]
    shipped_quantity: Annotated[Decimal | None, Field(ge=0)] = None
    received_quantity: Annotated[Decimal | None, Field(ge=0)] = None
    occurred_at: AwareDatetime
    detail: Annotated[str, Field(min_length=1, max_length=2000)]
    source_system: Annotated[str, Field(min_length=1, max_length=64)]
    quality_state: Annotated[str | None, Field(max_length=24)] = None
    quality_note: Annotated[str | None, Field(max_length=2000)] = None
    payload: dict[str, object] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_quantities(self) -> "SourceEventInput":
        if self.kind in ("shipped", "received") and self.received_quantity is None and (
            self.shipped_quantity is None
        ):
            raise ValueError("发运或签收事件需要数量")
        return self


class AcceptanceCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_ref: Annotated[str, Field(min_length=1, max_length=64)]
    request_id: str
    decision: AcceptanceDecision
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    verified: bool


class RecoveryRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    verified: bool
