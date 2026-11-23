from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class RequestStatus(Enum):
    DRAFT = "Draft"
    PENDING_MATERIAL = "PendingMaterial"
    EVALUATING = "Evaluating"
    DEVELOPING = "Developing"
    AWAITING_ACCEPTANCE = "AwaitingAcceptance"
    DELIVERED = "Delivered"
    ON_HOLD = "OnHold"
    CANCELLED = "Cancelled"


class ReviewDecision(Enum):
    CONTINUE = "CONTINUE"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    DEFER = "DEFER"
    REJECT = "REJECT"


class EvidenceState(Enum):
    PENDING = "Pending"
    VERIFIED = "Verified"
    STALE = "Stale"


class ExitState(Enum):
    PENDING_HANDOFF = "PendingHandoff"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class RequestTimelineEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    at: AwareDatetime
    actor_id: UUID
    actor_name: str
    title: str
    note: str
    status: RequestStatus


class RequestCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    checked: bool


class RequestVersionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: str
    status: RequestStatus
    status_label: str
    goal: str
    acceptance: str
    attachments: list[str]
    created_at: AwareDatetime
    created_by: UUID


class ServiceRequestView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    request_id: UUID
    request_number: str
    version: str
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    title: str
    system: str
    scope: str
    goal: str
    acceptance: str
    due_date: str
    department: str
    owner_id: UUID
    owner_name: str
    assignee_id: UUID | None
    assignee_name: str | None
    status: RequestStatus
    status_label: str
    attachments: list[str]
    criteria: list[RequestCriterion]
    timeline: list[RequestTimelineEntry]
    versions: list[RequestVersionView]
    can_supplement: bool
    can_accept: bool
    can_cancel: bool


class ServiceRequestPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ServiceRequestView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class ServiceRequestSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counts: dict[str, int]
    total: int
    as_of: AwareDatetime


class RequestCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    system: str = Field(min_length=1, max_length=64)
    scope: str = Field(min_length=1, max_length=500, pattern="\\S")
    goal: str = Field(min_length=1, max_length=4000, pattern="\\S")
    acceptance: str = Field(min_length=1, max_length=4000, pattern="\\S")
    due_date: str = Field(pattern="^\\d{4}-\\d{2}-\\d{2}$")
    department: str = Field(min_length=1, max_length=200)
    attachments: list[str] = Field(default_factory=list, max_length=20)
    criteria: list[str] = Field(default_factory=list, max_length=20)
    intent: Literal["draft", "submit"] = "submit"


class RequestPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    system: str = Field(min_length=1, max_length=64)
    scope: str = Field(min_length=1, max_length=500, pattern="\\S")
    goal: str = Field(min_length=1, max_length=4000, pattern="\\S")
    acceptance: str = Field(min_length=1, max_length=4000, pattern="\\S")
    due_date: str = Field(pattern="^\\d{4}-\\d{2}-\\d{2}$")
    attachments: list[str] = Field(default_factory=list, max_length=20)
    intent: Literal["draft", "submit"] = "submit"


class RequestTransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: RequestStatus
    assignee_id: UUID | None = None
    note: str = Field(min_length=1, max_length=2000, pattern="\\S")


class RequestAcceptanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept", "return"]
    note: str = Field(min_length=1, max_length=2000, pattern="\\S")
    criteria: list[bool] = Field(default_factory=list[bool], max_length=20)


class RequestCancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class SceneCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition: str
    registered: str
    pending: str


class SceneView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    scene_id: UUID
    version: str
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    title: str
    domain: str
    owner_id: UUID
    owner_name: str
    system: str
    scope: str
    objective: str
    status: str
    status_label: str
    readiness_ref: UUID | None
    readiness_revision: str | None
    readiness_state: str
    readiness_label: str
    readiness_missing: list[str]
    value_record_ref: UUID | None
    latest_score: str | None
    evidence_refs: list[str]
    dependencies: list[str]
    criteria: list[SceneCriterion]
    budget: str | None
    published_version: str
    can_manage: bool


class ScenePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SceneView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class SceneCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    domain: str = Field(min_length=1, max_length=64)
    owner_id: UUID
    system: str = Field(min_length=1, max_length=200)
    scope: str = Field(min_length=1, max_length=500)
    objective: str = Field(min_length=1, max_length=4000, pattern="\\S")
    readiness_ref: UUID | None = None
    readiness_revision: str | None = Field(default=None, pattern="^[1-9][0-9]*$")
    value_record_ref: UUID | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    criteria: list[SceneCriterion] = Field(
        default_factory=list[SceneCriterion]
    )
    budget: str | None = Field(default=None, pattern="^[0-9]+(\\.[0-9]{1,2})?$")
    published_version: str = Field(min_length=1, max_length=64)


class EvidenceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    evidence_id: UUID
    version: str
    created_at: AwareDatetime
    created_by: UUID
    scene_id: UUID | None
    title: str
    source: str
    published_on: str | None
    checked_on: str | None
    version_label: str
    industry_fact: str
    limits: str
    business_step: str
    locator: str
    state: EvidenceState
    state_label: str
    note: str


class EvidencePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EvidenceView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class EvidenceCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: UUID | None = None
    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    source: str = Field(min_length=1, max_length=500, pattern="\\S")
    published_on: str | None = Field(default=None, pattern="^\\d{4}-\\d{2}-\\d{2}$")
    checked_on: str | None = Field(default=None, pattern="^\\d{4}-\\d{2}-\\d{2}$")
    version_label: str = Field(min_length=1, max_length=64)
    industry_fact: str = Field(min_length=1, max_length=4000, pattern="\\S")
    limits: str = Field(min_length=1, max_length=4000, pattern="\\S")
    business_step: str = Field(min_length=1, max_length=500, pattern="\\S")
    locator: str = Field(min_length=1, max_length=1000, pattern="\\S")
    state: EvidenceState = EvidenceState.PENDING
    note: str = Field(min_length=1, max_length=2000, pattern="\\S")


class ScoreView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    score_id: UUID
    scene_id: UUID
    revision: str
    created_at: AwareDatetime
    created_by: UUID
    value_points: int | None
    data_points: int | None
    frequency_points: int | None
    delivery_points: int | None
    weighted_score: str | None
    score_state: str
    readiness_ref: UUID | None
    value_record_ref: UUID | None
    evidence_refs: list[str]
    reason: str
    reviewer_id: UUID


class ScorePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ScoreView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class ScoreCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value_points: int | None = Field(default=None, ge=0, le=30)
    data_points: int | None = Field(default=None, ge=0, le=30)
    frequency_points: int | None = Field(default=None, ge=0, le=20)
    delivery_points: int | None = Field(default=None, ge=0, le=20)
    evidence_refs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=4000, pattern="\\S")
    verified: bool


class RoadmapView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    roadmap_id: UUID
    scene_id: UUID
    revision: str
    created_at: AwareDatetime
    created_by: UUID
    near_term_goal: str
    long_term_goal: str
    priority: str
    dependencies: list[str]
    resources: list[str]
    acceptance_conditions: str
    receiver_id: UUID
    receiver_name: str
    decision_version: str
    evidence_refs: list[str]
    reason: str


class RoadmapPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RoadmapView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class RoadmapCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    near_term_goal: str = Field(min_length=1, max_length=4000, pattern="\\S")
    long_term_goal: str = Field(min_length=1, max_length=4000, pattern="\\S")
    priority: str = Field(min_length=1, max_length=32)
    dependencies: list[str] = Field(min_length=1)
    resources: list[str] = Field(min_length=1)
    acceptance_conditions: str = Field(min_length=1, max_length=4000, pattern="\\S")
    receiver_id: UUID
    decision_version: str = Field(min_length=1, max_length=64)
    evidence_refs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=4000, pattern="\\S")


class ReviewView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    review_id: UUID
    scene_id: UUID
    created_at: AwareDatetime
    created_by: UUID
    decision: ReviewDecision
    decision_label: str
    scope: str
    readiness_ref: UUID | None
    readiness_revision: str | None
    value_record_ref: UUID | None
    evidence_refs: list[str]
    reason: str


class ReviewCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    scope: str = Field(min_length=1, max_length=500, pattern="\\S")
    readiness_ref: UUID | None = None
    readiness_revision: str | None = Field(default=None, pattern="^[1-9][0-9]*$")
    value_record_ref: UUID | None = None
    evidence_refs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=4000, pattern="\\S")


class ExitView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    exit_id: UUID
    scene_id: UUID
    version: str
    created_at: AwareDatetime
    created_by: UUID
    status: ExitState
    status_label: str
    scope: str
    open_items: str
    receiver_id: UUID
    receiver_name: str
    effective_at: AwareDatetime
    readiness_ref: UUID | None
    value_record_ref: UUID | None
    evidence_refs: list[str]
    reason: str
    handoff_refs: list[str]
    stop_result_ref: UUID | None
    open_items_receipt_ref: UUID | None


class ExitPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExitView]
    next_cursor: str | None
    total: int
    as_of: AwareDatetime


class ExitCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: str = Field(min_length=1, max_length=500, pattern="\\S")
    open_items: str = Field(min_length=1, max_length=4000, pattern="\\S")
    receiver_id: UUID
    effective_at: AwareDatetime
    readiness_ref: UUID | None = None
    value_record_ref: UUID | None = None
    evidence_refs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=4000, pattern="\\S")
    handoff_refs: list[str] = Field(default_factory=list)


class ExitReceiptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stop_result_ref: UUID | None = None
    open_items_receipt_ref: UUID | None = None


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    object_id: UUID
    at: AwareDatetime
    actor_id: UUID
    actor_name: str
    title: str
    detail: str


class HistoryPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[HistoryEntry]
    as_of: AwareDatetime


PageSize = Annotated[int, Field(ge=1, le=100)]
