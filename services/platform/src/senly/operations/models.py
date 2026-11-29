from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class MetricQuality(StrEnum):
    VERIFIED = "Verified"
    STALE = "Stale"
    PARTIAL = "Partial"


class IssueStatus(StrEnum):
    PENDING_VERIFICATION = "PendingVerification"
    IN_PROGRESS = "InProgress"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class InventoryStatus(StrEnum):
    PENDING = "Pending"
    PENDING_APPROVAL = "PendingApproval"
    APPROVED = "Approved"
    DEFERRED = "Deferred"
    RETURNED = "Returned"
    UNKNOWN = "Unknown"
    PARTIALLY_FULFILLED = "PartiallyFulfilled"
    SOURCE_ACCEPTED = "SourceAccepted"
    COMPLETED = "Completed"


class RecommendationStatus(StrEnum):
    PENDING = "Pending"
    CONFIRMED = "Confirmed"
    SUPERSEDED = "Superseded"
    CANCELLED = "Cancelled"


class ApprovalStatus(StrEnum):
    PENDING = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    EXPIRED = "Expired"
    CANCELLED = "Cancelled"
    SUPERSEDED = "Superseded"


class TimelinessState(StrEnum):
    VALID = "Valid"
    EXPIRED = "Expired"
    PARAMETERS_CHANGED = "ParametersChanged"
    AWAITING_DECISION = "AwaitingDecision"
    REJECTED = "Rejected"
    CANCELLED = "Cancelled"
    SUPERSEDED = "Superseded"


class MetricRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scope_label: Annotated[str, Field(min_length=1, max_length=200)]
    store_ids: tuple[str, ...]
    from_date: date
    to_date: date

    @model_validator(mode="after")
    def validate_period(self) -> Self:
        if self.from_date > self.to_date:
            raise ValueError("开始日期不能晚于结束日期")
        return self


class MetricAggregate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: Annotated[str, Field(min_length=1, max_length=64)]
    label: Annotated[str, Field(min_length=1, max_length=128)]
    unit: Annotated[str, Field(min_length=1, max_length=32)]
    precision: Annotated[int, Field(ge=0, le=6)]
    formula: Annotated[str, Field(min_length=1)]
    source: Annotated[str, Field(min_length=1, max_length=200)]
    value: Decimal
    numerator: Decimal | None = None
    denominator: Decimal | None = None
    delta: str | None = None
    quality_state: MetricQuality


class MetricStoreRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    store_id: Annotated[str, Field(min_length=1, max_length=64)]
    store_name: Annotated[str, Field(min_length=1, max_length=200)]
    value: Decimal
    order_value: Decimal
    delta: str | None = None
    status: Annotated[str, Field(min_length=1, max_length=32)]


class MetricStoreOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    store_id: Annotated[str, Field(min_length=1, max_length=64)]
    store_name: Annotated[str, Field(min_length=1, max_length=200)]


class MetricPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: Annotated[str, Field(min_length=1, max_length=32)]
    value: Decimal


class MetricSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    data_as_of: AwareDatetime
    source_version: Annotated[str, Field(min_length=1, max_length=64)]
    metric_version: Annotated[str, Field(min_length=1, max_length=32)]
    mapping_version: Annotated[str, Field(min_length=1, max_length=32)]
    quality_state: MetricQuality
    missing_reason: str | None = None
    stores: list[MetricStoreOption]
    metrics: list[MetricAggregate]
    ranking: list[MetricStoreRow]
    trend: list[MetricPoint]

    @model_validator(mode="after")
    def validate_metrics(self) -> Self:
        codes = [item.code for item in self.metrics]
        if not codes or len(codes) != len(set(codes)):
            raise ValueError("指标集合不能为空或重复")
        if self.quality_state is not MetricQuality.VERIFIED and not (
            self.missing_reason and self.missing_reason.strip()
        ):
            raise ValueError("非完整质量必须说明缺失原因")
        return self


