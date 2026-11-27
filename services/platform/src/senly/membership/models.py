from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class CampaignStatus(StrEnum):
    DRAFT = "Draft"
    PENDING_REVIEW = "PendingReview"
    APPROVED = "Approved"
    RETURNED = "Returned"
    DEFERRED = "Deferred"
    PARTIALLY_FAILED = "PartiallyFailed"
    COMPLETED = "Completed"


CAMPAIGN_STATUS_LABELS = {
    CampaignStatus.DRAFT: "草稿",
    CampaignStatus.PENDING_REVIEW: "待审核",
    CampaignStatus.APPROVED: "已批准",
    CampaignStatus.RETURNED: "退回补充材料",
    CampaignStatus.DEFERRED: "暂缓处理",
    CampaignStatus.PARTIALLY_FAILED: "部分触达失败/待核查",
    CampaignStatus.COMPLETED: "已完成",
}


class OutreachState(StrEnum):
    SUBMITTED = "Submitted"
    PARTIALLY_FAILED = "PartiallyFailed"
    UNKNOWN = "Unknown"
    COMPLETED = "Completed"


class MembershipFailureCode(StrEnum):
    UNAVAILABLE = "MEMBERSHIP_RESOURCE_UNAVAILABLE"
    DENIED = "MEMBERSHIP_SCOPE_DENIED"
    INVALID = "MEMBERSHIP_INPUT_INVALID"
    CONFLICT = "MEMBERSHIP_STATE_CONFLICT"
    MODEL_UNAVAILABLE = "MODEL_ADAPTER_UNAVAILABLE"


class CampaignCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    purpose: str = Field(min_length=1, max_length=200, pattern="\\S")
    crm_grant_ref: str = Field(min_length=1, max_length=128, pattern="\\S")
    segment_condition: str = Field(min_length=1, max_length=1000, pattern="\\S")
    target_region: str = Field(min_length=1, max_length=64, pattern="\\S")
    channel: Literal["企业微信", "短信"] = "企业微信"
    unsubscribe_rule: str = Field(
        default="已退订及无授权会员不纳入", min_length=1, max_length=200
    )
    planned_date: str = Field(min_length=1, max_length=32, pattern="\\S")
    draft_content: str = Field(min_length=1, max_length=4000, pattern="\\S")


class CampaignSegmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_condition: str = Field(min_length=1, max_length=1000, pattern="\\S")
    target_region: str = Field(min_length=1, max_length=64, pattern="\\S")
    channel: Literal["企业微信", "短信"] = "企业微信"
    unsubscribe_rule: str = Field(min_length=1, max_length=200, pattern="\\S")


class CampaignContentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_content: str = Field(min_length=1, max_length=4000, pattern="\\S")
    content_version: str = Field(min_length=1, max_length=32, pattern="\\S")


class CampaignGenerateCopyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(
        default="生成符合会员服务用途的合规关怀文案", min_length=1, max_length=1000
    )


class CampaignCopyDraftView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    draft_content: str
    basis: str
    model_run_id: str | None = None
    model_call_id: str | None = None
    model_version: str | None = None


class CampaignReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["确认当前记录", "退回补充材料", "暂缓处理"]
    basis: str = Field(min_length=1, max_length=4000, pattern="\\S")
    verified: bool

    def require_verified_for_approval(self) -> None:
        if self.decision == "确认当前记录" and not self.verified:
            raise ValueError("批准前必须确认已核对对象、版本与授权范围")


class OutreachCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_version: str = Field(min_length=1, max_length=32, pattern="\\S")
    simulate_outcome: Literal["delivered", "partial_failure", "unknown"] = "delivered"


class RecipientReceiptView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: str
    member_name: str
    status: str
    reason: str | None = None


class OutreachView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    campaign_id: str
    crm_application_number: str
    content_version: str
    channel: str
    intended_count: int
    sent_count: int
    excluded_count: int
    failed_count: int
    unknown_count: int
    state: str
    recipient_receipts: list[RecipientReceiptView]
    source_receipt: dict[str, str] | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime


class CampaignView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    campaign_code: str
    title: str
    purpose: str
    crm_grant_ref: str
    segment_condition: str
    target_region: str
    channel: str
    unsubscribe_rule: str
    scope_as_of: AwareDatetime
    reachable_count: int
    excluded_count: int
    planned_date: str
    content_version: str
    draft_content: str
    reviewer_name: str | None
    review_decision: str | None
    review_basis: str | None
    approved_content_version: str | None
    status: str
    status_label: str
    latest_outreach: OutreachView | None = None
    version: int
    created_at: AwareDatetime
    updated_at: AwareDatetime


class CampaignPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CampaignView]
    next_cursor: str | None = None
    total: int


class ConsentRevokeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="会员退订或撤销触达授权", min_length=1, max_length=500)
    unsubscribed: bool = True


class MemberConsentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: str
    member_name: str
    region: str
    consent_active: bool
    unsubscribed: bool
    updated_at: AwareDatetime
