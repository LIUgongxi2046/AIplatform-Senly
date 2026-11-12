from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class KnowledgeStatus(Enum):
    Draft = "Draft"
    Submitted = "Submitted"
    Approved = "Approved"
    Indexing = "Indexing"
    Published = "Published"
    Rejected = "Rejected"
    Revoked = "Revoked"
    Deleted = "Deleted"
    Failed = "Failed"


class KnowledgeContentStatus(Enum):
    Draft = "Draft"
    Submitted = "Submitted"
    Approved = "Approved"
    Indexing = "Indexing"
    Published = "Published"
    Rejected = "Rejected"
    Revoked = "Revoked"
    Failed = "Failed"


class KnowledgeScope(Enum):
    PERSONAL = "PERSONAL"
    ENTERPRISE = "ENTERPRISE"


class KnowledgeProcessingState(Enum):
    Pending = "Pending"
    Ready = "Ready"
    Failed = "Failed"
    Unknown = "Unknown"


class KnowledgeIndexState(Enum):
    NotStarted = "NotStarted"
    Building = "Building"
    Ready = "Ready"
    Failed = "Failed"
    Unknown = "Unknown"


class KnowledgeReviewState(Enum):
    Draft = "Draft"
    PendingReview = "PendingReview"
    Approved = "Approved"
    Rejected = "Rejected"


class KnowledgeRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class Tag(RootModel[str]):
    root: Annotated[str, Field(max_length=128, min_length=1)]


class Decision(Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Status(Enum):
    Pending = "Pending"
    Restricted = "Restricted"
    Deleted = "Deleted"
    Retained = "Retained"
    Failed = "Failed"
    Unknown = "Unknown"


class Kind(Enum):
    REVOCATION = "REVOCATION"
    DELETION = "DELETION"


class Status1(Enum):
    Pending = "Pending"
    Complete = "Complete"
    Failed = "Failed"
    Unknown = "Unknown"


class Version(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class KnowledgeError(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class KnowledgeErrorModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class KnowledgeDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    scope: KnowledgeScope
    scope_ref: UUID
    department_id: UUID | None
    category: Annotated[str, Field(max_length=128, min_length=1)]
    classification_ref: UUID
    folder_ref: UUID | None
    tags: list[Tag]
    source_id: UUID
    source_version: Annotated[str, Field(max_length=256, min_length=1)]
    original_object_ref: UUID
    license_ref: UUID
    retention_policy_id: UUID
    acl_policy_ref: UUID
    valid_from: AwareDatetime | None
    valid_until: AwareDatetime | None


class KnowledgeDocumentDataView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    owner_id: UUID
    definition: KnowledgeDefinition
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    acl_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: KnowledgeContentStatus
    parse_state: KnowledgeProcessingState
    parsed_content_ref: UUID | None
    index_state: KnowledgeIndexState
    index_manifest_id: UUID | None
    review_state: KnowledgeReviewState
    review_ref: UUID | None
    submission_id: UUID | None
    snapshot_version: Version | None
    active_doc_version: Version | None
    processing_result_ref: Annotated[str | None, Field(min_length=1)]
    propagation_result_ref: Annotated[str | None, Field(min_length=1)]


class KnowledgeDocumentDeletedView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: Literal["Deleted"]
    tombstone_id: UUID
    deleted_at: AwareDatetime
    deleted_by: UUID
    policy_ref: UUID
    propagation_result_ref: Annotated[str, Field(min_length=1)]


class KnowledgeSubmissionDataView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    submission_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    snapshot_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    snapshot_ref: UUID
    definition: KnowledgeDefinition
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    submitted_by: UUID
    submitted_at: AwareDatetime | None
    scope_ref: UUID
    policy_ref: UUID
    status: KnowledgeContentStatus
    review_state: KnowledgeReviewState
    review_ref: UUID | None
    index_state: KnowledgeIndexState
    index_manifest_id: UUID | None
    published_doc_id: UUID | None
    published_doc_version: Version | None
    processing_result_ref: Annotated[str | None, Field(min_length=1)]
    propagation_result_ref: Annotated[str | None, Field(min_length=1)]


class KnowledgeSubmissionDeletedView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    submission_id: UUID
    snapshot_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: Literal["Deleted"]
    tombstone_id: UUID
    deleted_at: AwareDatetime
    deleted_by: UUID
    policy_ref: UUID
    propagation_result_ref: Annotated[str, Field(min_length=1)]


class KnowledgeDocumentCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: UUID | None
    definition: KnowledgeDefinition


class KnowledgeDocumentPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: KnowledgeDefinition


class KnowledgeSubmissionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class KnowledgeDocumentSubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class KnowledgeSubmissionSubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class KnowledgeReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    submission_id: UUID
    snapshot_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    decision: Decision
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]


class KnowledgePublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    submission_id: UUID
    snapshot_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    review_ref: UUID
    policy_ref: UUID
    index_profile_ref: UUID
    consumer_set: Annotated[list[UUID], Field(min_length=1)]


class KnowledgeDocumentRemovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    consumer_set: Annotated[list[UUID], Field(min_length=1)]


class KnowledgeSubmissionRemovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    policy_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    consumer_set: Annotated[list[UUID], Field(min_length=1)]


class KnowledgeConsumerReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consumer_ref: UUID
    status: Status
    confirmed_at: AwareDatetime | None
    evidence_refs: list[KnowledgeRef]
    retention_decision_ref: UUID | None
    error: KnowledgeError | None


class KnowledgePropagationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    propagation_id: UUID
    resource_id: UUID
    resource_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    kind: Kind
    policy_ref: UUID
    consumer_set: Annotated[list[UUID], Field(min_length=1)]
    status: Status1
    receipts: list[KnowledgeConsumerReceipt]
    result_ref: Annotated[str, Field(min_length=1)]
    error: KnowledgeError | None


class KnowledgeDocumentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[KnowledgeDocumentDataView | KnowledgeDocumentDeletedView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class KnowledgeSubmissionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[KnowledgeSubmissionDataView | KnowledgeSubmissionDeletedView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