class InventoryFact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: UUID
    case_number: Annotated[str, Field(min_length=1, max_length=32)]
    sku: Annotated[str, Field(min_length=1, max_length=64)]
    product_name: Annotated[str, Field(min_length=1, max_length=200)]
    store_id: Annotated[str, Field(min_length=1, max_length=64)]
    store_name: Annotated[str, Field(min_length=1, max_length=200)]
    exception_type: Annotated[str, Field(min_length=1, max_length=32)]
    current_stock: Annotated[Decimal, Field(ge=0)]
    safety_stock: Annotated[Decimal, Field(ge=0)]
    unit: str
    batch: str
    daily_sales: Annotated[Decimal, Field(ge=0)]
    unit_price: Annotated[Decimal, Field(ge=0)]
    data_as_of: AwareDatetime
    source: Annotated[str, Field(min_length=1, max_length=64)]
    source_version: Annotated[str, Field(min_length=1, max_length=64)]
    rule_version: Annotated[str, Field(min_length=1, max_length=32)]
    owner_id: UUID
    owner_name: Annotated[str, Field(min_length=1, max_length=200)]


class ApprovalSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    external_ref: Annotated[str, Field(min_length=1, max_length=64)]
    approval_number: Annotated[str, Field(min_length=1, max_length=32)]
    submitted_at: AwareDatetime
    valid_until: AwareDatetime
    resource_check: Annotated[str, Field(min_length=1)]


class ApprovalDecisionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: Literal["approve", "reject"]
    authority_ref: Annotated[str, Field(min_length=1, max_length=64)]
    decided_at: AwareDatetime
    authority_name: Annotated[str, Field(min_length=1, max_length=200)]
    reason: Annotated[str, Field(min_length=1)]


class ApproverOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    approver_id: UUID
    approver_name: Annotated[str, Field(min_length=1, max_length=200)]
    position: Annotated[str, Field(min_length=1, max_length=200)]


class ApproverOptionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approver_id: UUID
    approver_name: str
    position: str


class MetricQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_codes: Annotated[list[str], Field(min_length=1, max_length=8)]
    scope_label: Annotated[str, Field(min_length=1, max_length=200)]
    store_ids: Annotated[list[UUID], Field(max_length=50)] = []
    from_date: date
    to_date: date

    @model_validator(mode="after")
    def validate_input(self) -> Self:
        if self.from_date > self.to_date:
            raise ValueError("开始日期不能晚于结束日期")
        if len(self.metric_codes) != len(set(self.metric_codes)):
            raise ValueError("指标不能重复")
        return self


class MetricValueView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    label: str
    unit: str
    precision: int
    formula: str
    source: str
    value: str
    numerator: str | None
    denominator: str | None
    delta: str | None
    quality_state: str
    definition_id: UUID | None = None
    definition_revision: str | None = None


class MetricRankingView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_id: str
    store_name: str
    value: str
    order_value: str
    delta: str | None
    status: str


class MetricPointView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    value: str


class MetricStoreOptionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_id: str
    store_name: str


class MetricReportView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: UUID
    scope_label: str
    store_ids: list[str]
    from_date: date
    to_date: date
    data_as_of: datetime
    source_version: str
    metric_version: str
    mapping_version: str
    quality_state: str
    quality_label: str
    missing_reason: str | None
    conclusion_allowed: bool
    stores: list[MetricStoreOptionView]
    metrics: list[MetricValueView]
    ranking: list[MetricRankingView]
    trend: list[MetricPointView]
    can_create_issue: bool


class MetricDetailView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: UUID
    metric_code: str
    name: str
    unit: str
    precision: int
    formula: str
    dimensions: list[str]
    metric_version: str
    mapping_version: str
    source: str
    data_as_of: datetime
    quality_state: str
    quality_label: str
    missing_reason: str | None
    conclusion_allowed: bool
    values: list[MetricRankingView]
    trend: list[MetricPointView]
    definition_id: UUID | None = None
    definition_revision: str | None = None


class AnalysisIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: UUID
    name: Annotated[str, Field(min_length=1, max_length=200)]
    evidence_ref: Annotated[str, Field(min_length=1, max_length=200)]
    hypothesis: Annotated[str, Field(min_length=1, max_length=2000)]
    owner_id: UUID
    owner_name: Annotated[str, Field(min_length=1, max_length=200)]
    due_date: date
    metric_code: Annotated[str, Field(min_length=1, max_length=64)]
    metric_version: Annotated[str, Field(min_length=1, max_length=32)]
    priority: Literal["高", "中", "低"]
    scope: Annotated[str, Field(min_length=1, max_length=500)]
    verification_materials: Annotated[list[str], Field(min_length=1, max_length=20)]


