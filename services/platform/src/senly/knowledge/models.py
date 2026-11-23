from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

IdText = Annotated[str, Field(min_length=1, max_length=64)]
Title = Annotated[str, Field(min_length=1, max_length=200, pattern="\\S")]
Category = Annotated[str, Field(min_length=1, max_length=128)]
Name = Annotated[str, Field(min_length=1, max_length=128)]
Reason = Annotated[str, Field(min_length=1, max_length=2000, pattern="\\S")]
Body = Annotated[str, Field(min_length=1, max_length=2_000_000)]
Tag = Annotated[str, Field(min_length=1, max_length=128)]
VersionText = Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class KnowledgeScope(StrEnum):
    PERSONAL = "PERSONAL"
    ENTERPRISE = "ENTERPRISE"


class DocumentStatus(StrEnum):
    Draft = "Draft"
    Submitted = "Submitted"
    Approved = "Approved"
    Indexing = "Indexing"
    Published = "Published"
    Rejected = "Rejected"
    Revoked = "Revoked"
    Deleted = "Deleted"
    Failed = "Failed"


class ReviewState(StrEnum):
    Draft = "Draft"
    PendingReview = "PendingReview"
    Approved = "Approved"
    Rejected = "Rejected"


class ParseState(StrEnum):
    Pending = "Pending"
    Ready = "Ready"
    Failed = "Failed"
    Unknown = "Unknown"


class IndexState(StrEnum):
    NotStarted = "NotStarted"
    Building = "Building"
    Ready = "Ready"
    Failed = "Failed"
    Unknown = "Unknown"


class SubmissionStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    returned = "returned"
    withdrawn = "withdrawn"


class TaskStatus(StrEnum):
    Pending = "Pending"
    Running = "Running"
    Ready = "Ready"
    Failed = "Failed"
    Cancelled = "Cancelled"


class PipelineFormat(StrEnum):
    Wiki = "Wiki"
    Graph = "Graph"
    Tree = "Tree"
    PageIndex = "PageIndex"
    MindMap = "思维导图"
    Timeline = "时间线"
    Skills = "Skills"


class ConflictStatus(StrEnum):
    Open = "Open"
    DraftKept = "DraftKept"
    PublishedKept = "PublishedKept"
    Resolved = "Resolved"


class KnowledgeError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    request_id: UUID
    message: str
    recovery_action: str
    retryable: Literal[False]
    related_refs: list[str]


class DocumentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    doc_id: UUID
    scope: KnowledgeScope
    owner_id: UUID
    owner_name: str
    title: str
    category: str
    department_id: UUID | None
    department_label: str
    classification: str
    folder: str
    tags: list[str]
    status: DocumentStatus
    review_state: ReviewState
    parse_state: ParseState
    index_state: IndexState
    doc_version: VersionText
    published_version: VersionText | None
    source_name: str
    source_version: str
    source_locator: str
    source_import_id: UUID | None
    valid_from: AwareDatetime | None
    valid_until: AwareDatetime | None
    search_enabled: bool
    download_enabled: bool
    allowed_roles: str
    license: str
    submission_id: UUID | None
    body: str
    published_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    can_edit: bool
    can_review: bool
    can_publish: bool


class DocumentSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    draft: int
    pending: int
    returned: int
    published: int
    revoked: int


class DocumentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[DocumentView]
    next_cursor: str | None
    as_of: AwareDatetime
    summary: DocumentSummary


class SubmissionEventView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str
    detail: str
    actor_id: UUID
    actor_name: str
    occurred_at: AwareDatetime


class SubmissionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    submission_id: UUID
    doc_id: UUID
    doc_version: VersionText
    snapshot_version: VersionText
    title: str
    category: str
    body: str
    tags: list[str]
    source_name: str
    source_version: str
    source_locator: str
    audience: str
    effective_from: date
    effective_until: date
    purpose: str
    status: SubmissionStatus
    submitted_by: UUID
    submitted_by_name: str
    department_label: str
    submitted_at: AwareDatetime
    reviewer_id: UUID | None
    review_decision: str | None
    review_reason: str | None
    reviewed_at: AwareDatetime | None
    published_doc_id: UUID | None
    published_version: VersionText | None
    events: list[SubmissionEventView]


class SubmissionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SubmissionView]
    next_cursor: str | None
    as_of: AwareDatetime
    total_count: Annotated[str, Field(pattern=r"^(0|[1-9][0-9]*)$")]
    summary: DocumentSummary


class ChunkView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: UUID
    doc_id: UUID
    doc_version: VersionText
    ordinal: int
    section_path: list[str]
    locator: dict[str, str | int]
    text: str
    checksum: str
    parser_version: str
    chunker_version: str


class ChunkPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ChunkView]
    as_of: AwareDatetime


class IndexView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: UUID
    doc_version: VersionText
    state: IndexState
    manifest_id: UUID | None
    profile_version: str | None
    chunk_count: int
    error_message: str | None
    built_at: AwareDatetime | None


class ImportView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    import_id: UUID
    name: str
    collection: str
    source_type: str
    source_ref: str
    source_version: str
    owner_label: str
    organization_scope: str
    license: str
    region: str
    file_name: str
    media_type: str
    status: str
    content: str
    matrix: list[dict[str, str]]
    created_at: AwareDatetime
    updated_at: AwareDatetime


class ImportPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ImportView]
    as_of: AwareDatetime


class ExtractionField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    original_locator: str
    extracted_value: str
    reviewed_value: str
    basis: str


class ParseTaskView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID
    import_id: UUID
    status: TaskStatus
    progress: int
    parser: str
    result_ref: str | None
    error_message: str | None
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    created_at: AwareDatetime
    fields: list[ExtractionField]


class ParseTaskPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ParseTaskView]
    as_of: AwareDatetime


class StageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str
    input_ref: str
    status: str
    source: str


class PipelineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parser: str = "Markdown 标题与文本段"
    chunk_size: int = 650
    chunk_overlap: int = 80
    embedding_model: str = "MDL-EMBED-01 / 2026.09"
    rerank_model: str = "MDL-RERANK-01 / 2026.10-r2"
    metadata_mapping: str = "title, category, tags"


class PipelineView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pipeline_id: UUID
    doc_id: UUID
    doc_version: VersionText
    config: PipelineConfig
    stages: list[StageView]
    created_at: AwareDatetime


class CompilationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    compilation_id: UUID
    doc_id: UUID
    doc_version: VersionText
    format: PipelineFormat
    content: str
    checksum: str
    created_at: AwareDatetime


class CompilationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CompilationView]
    as_of: AwareDatetime


class PermissionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: UUID
    organization_scope: str
    allowed_roles: str
    owner_name: str
    doc_version: VersionText
    valid_from: datetime | None
    valid_until: datetime | None
    license: str
    source_file: str
    search_enabled: bool
    download_enabled: bool
    acl_policy_ref: UUID


class ReferenceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_id: UUID
    submission_id: UUID | None
    doc_id: UUID
    doc_version: VersionText
    chunk_id: UUID | None
    checksum: str
    version: str
    quote: str
    locator: str
    used_by: str
    used_at: datetime
    authorized: bool


class ReferencePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ReferenceEntry]
    as_of: AwareDatetime


class VersionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    title: str
    status: DocumentStatus
    created_by: UUID
    created_at: AwareDatetime
    reason: str


class VersionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[VersionEntry]
    as_of: AwareDatetime


class ConflictView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflict_id: UUID
    doc_id: UUID
    base_version: str
    incoming_version: str
    published_version: str
    status: ConflictStatus
    resolution: str | None
    reason: str | None
    created_at: AwareDatetime
    resolved_at: AwareDatetime | None


class ConflictPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ConflictView]
    as_of: AwareDatetime


class ConsumerReceiptView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_ref: UUID
    status: str
    detail: str | None


class RemovalResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: UUID
    status: DocumentStatus
    tombstone_id: UUID | None
    removed_admin: bool
    receipts: list[ConsumerReceiptView]


class CreateDocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: KnowledgeScope
    title: Title
    category: Category
    body: Body
    folder: str = "知识集合"
    tags: list[Tag] = Field(default_factory=list)
    owner_name: str | None = None
    department_label: str = "广东运营中心"
    classification: str = "internal"
    allowed_roles: str = "运营岗位，运营主管"
    license: str = "企业内部使用"
    source_name: str = "个人工作记录"
    source_version: str = "工作记录"
    source_locator: str = "正文"
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    search_enabled: bool = True
    download_enabled: bool = True


class UpdateDocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    title: Title
    category: Category
    body: Body
    folder: str
    tags: list[Tag]
    source_name: str
    source_version: str
    source_locator: str
    reason: Reason = "保存个人修订"


class SubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    doc_id: UUID | None = None
    audience: str = "company"
    effective_from: date
    effective_until: date
    purpose: Reason


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_version: VersionText
    decision: Literal["approve", "return"]
    reason: Reason
    evidence_refs: list[str] = Field(min_length=1)


class WithdrawInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_version: VersionText
    reason: Reason


class PermissionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    organization_scope: str
    allowed_roles: str
    source_file: str
    license: str
    valid_from: AwareDatetime | None
    valid_until: AwareDatetime | None
    search_enabled: bool
    download_enabled: bool


class IndexInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    profile_version: str = "SIMULATED-index-v1"


class CompileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    format: PipelineFormat = PipelineFormat.Wiki


class PipelineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    config: PipelineConfig = Field(default_factory=lambda: PipelineConfig())


class CreateImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection: str
    source_type: str
    source_ref: str
    source_version: str
    owner_label: str
    organization_scope: str
    license: str
    region: str
    file_name: str
    media_type: str
    content: Annotated[str | None, Field(max_length=2_000_000)] = None
    content_base64: Annotated[str | None, Field(max_length=8_000_000)] = None


class PromoteImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: KnowledgeScope = KnowledgeScope.PERSONAL
    folder: str = "导入资料"
    department_label: str = "广东运营中心"
    classification: str = "internal"
    allowed_roles: str = "运营岗位，运营主管"


class StartParseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parser: str


class ReviewExtractionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[ExtractionField]
    confirmed: bool


class ConflictResolveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: Literal["DraftKept", "PublishedKept"]
    reason: Reason


class FavoriteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: UUID


class RemoveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    reason: Reason
    consumer_set: list[UUID] = Field(default_factory=list[UUID])
    admin_metadata_only: bool = False


class RestoreInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_version: VersionText
    reason: Reason
