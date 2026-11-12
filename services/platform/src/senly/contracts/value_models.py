from __future__ import annotations

from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class ValueEvidenceItem(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class ValueMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_by: UUID
    created_at: AwareDatetime


class AdoptionCohortDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=4000, min_length=1)]
    scope_ref: UUID
    use_case_id: UUID | None
    start_at: AwareDatetime
    end_at: AwareDatetime
    task_set_snapshot_ref: UUID
    eligibility_rule_version: UUID
    baseline_ref: UUID | None
    comparison_ref: UUID | None
    measurement_policy_ref: UUID


class Adoption(Enum):
    UNUSED = "UNUSED"
    ORIGINAL = "ORIGINAL"
    MODIFIED = "MODIFIED"
    ABANDONED = "ABANDONED"
    REFUSED = "REFUSED"
    ASSISTED = "ASSISTED"


class AdoptionTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    business_key: Annotated[str, Field(max_length=4000, min_length=1)]
    source_task_ref: Annotated[str, Field(max_length=4000, min_length=1)]
    run_id: UUID | None
    eligible: bool
    entered_ai: bool
    adoption: Adoption
    business_complete: bool
    quality_accepted: bool
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[ValueEvidenceItem], Field(min_length=1)]
    occurred_at: AwareDatetime
    supersedes_record_id: UUID | None


class AdoptionTaskRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: UUID
    task_cohort_id: UUID
    recorded_by: UUID
    recorded_at: AwareDatetime
    observation: AdoptionTaskInput


class AdoptionTaskPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AdoptionTaskRecord]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class Decision(Enum):
    CONFIRM = "CONFIRM"
    NEED_EVIDENCE = "NEED_EVIDENCE"
    REJECT = "REJECT"


class ValueCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    snapshot_ref: UUID
    decision: Decision
    reason: Annotated[str, Field(max_length=4000, min_length=1)]
    evidence_refs: Annotated[list[ValueEvidenceItem], Field(min_length=1)]


class AdoptionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_set_snapshot_ref: UUID
    all_tasks: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    eligible: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    entered_ai: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    adopted_original: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    adopted_modified: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    adopted_completed: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    completed: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    quality_accepted: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    unused: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    abandoned: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    refused: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    assisted: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    cancelled: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    failed: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    waiting: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    timed_out: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    unknown: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")]
    metric_result_ref: UUID | None


class AdoptionView(ValueMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: AdoptionCohortDefinition
    summary: AdoptionSummary
    verification_ref: UUID | None
    business_confirmation_ref: UUID | None


class MeasurementKind(Enum):
    ACTUAL = "ACTUAL"
    ESTIMATE = "ESTIMATE"


class ValueRecordDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_cohort_id: UUID
    scope_ref: UUID
    start_at: AwareDatetime
    end_at: AwareDatetime
    measurement_policy_ref: UUID
    baseline_ref: UUID | None
    comparison_ref: UUID | None
    full_time_ref: UUID | None
    cost_ref: UUID | None
    cash_benefit_ref: UUID | None
    released_hours_ref: UUID | None
    working_capital_ref: UUID | None
    incremental_revenue_ref: UUID | None
    profit_contribution_ref: UUID | None
    allocation_policy_ref: UUID
    attribution_limits: Annotated[str, Field(max_length=4000, min_length=1)]
    measurement_kind: MeasurementKind
    assumptions_ref: UUID | None


class ValueRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ValueRecordDefinition
    evidence_refs: Annotated[list[ValueEvidenceItem], Field(min_length=1)]


class CalculationState(Enum):
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    OBSERVED = "OBSERVED"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class ValueRecordView(ValueMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: ValueRecordDefinition
    calculation_state: CalculationState
    calculation_result_ref: UUID | None
    verification_ref: UUID | None
    finance_decision_ref: UUID | None
    confirmed_by: UUID | None
    confirmed_at: AwareDatetime | None


class Category(Enum):
    CONTENT = "CONTENT"
    DATA = "DATA"
    RULE = "RULE"
    INTERFACE = "INTERFACE"
    PERMISSION = "PERMISSION"
    PRODUCT = "PRODUCT"
    DEVICE = "DEVICE"
    VOICE = "VOICE"
    USAGE = "USAGE"
    TRAINING = "TRAINING"


class SupportDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Category
    description: Annotated[str, Field(max_length=4000, min_length=1)]
    scope_ref: UUID
    run_id: UUID | None
    device_id: UUID | None
    task_cohort_id: UUID | None
    evidence_permission_ref: UUID | None
    contact_ref: UUID


class SupportRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    asset_version_ref: UUID
    resolution_ref: UUID
    support_effort_ref: UUID
    notification_ref: UUID
    evidence_refs: Annotated[list[ValueEvidenceItem], Field(min_length=1)]


class Decision1(Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    NEED_EVIDENCE = "NEED_EVIDENCE"


class SupportVerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    run_id: UUID
    independent_operation_ref: UUID
    business_receipt_ref: UUID | None
    decision: Decision1
    evidence_refs: Annotated[list[ValueEvidenceItem], Field(min_length=1)]


class State(Enum):
    Open = "Open"
    Assigned = "Assigned"
    Resolved = "Resolved"
    VerificationFailed = "VerificationFailed"
    Verified = "Verified"
    Closed = "Closed"


class SupportItemView(ValueMetadata):
    model_config = ConfigDict(extra="forbid")
    definition: SupportDefinition
    requester_id: UUID
    owner_id: UUID | None
    state: State
    resolution_ref: UUID | None
    asset_version_ref: UUID | None
    support_effort_ref: UUID | None
    notification_ref: UUID | None
    verification_ref: UUID | None
    confirmation_ref: UUID | None
    confirmed_by: UUID | None


class AdoptionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AdoptionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ValueRecordPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ValueRecordView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class SupportItemPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[SupportItemView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime
