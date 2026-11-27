from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Question = Annotated[str, Field(min_length=1, max_length=32000, pattern="\\S")]
Title = Annotated[str, Field(min_length=1, max_length=200, pattern="\\S")]
Reason = Annotated[str, Field(min_length=1, max_length=2000, pattern="\\S")]
RoleName = Annotated[str, Field(min_length=1, max_length=128)]
VersionText = Annotated[str, Field(pattern="^[1-9][0-9]*$")]
TopK = Annotated[int, Field(ge=1, le=10)]


class ThreadStatus(StrEnum):
    Active = "Active"
    Archived = "Archived"


class MessageRole(StrEnum):
    User = "User"
    Assistant = "Assistant"


class MessageStatus(StrEnum):
    Completed = "Completed"
    NoEvidence = "NoEvidence"
    Interrupted = "Interrupted"


class RetrievalStatus(StrEnum):
    Waiting = "Waiting"
    Completed = "Completed"
    NoEvidence = "NoEvidence"
    AccessDenied = "AccessDenied"
    Conflict = "Conflict"
    Cancelled = "Cancelled"
    Failed = "Failed"


class FeedbackDecision(StrEnum):
    Adopted = "Adopted"
    NotAdopted = "NotAdopted"


class FeedbackStatus(StrEnum):
    Open = "Open"
    Closed = "Closed"


class HandoffStatus(StrEnum):
    AwaitingReceipt = "AwaitingReceipt"
    Accepted = "Accepted"
    Returned = "Returned"
    Completed = "Completed"
    Cancelled = "Cancelled"


class CitationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_id: UUID
    doc_id: UUID
    doc_version: VersionText
    chunk_id: UUID
    title: str
    section_path: list[str]
    locator: dict[str, str | int]
    excerpt: str
    source_ref: str
    score: float
    locator_label: str


class MessageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    thread_id: UUID
    message_id: UUID
    ordinal: int
    role: MessageRole
    text: str
    status: MessageStatus
    retrieval_id: UUID | None
    citations: list[CitationView]
    verified: bool
    created_at: AwareDatetime
    version: VersionText


class ThreadView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    thread_id: UUID
    principal_id: UUID
    title: str
    capability: str
    application_version: str
    status: ThreadStatus
    message_count: int
    current_retrieval_id: UUID | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: VersionText


class ThreadPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ThreadView]
    next_cursor: str | None
    as_of: AwareDatetime


class ThreadDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread: ThreadView
    messages: list[MessageView]


class RetrievalStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    status: Literal["completed", "waiting", "failed"]
    detail: str
    at: AwareDatetime
    metadata: dict[str, str | int | None] | None = None


class ModelUsageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    call_id: UUID
    model_version: str
    provider_request_id: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


class GeneratedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    usage: ModelUsageSummary


class RetrievalResultItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_id: UUID
    doc_id: UUID
    doc_version: VersionText
    chunk_id: UUID
    title: str
    excerpt: str
    section_path: list[str]
    locator: dict[str, str | int]
    locator_label: str
    score: float


class RetrievalView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    retrieval_id: UUID
    thread_id: UUID | None
    principal_id: UUID
    question: Question
    status: RetrievalStatus
    answer: str | None
    evidence_sufficient: bool
    top_k: int
    document_id: UUID | None
    requested_version: VersionText | None
    profile_version: str
    citations: list[CitationView]
    results: list[RetrievalResultItem]
    steps: list[RetrievalStep]
    usage: ModelUsageSummary | None = None
    created_at: AwareDatetime
    completed_at: AwareDatetime | None
    version: VersionText


class RetrievalPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RetrievalView]
    next_cursor: str | None
    as_of: AwareDatetime


class TurnResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread: ThreadView
    user_message: MessageView
    assistant_message: MessageView
    retrieval: RetrievalView


class ReferenceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    reference_id: UUID
    doc_id: UUID
    doc_version: VersionText
    version: VersionText
    title: str
    category: str
    source_name: str
    source_version: str
    source_locator: str
    section_path: list[str]
    locator: dict[str, str | int]
    locator_label: str
    excerpt: str
    body: str
    acl_version: VersionText
    retrieved_at: AwareDatetime
    effective_from: AwareDatetime | None
    effective_until: AwareDatetime | None
    download_available: bool
    status: Literal["Valid"]


class SourceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: UUID
    title: str
    category: str
    department_label: str
    published_version: VersionText
    source_name: str
    source_version: str
    effective_from: AwareDatetime | None
    effective_until: AwareDatetime | None


class SourcePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SourceView]
    as_of: AwareDatetime


class FeedbackView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    feedback_id: UUID
    retrieval_id: UUID
    message_id: UUID
    principal_id: UUID
    decision: FeedbackDecision
    status: FeedbackStatus
    reason: str | None
    created_at: AwareDatetime
    closed_at: AwareDatetime | None
    closed_by: UUID | None
    close_reason: str | None
    version: VersionText


class HandoffRecipientView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_id: UUID
    display_name: str
    position_id: UUID | None
    membership_id: UUID


class HandoffRecipientPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[HandoffRecipientView]
    as_of: AwareDatetime


class HandoffView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    handoff_id: UUID
    thread_id: UUID
    retrieval_id: UUID
    sender_id: UUID
    receiver_id: UUID
    receiver_name: str
    receiver_role: RoleName
    reason: str
    deadline_at: AwareDatetime
    status: HandoffStatus
    accepted_at: AwareDatetime | None
    returned_at: AwareDatetime | None
    decision_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: VersionText


class HandoffPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[HandoffView]
    next_cursor: str | None
    as_of: AwareDatetime


class SearchHitKind(StrEnum):
    Knowledge = "Knowledge"
    Thread = "Thread"
    Retrieval = "Retrieval"
    Handoff = "Handoff"


class SearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: SearchHitKind
    object_id: UUID
    title: str
    detail: str
    href: str


class SearchPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    items: list[SearchHit]
    as_of: AwareDatetime


class CreateThreadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title = "新对话"
    capability: Annotated[str, Field(min_length=1, max_length=128)] = "自动选择能力"
    application_version: Annotated[str, Field(min_length=1, max_length=64)] = "v1"


class TurnInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    capability: Annotated[str, Field(min_length=1, max_length=128)] = "自动选择能力"
    top_k: TopK = 5
    document_id: UUID | None = None
    doc_version: VersionText | None = None
    expected_thread_version: VersionText | None = None


class RetrievalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Question
    top_k: TopK = 5
    document_id: UUID | None = None
    doc_version: VersionText | None = None


class FeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    decision: FeedbackDecision
    reason: Annotated[str | None, Field(min_length=1, max_length=2000)] = None


class FeedbackCloseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason


class HandoffCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retrieval_id: UUID
    receiver_id: UUID
    receiver_role: RoleName
    deadline_at: AwareDatetime
    reason: Reason


class HandoffActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: VersionText
    reason: Reason


class CancelRetrievalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason


class PageCursor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offset: int = Field(ge=0)


class SearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: Annotated[str, Field(min_length=1, max_length=200)]
    limit: Annotated[int, Field(ge=1, le=50)] = 20


class FeedbackSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adopted: int
    not_adopted: int
    open: int


class ConversationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    threads: int
    messages: int
    retrievals: int
    handoffs: int
    feedback: int
    as_of: datetime
