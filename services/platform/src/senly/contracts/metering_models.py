from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class MeteringText(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class MeteringMetadata(BaseModel):
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime


class BudgetScopeKind(Enum):
    ENVIRONMENT = "ENVIRONMENT"
    ORGANIZATION = "ORGANIZATION"
    DEPARTMENT = "DEPARTMENT"
    COST_CENTER = "COST_CENTER"
    EMPLOYEE = "EMPLOYEE"
    SERVICE = "SERVICE"
    APPLICATION = "APPLICATION"
    RUN = "RUN"
    CALL_CLASS = "CALL_CLASS"


class BudgetScopeState(Enum):
    Draft = "Draft"
    Active = "Active"
    Disabled = "Disabled"
    Expired = "Expired"


class BudgetScopeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent_scope_id: UUID | None
    scope_kind: BudgetScopeKind
    subject_ref: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    requested_limit_amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    reason: Annotated[str, Field(min_length=1)]
    evidence_refs: Annotated[list[UUID], Field(min_length=1)]


class BudgetScopeView(MeteringMetadata):
    model_config = ConfigDict(extra="forbid")
    scope_id: UUID
    parent_scope_id: UUID | None
    scope_kind: BudgetScopeKind
    subject_ref: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    limit_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    confirmed_amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    reserved_amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    state: BudgetScopeState
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    approval_ref: UUID | None
    approved_by: UUID | None
    approved_at: AwareDatetime | None
    latest_adjustment_ref: UUID


class BudgetAdjustmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    requested_limit_amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    reason: Annotated[str, Field(min_length=1)]
    evidence_refs: Annotated[list[UUID], Field(min_length=1)]


class Decision(Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class BudgetApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    expected_scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    decision: Decision
    reason: Annotated[str, Field(min_length=1)]
    evidence_refs: Annotated[list[UUID], Field(min_length=1)]


class BudgetAdjustmentState(Enum):
    Pending = "Pending"
    Approved = "Approved"
    Rejected = "Rejected"
    Superseded = "Superseded"


class BudgetAdjustmentView(MeteringMetadata):
    model_config = ConfigDict(extra="forbid")
    adjustment_id: UUID
    scope_id: UUID
    expected_scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    requested_limit_amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    reason: Annotated[str, Field(min_length=1)]
    evidence_refs: Annotated[list[UUID], Field(min_length=1)]
    state: BudgetAdjustmentState
    reviewed_by: UUID | None
    reviewed_at: AwareDatetime | None
    approval_ref: UUID | None
    review_reason: Annotated[str | None, Field(min_length=1)]


class MeteringUsageState(Enum):
    Known = "Known"
    Unknown = "Unknown"
    NotApplicable = "NotApplicable"


class MeteringUsageRole(Enum):
    TOTAL = "TOTAL"
    SUBSET = "SUBSET"
    INDEPENDENT = "INDEPENDENT"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class MeteringUsageCategory(Enum):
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


class MeteringNativeUsageEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_field: Annotated[str, Field(min_length=1)]
    native_unit: Annotated[str, Field(max_length=32, min_length=1)]
    quantity: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    state: MeteringUsageState
    category: MeteringUsageCategory
    accounting_role: MeteringUsageRole
    included_in: list[MeteringText]
    reason: Annotated[str | None, Field(min_length=1)]
    evidence_ref: Annotated[str | None, Field(min_length=1)]


class ModelCallSendState(Enum):
    Prepared = "Prepared"
    Sending = "Sending"
    Sent = "Sent"
    NotSent = "NotSent"
    SendUnknown = "SendUnknown"


class ModelCallUsageState(Enum):
    Pending = "Pending"
    Known = "Known"
    Unknown = "Unknown"
    Reconciled = "Reconciled"


class InitiatorType(Enum):
    EMPLOYEE = "EMPLOYEE"
    SERVICE = "SERVICE"


class TriggerOrigin(Enum):
    INTERACTIVE = "INTERACTIVE"
    PERSONAL_SCHEDULE = "PERSONAL_SCHEDULE"
    DEPARTMENT_SCHEDULE = "DEPARTMENT_SCHEDULE"
    EVALUATION = "EVALUATION"
    KNOWLEDGE_IMPORT = "KNOWLEDGE_IMPORT"
    AGENT = "AGENT"
    SYSTEM = "SYSTEM"


class ModelCallAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initiator_type: InitiatorType
    initiator_id: UUID
    executor_id: UUID
    initiator_employee_id: UUID | None
    service_principal_id: UUID | None
    owner_org_id: UUID
    department_id: UUID | None
    responsible_employee_id: UUID | None
    cost_center_id: UUID | None
    organization_snapshot_ref: UUID
    trigger_origin: TriggerOrigin
    schedule_id: UUID | None
    delegation_id: UUID | None


class ModelCallConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: UUID
    model_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    model_version: Annotated[str, Field(max_length=200, min_length=1)]
    configuration_ref: UUID
    pricing_version: UUID
    provider: Annotated[str, Field(max_length=100, min_length=1)]
    endpoint_ref: UUID
    region: Annotated[str, Field(max_length=100, min_length=1)]
    credential_ref: UUID
    credential_version: UUID


class BudgetReservationState(Enum):
    Open = "Open"
    Settled = "Settled"
    Released = "Released"


class BudgetReservationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope_id: UUID
    call_id: UUID
    amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    status: BudgetReservationState
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    estimate_basis_ref: UUID
    settled_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    resolution_ref: UUID | None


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


class ModelCallView(MeteringMetadata):
    model_config = ConfigDict(extra="forbid")
    call_id: UUID
    run_id: UUID
    step_id: UUID
    parent_call_id: UUID | None
    application_id: UUID
    execution_manifest_id: UUID
    attribution: ModelCallAttribution
    configuration: ModelCallConfiguration
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    request_id: UUID
    trace_id: Annotated[str, Field(pattern="^[a-f0-9]{32}$")]
    span_id: Annotated[str, Field(pattern="^[a-f0-9]{16}$")]
    provider_request_id: Annotated[str | None, Field(max_length=256, min_length=1)]
    send_state: ModelCallSendState
    usage_state: ModelCallUsageState
    sent_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    request_ref: Annotated[str, Field(min_length=1)]
    response_ref: Annotated[str | None, Field(min_length=1)]
    raw_usage_ref: Annotated[str | None, Field(min_length=1)]
    usage_definition_ref: UUID
    native_usage: list[MeteringNativeUsageEntry]
    actual_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    cost_source_ref: Annotated[str | None, Field(min_length=1)]
    reservations: Annotated[list[BudgetReservationView], Field(min_length=1)]
    reconciliation_ref: UUID | None
    correction_refs: list[UUID]
    error: Error | None


class MeteringCostKind(Enum):
    PROVIDER_USAGE = "PROVIDER_USAGE"
    RESOURCE_ALLOCATION = "RESOURCE_ALLOCATION"


class PricingRate(BaseModel):
    model_config = ConfigDict(extra="forbid", regex_engine="python-re")
    source_field: Annotated[str, Field(min_length=1)]
    native_unit: Annotated[str, Field(max_length=32, min_length=1)]
    unit_amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    units_per_rate: Annotated[
        str, Field(pattern="^([1-9][0-9]{0,15}(\\.[0-9]{1,8})?|0\\.(?=[0-9]{0,7}[1-9])[0-9]{1,8})$")
    ]
    cost_kind: MeteringCostKind
    allocation_rule_ref: UUID | None


class PricingVersionView(MeteringMetadata):
    model_config = ConfigDict(extra="forbid")
    pricing_version: UUID
    model_id: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    rates: Annotated[list[PricingRate], Field(min_length=1)]
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    source_ref: Annotated[str, Field(min_length=1)]
    approval_ref: UUID


class BillLineState(Enum):
    Matched = "Matched"
    Unmatched = "Unmatched"
    Disputed = "Disputed"


class BillLineView(MeteringMetadata):
    model_config = ConfigDict(extra="forbid")
    bill_line_id: UUID
    bill_id: UUID
    call_id: UUID | None
    provider_request_id: Annotated[str | None, Field(max_length=256, min_length=1)]
    pricing_version: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    amount: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    native_usage: list[MeteringNativeUsageEntry]
    cost_kind: MeteringCostKind
    allocation_rule_ref: UUID | None
    period_start: AwareDatetime
    period_end: AwareDatetime
    source_ref: Annotated[str, Field(min_length=1)]
    source_version: Annotated[str, Field(min_length=1)]
    received_at: AwareDatetime
    state: BillLineState


class UsageReconciliationState(Enum):
    Pending = "Pending"
    Matched = "Matched"
    CorrectionRequired = "CorrectionRequired"
    Unknown = "Unknown"
    NotApplicable = "NotApplicable"


class UsageReconciliationView(MeteringMetadata):
    model_config = ConfigDict(extra="forbid")
    reconciliation_id: UUID
    call_id: UUID
    call_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    pricing_version: UUID
    bill_line_refs: list[UUID]
    original_usage_ref: Annotated[str | None, Field(min_length=1)]
    assessed_usage: list[MeteringNativeUsageEntry]
    assessed_amount: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    state: UsageReconciliationState
    reason: Annotated[str, Field(min_length=1)]
    evidence_refs: Annotated[list[UUID], Field(min_length=1)]
    correction_refs: list[UUID]
    reviewed_by: UUID | None
    reviewed_at: AwareDatetime | None
    review_ref: UUID | None


class BudgetScopePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BudgetScopeView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class BudgetAdjustmentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BudgetAdjustmentView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ModelCallPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ModelCallView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class PricingVersionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[PricingVersionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class BillLinePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BillLineView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class UsageReconciliationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[UsageReconciliationView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
