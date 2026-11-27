from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class FollowupStatus(StrEnum):
    PENDING_REVIEW = "PendingReview"
    PENDING_CONTACT = "PendingContact"
    CONTACTED_PENDING_RESULT = "ContactedPendingResult"
    UNREACHABLE_RESCHEDULE = "UnreachableReschedule"
    COMPLETED = "Completed"
    STOPPED = "Stopped"
    CONSENT_REVOKED = "ConsentRevoked"


FOLLOWUP_STATUS_LABELS = {
    FollowupStatus.PENDING_REVIEW: "待专业复核",
    FollowupStatus.PENDING_CONTACT: "待联系",
    FollowupStatus.CONTACTED_PENDING_RESULT: "已触达待确认结果",
    FollowupStatus.UNREACHABLE_RESCHEDULE: "未接通待预约",
    FollowupStatus.COMPLETED: "已完成",
    FollowupStatus.STOPPED: "已停止",
    FollowupStatus.CONSENT_REVOKED: "授权已撤销",
}


class FollowupFailureCode(StrEnum):
    UNAVAILABLE = "FOLLOWUP_RESOURCE_UNAVAILABLE"
    DENIED = "FOLLOWUP_SCOPE_DENIED"
    INVALID = "FOLLOWUP_INPUT_INVALID"
    CONFLICT = "FOLLOWUP_STATE_CONFLICT"
    CONSENT_REVOKED = "FOLLOWUP_CONSENT_REVOKED"
    REVIEW_REQUIRED = "FOLLOWUP_REVIEW_REQUIRED"
    MODEL_UNAVAILABLE = "MODEL_ADAPTER_UNAVAILABLE"


class FollowupCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_name: str = Field(min_length=1, max_length=200, pattern="\\S")
    subject: str = Field(min_length=1, max_length=200, pattern="\\S")
    purpose: str = Field(min_length=1, max_length=200, pattern="\\S")
    consent_scope: str = Field(min_length=1, max_length=200, pattern="\\S")
    source_doc_ref: str = Field(min_length=1, max_length=200, pattern="\\S")
    facts_summary: str = Field(min_length=1, max_length=4000, pattern="\\S")
    pending_checks: list[str] = Field(default_factory=list, max_length=30)


class FollowupFactsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts_summary: str = Field(min_length=1, max_length=4000, pattern="\\S")
    pending_checks: list[str] = Field(default_factory=list, max_length=30)
    use_model: bool = False


class FollowupReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["电话", "企业微信"] = "电话"
    decision: Literal["通过", "补充材料", "退回"]
    basis: str = Field(min_length=1, max_length=4000, pattern="\\S")
    verified: bool


class FollowupOutreachInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="按复核通过版本提交服务渠道触达", min_length=1, max_length=1000)


class FollowupResultInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["Connected", "Unreachable", "Stopped"]
    detail: str = Field(min_length=1, max_length=2000, pattern="\\S")


class ConsentRevokeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="会员撤销慢病随访服务授权", min_length=1, max_length=1000)


class FollowupEventView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    sequence: int
    kind: str
    title: str
    detail: str
    occurred_at: AwareDatetime
    actor_id: str


class FollowupSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    followup_id: str
    followup_number: str
    patient_name: str
    subject: str
    consent_scope: str
    consent_active: bool
    assignee_name: str
    status: str
    status_label: str
    updated_at: AwareDatetime


class FollowupView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    followup_id: str
    followup_number: str
    patient_name: str
    subject: str
    purpose: str
    consent_scope: str
    consent_active: bool
    assignee_id: str
    assignee_name: str
    source_doc_ref: str
    facts_summary: str
    pending_checks: list[str]
    model_run_id: UUID | None = None
    model_call_id: UUID | None = None
    draft_version: int
    channel: str | None
    review_decision: str | None
    review_basis: str | None
    reviewed_by: str | None
    reviewed_at: AwareDatetime | None
    approved_draft_version: int | None
    outreach_request_id: str | None
    channel_receipt_state: str | None
    service_outcome: str | None
    case_id: str | None
    status: str
    status_label: str
    events: list[FollowupEventView]
    version: int
    created_at: AwareDatetime
    updated_at: AwareDatetime


class FollowupPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[FollowupSummaryView]
    next_cursor: str | None = None
    total: int
