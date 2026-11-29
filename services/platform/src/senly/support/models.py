from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TicketStatus(StrEnum):
    PROCESSING = "Processing"
    PENDING_REPLY = "PendingReply"
    COMPLETED = "Completed"
    PENDING = "Pending"
    CROSS_DEPARTMENT = "CrossDepartment"
    AUTHORIZATION_PENDING = "AuthorizationPending"
    FINANCE_PENDING = "FinancePending"


class ReplyState(StrEnum):
    DRAFT = "Draft"
    SENT = "Sent"


class ReceiptState(StrEnum):
    PENDING = "Pending"
    RECEIVED = "Received"
    UNKNOWN = "Unknown"


TICKET_STATUS_LABELS = {
    TicketStatus.PROCESSING: "处理中",
    TicketStatus.PENDING_REPLY: "待回复",
    TicketStatus.COMPLETED: "已完成",
    TicketStatus.PENDING: "待处理",
    TicketStatus.CROSS_DEPARTMENT: "跨部门处理中",
    TicketStatus.AUTHORIZATION_PENDING: "授权待补充",
    TicketStatus.FINANCE_PENDING: "待财务回执",
}

REPLY_STATE_LABELS = {
    ReplyState.DRAFT: "草稿",
    ReplyState.SENT: "已发送",
}

RECEIPT_STATE_LABELS = {
    ReceiptState.PENDING: "等待回执",
    ReceiptState.RECEIVED: "已收到回执",
    ReceiptState.UNKNOWN: "回执未知",
}


class OrderFact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: Annotated[str, Field(min_length=1, max_length=200)]
    value: Annotated[str, Field(min_length=1, max_length=2000)]


class OrderFactSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_version: Annotated[str, Field(min_length=1, max_length=64)]
    data_as_of: datetime
    valid_until: datetime
    items: list[OrderFact]


class TicketSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: UUID
    ticket_number: str
    subject: str
    member_name: str
    assignee_id: UUID
    assignee_name: str
    status: str
    status_label: str
    channel: str
    order_number: str | None
    updated_at: datetime


class TicketPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[TicketSummaryView]
    next_cursor: str | None
    total: int
    as_of: datetime


class TicketEventView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    sequence: int
    kind: str
    title: str
    detail: str
    occurred_at: datetime
    actor_id: UUID


class CitedFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    value: str


class ReplyView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply_id: UUID
    reply_number: str
    ticket_id: UUID
    content: str
    basis: str
    facts: list[CitedFact]
    state: str
    state_label: str
    decision: str | None
    decision_label: str | None
    review_reason: str | None
    channel_request_id: str | None
    receipt_state: str | None
    receipt_label: str | None
    receipt: dict[str, str] | None
    version: str
    created_at: datetime
    updated_at: datetime
    confirmed_by: UUID | None
    confirmed_at: datetime | None
    sent_at: datetime | None
    can_edit: bool
    can_confirm: bool


class TicketView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: UUID
    ticket_number: str
    subject: str
    member_name: str
    assignee_id: UUID
    assignee_name: str
    order_id: str | None
    order_number: str | None
    channel: str
    status: str
    status_label: str
    order_facts: list[CitedFact]
    order_facts_version: str | None
    order_facts_as_of: datetime | None
    order_facts_valid_until: datetime | None
    events: list[TicketEventView]
    latest_reply: ReplyView | None
    version: str
    updated_at: datetime
    can_reply: bool


class ReplyCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, Field(min_length=1)]
    basis: Annotated[str, Field(min_length=1)]
    facts: Annotated[list[CitedFact], Field(min_length=0, max_length=40)]


class ReplyConfirmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: UUID | None = None
    decision: Literal["approved", "returned", "deferred"]
    reason: Annotated[str, Field(min_length=1)]
    verified: bool

    @model_validator(mode="after")
    def validate_verified(self) -> Self:
        if self.decision == "approved" and not self.verified:
            raise ValueError("通过当前版本前必须完成事实核对")
        return self


DECISION_LABELS = {
    "approved": "通过当前版本",
    "returned": "退回修改",
    "deferred": "暂缓等待事实",
}


class OrderFactsRefreshInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_version: Annotated[str | None, Field(min_length=1, max_length=64)] = None
    valid_hours: Annotated[int, Field(ge=1, le=168)] = 24


class DraftReplyView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: UUID
    content: str
    basis: str
    facts: list[CitedFact]
    model_run_id: str | None = None
    model_call_id: str | None = None
    model_version: str | None = None