class AnalysisIssueView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    issue_id: UUID
    issue_number: str
    version: str
    created_at: datetime
    created_by: UUID
    updated_at: datetime
    query_id: UUID
    name: str
    evidence_ref: str
    hypothesis: str
    owner_id: UUID
    owner_name: str
    due_date: date
    metric_code: str
    metric_version: str
    priority: str
    scope: str
    verification_materials: list[str]
    status: str
    status_label: str
    can_assign: bool


class AnalysisIssuePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AnalysisIssueView]
    next_cursor: str | None
    total: int
    as_of: datetime


class MetricExplainInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: UUID
    metric_code: Annotated[str, Field(min_length=1, max_length=64, pattern="^[a-z0-9_]+$")]


class MetricExplainView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: UUID
    metric_code: str
    metric_name: str
    metric_version: str
    data_as_of: datetime
    summary: str
    drivers: list[str]
    recommended_actions: list[str]
    model_version: str
    model_call_id: str | None
    provider_request_id: str | None


class InventoryExceptionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    case_id: UUID
    case_number: str
    version: str
    sku: str
    product_name: str
    store_id: str
    store_name: str
    exception_type: str
    current_stock: str
    safety_stock: str
    unit: str
    batch: str
    daily_sales: str
    unit_price: str
    data_as_of: datetime
    source: str
    source_version: str
    rule_version: str
    status: str
    status_label: str
    owner_id: UUID
    owner_name: str
    next_step: str
    latest_recommendation_id: UUID | None
    can_recommend: bool


class InventoryExceptionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[InventoryExceptionView]
    next_cursor: str | None
    total: int
    as_of: datetime


class InventorySummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counts: dict[str, int]
    total: int
    low_stock: int
    pending_recommendations: int
    in_fulfillment: int
    as_of: datetime


class InventorySyncView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synced: int
    as_of: datetime
    source_version: str


class RecommendationCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str | None, Field(max_length=2000)] = None


class RecommendationPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    intent: Literal["save", "confirm"]


class RecommendationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    recommendation_id: UUID
    case_id: UUID
    version: str
    revision: str
    created_at: datetime
    created_by: UUID
    updated_at: datetime
    quantity: str
    unit: str
    basis: str
    rule_version: str
    snapshot_version: str
    source_as_of: datetime
    valid_until: datetime
    status: str
    status_label: str
    modification_reason: str
    confirmed_by: UUID | None
    confirmed_name: str | None
    confirmed_at: datetime | None
    current_stock: str
    safety_stock: str
    can_confirm: bool
    can_apply: bool


class ApprovalCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendation_id: UUID
    recommendation_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    approver_id: UUID
    approver_name: Annotated[str, Field(min_length=1, max_length=200)]
    title: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    valid_until: AwareDatetime
    original_flow: Annotated[str, Field(min_length=1, max_length=200)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class ApprovalDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    authority_ref: Annotated[str, Field(min_length=1, max_length=64)]


class ApprovalCancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class ApprovalView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    approval_id: UUID
    case_id: UUID
    recommendation_id: UUID
    recommendation_revision: str
    approval_number: str
    version: str
    created_at: datetime
    created_by: UUID
    updated_at: datetime
    quantity: str
    unit: str
    unit_price: str
    amount: str
    applicant_id: UUID
    applicant_name: str
    approver_id: UUID
    approver_name: str
    original_flow: str
    reason: str
    valid_until: datetime
    parameter_digest: str
    status: str
    status_label: str
    decision: str | None
    decision_reason: str | None
    decided_at: datetime | None
    decided_by: UUID | None
    decided_name: str | None
    authority_ref: str | None
    external_ref: str
    resource_check: str
    submitted_at: datetime
    timeliness: str
    timeliness_label: str
    can_decide: bool
    can_cancel: bool
    can_resubmit: bool
    current_stock: str
    safety_stock: str
    approved_quantity: str | None
    case_number: str | None = None
    run_id: UUID | None = None
    wait_id: UUID | None = None
    title: str | None = None


class TimelinessView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    approval_id: UUID
    case_id: UUID
    recommendation_id: UUID
    state: str
    label: str
    description: str
    approval_number: str
    approved_quantity: str | None
    current_stock: str
    safety_stock: str
    expires_at: datetime
    parameter_digest: str
    current_digest: str | None
    recovery_route: str
    can_resubmit: bool
    checked_at: datetime
