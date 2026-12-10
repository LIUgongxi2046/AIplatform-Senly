from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field, RootModel


# 共同Schema先行校验完整协议，DTO负责字段转换。
class Kind(Enum):
    EMPLOYEE = "EMPLOYEE"
    SERVICE = "SERVICE"


class Kind1(Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class WaitDecision1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind1


class WaitDecision2(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["ANSWER"]
    answer: Any


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class Locator(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["text"]
    text_start: Annotated[int, Field(ge=0)]
    text_end: Annotated[int, Field(ge=1)]


class BboxItem(RootModel[float]):
    root: Annotated[float, Field(ge=0.0, le=1.0)]


class Locator1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pdf"]
    page: Annotated[int, Field(ge=1)]
    bbox: Annotated[list[BboxItem], Field(max_length=4, min_length=4)]


class ControlledResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_ref: Annotated[str, Field(min_length=1)]
    schema_id: AnyUrl
    schema_version: Annotated[str, Field(pattern="^[0-9]+\\.[0-9]+\\.[0-9]+$")]
    content: Any


class CreateUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=255, min_length=1)]
    media_type: Annotated[str, Field(max_length=128, min_length=1)]
    size: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class CompleteUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class Type(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class CloudDeliveryState(Enum):
    Pending = "Pending"
    Delivered = "Delivered"
    Failed = "Failed"


class State(Enum):
    Known = "Known"
    Unknown = "Unknown"
    NotApplicable = "NotApplicable"


class Category(Enum):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"
    TOTAL = "TOTAL"
    CACHE_READ = "CACHE_READ"
    CACHE_WRITE = "CACHE_WRITE"
    REASONING = "REASONING"
    AUDIO = "AUDIO"
    IMAGE = "IMAGE"
    CHARACTER = "CHARACTER"
    REQUEST = "REQUEST"
    OTHER = "OTHER"


class AccountingRole(Enum):
    TOTAL = "TOTAL"
    SUBSET = "SUBSET"
    INDEPENDENT = "INDEPENDENT"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class IncludedInItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class NativeUsageEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_field: Annotated[str, Field(min_length=1)]
    native_unit: Annotated[str, Field(min_length=1)]
    quantity: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    state: State
    category: Category | None = None
    accounting_role: AccountingRole | None = None
    included_in: list[IncludedInItem] | None = None
    reason: Annotated[str | None, Field(min_length=1)] = None
    evidence_ref: Annotated[str | None, Field(min_length=1)] = None


class UsageState(Enum):
    Pending = "Pending"
    Known = "Known"
    Unknown = "Unknown"
    Reconciled = "Reconciled"


class PrincipalView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal_id: UUID
    kind: Kind
    display_name: Annotated[str, Field(max_length=200, min_length=1)]
    status: Annotated[str, Field(min_length=1)]


class MembershipView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organization_id: UUID
    organization_name: str | None = None
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    membership_id: UUID | None = None
    position_id: UUID | None = None
    role_ids: list[UUID] | None = None


class CapabilityView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    action: Annotated[str, Field(max_length=64, min_length=1)]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]


class SessionScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope_id: UUID
    scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    environment_id: UUID
    organization_id: UUID
    membership_id: UUID
    position_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1, pattern="\\S")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    selected_at: AwareDatetime
    expires_at: AwareDatetime


class SessionScopeSelectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    membership_id: UUID
    position_id: UUID
    purpose: Annotated[str, Field(max_length=128, min_length=1, pattern="\\S")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    expected_scope_version: Annotated[str | None, Field(pattern="^[1-9][0-9]*$")]


class SessionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal: PrincipalView
    memberships: list[MembershipView]
    capabilities: list[CapabilityView]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    current_scope: SessionScope | None = None


class WaitDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: WaitDecision1 | WaitDecision2
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evidence_refs: list[EvidenceRef]


class WaitDecisionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class KnowledgeQueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, Field(max_length=32000, min_length=1, pattern="\\S")]
    resource_ids: Annotated[list[UUID], Field(max_length=100)]
    profile_id: UUID
    run_id: UUID
    step_id: UUID


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    reference_id: UUID
    doc_id: UUID
    doc_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    chunk_id: UUID
    source_ref: Annotated[str, Field(min_length=1)]
    section_path: list[str]
    locator: Locator | Locator1
    content_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    acl_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    excerpt: Annotated[str, Field(min_length=1)]
    retrieved_at: AwareDatetime
    score: float | None


class ReferenceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: Reference
    source_access_ref: Annotated[str, Field(min_length=1)]


class CreateUploadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    upload_id: UUID
    write_url: AnyUrl
    expires_at: AwareDatetime


class CompleteUploadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    job_id: UUID


class ExecuteActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    parameter_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class DependencyVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class PublishReleaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evaluation_id: UUID
    dependency_versions: Annotated[list[DependencyVersion], Field(min_length=1)]


class PublishReleaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest_id: UUID


class StartEvaluationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest_id: UUID
    dataset_version: UUID
    evaluator_version: UUID


class StartEvaluationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evaluation_id: UUID
    run_id: UUID


class CreateContextGrantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_session_id: UUID
    types: Annotated[list[Type], Field(min_length=1)]
    targets: Annotated[list[UUID], Field(min_length=1)]
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    expires_at: AwareDatetime


class CreateContextGrantResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class StopDeviceActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1)]


class StopDeviceActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stop_request_id: UUID
    cloud_delivery_state: CloudDeliveryState
    local_input_stopped: bool | None


class UsageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_id: UUID
    initiator_id: UUID
    run_id: UUID
    step_id: UUID
    native_usage: list[NativeUsageEntry]
    native_usage_ref: Annotated[str | None, Field(min_length=1)]
    actual_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    pricing_version: UUID
    usage_state: UsageState
    created_at: AwareDatetime


class UsagePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[UsageItem]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
