from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class GovernanceEvidenceItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class GovernanceMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_by: UUID
    created_at: AwareDatetime


class Outcome(Enum):
    Accepted = "Accepted"
    Succeeded = "Succeeded"
    Rejected = "Rejected"
    Failed = "Failed"
    Unknown = "Unknown"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class IntegrityState(Enum):
    Pending = "Pending"
    Complete = "Complete"
    Gap = "Gap"


class AuditEventView(GovernanceMetadata):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    event_type: Annotated[str, Field(max_length=4000, min_length=1)]
    run_id: UUID | None
    step_id: UUID | None
    trace_id: Annotated[str | None, Field(pattern="^[a-f0-9]{32}$")]
    span_id: Annotated[str | None, Field(pattern="^[a-f0-9]{16}$")]
    parent_span_id: Annotated[str | None, Field(pattern="^[a-f0-9]{16}$")]
    actor_id: UUID
    occurred_at: AwareDatetime
    sequence: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    object_ref: Annotated[str, Field(max_length=4000, min_length=1)]
    object_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    outcome: Outcome
    evidence_refs: list[EvidenceRef]
    retention_policy_id: UUID
    correction_of: UUID | None
    correction_reason: Annotated[str | None, Field(min_length=1)]
    integrity_state: IntegrityState


class AuditCorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[GovernanceEvidenceItem], Field(min_length=1)]
    corrected_result_ref: Annotated[str, Field(max_length=4000, min_length=1)]
    policy_ref: UUID


class AuditExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    scope_ref: UUID
    purpose: Annotated[str, Field(max_length=4000, min_length=1)]
    field_policy_ref: UUID
    retention_policy_id: UUID


class AuditPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AuditEventView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class IncidentState(Enum):
    Open = "Open"
    Acknowledged = "Acknowledged"
    Investigating = "Investigating"
    Recovered = "Recovered"
    Resolved = "Resolved"


class Severity(Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class RecoveryEvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class IncidentView(GovernanceMetadata):
    model_config = ConfigDict(extra="forbid")
    state: IncidentState
    category: Annotated[str, Field(max_length=4000, min_length=1)]
    severity: Severity
    run_id: UUID | None
    step_id: UUID | None
    scope_ref: UUID
    condition_version: UUID
    owner_id: UUID
    response_deadline: AwareDatetime
    escalation_policy_ref: UUID
    acknowledged_by: UUID | None
    acknowledged_at: AwareDatetime | None
    recovered_at: AwareDatetime | None
    resolved_by: UUID | None
    resolved_at: AwareDatetime | None
    recovery_evidence_refs: list[RecoveryEvidenceRef]
    verification_ref: UUID | None
    unresolved_item_refs: list[UUID]


class IncidentAcknowledgeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    response_plan_ref: UUID


class IncidentResolveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    recovery_evidence_refs: Annotated[list[GovernanceEvidenceItem], Field(min_length=1)]
    verification_ref: UUID
    unresolved_items_snapshot_ref: UUID


class IncidentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[IncidentView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class State(Enum):
    Pending = "Pending"
    Ready = "Ready"
    Failed = "Failed"
    Unknown = "Unknown"


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class Error(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class GovernanceExportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    export_id: UUID
    run_id: UUID
    job_id: UUID
    scope_snapshot_ref: UUID
    state: State
    result_ref: Annotated[str | None, Field(min_length=1)]
    checksum: Annotated[str | None, Field(pattern="^[a-f0-9]{64}$")]
    error: Error | None


class Decision(Enum):
    VERIFY = "VERIFY"
    REJECT = "REJECT"
    NEED_EVIDENCE = "NEED_EVIDENCE"


class UsageCorrectionReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    decision: Decision
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[GovernanceEvidenceItem], Field(min_length=1)]


class UsageCorrectionState(Enum):
    Pending = "Pending"
    Verified = "Verified"
    Rejected = "Rejected"
    Unknown = "Unknown"


class State1(Enum):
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


class CorrectedUsageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_field: Annotated[str, Field(min_length=1)]
    native_unit: Annotated[str, Field(min_length=1)]
    quantity: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    state: State1
    category: Category | None = None
    accounting_role: AccountingRole | None = None
    included_in: list[IncludedInItem] | None = None
    reason: Annotated[str | None, Field(min_length=1)] = None
    evidence_ref: Annotated[str | None, Field(min_length=1)] = None


class UsageCorrectionView(GovernanceMetadata):
    model_config = ConfigDict(extra="forbid")
    call_id: UUID
    correction_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    previous_correction_id: UUID | None
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[GovernanceEvidenceItem], Field(min_length=1)]
    bill_ref: UUID
    original_usage_ref: Annotated[str, Field(max_length=4000, min_length=1)]
    pricing_version: UUID
    corrected_usage: list[CorrectedUsageItem]
    corrected_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    state: UsageCorrectionState
    reviewed_by: UUID | None
    reviewed_at: AwareDatetime | None
    review_ref: UUID | None


class UsageCorrectionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[UsageCorrectionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class Items(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_field: Annotated[str, Field(min_length=1)]
    native_unit: Annotated[str, Field(min_length=1)]
    quantity: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    state: State1
    category: Category | None = None
    accounting_role: AccountingRole | None = None
    included_in: list[IncludedInItem] | None = None
    reason: Annotated[str | None, Field(min_length=1)] = None
    evidence_ref: Annotated[str | None, Field(min_length=1)] = None


class UsageCorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    call_id: UUID
    correction_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[GovernanceEvidenceItem], Field(min_length=1)]
    bill_ref: UUID
    pricing_version: UUID
    corrected_usage: list[Items]
    corrected_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
