from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class ReadinessCheckKind(StrEnum):
    ACCOUNT_ENVIRONMENT = "ACCOUNT_ENVIRONMENT"
    DATA_LICENSE = "DATA_LICENSE"
    INTERFACE = "INTERFACE"
    BUSINESS_BASELINE = "BUSINESS_BASELINE"
    REAL_SAMPLES = "REAL_SAMPLES"
    ACCEPTANCE_THRESHOLDS = "ACCEPTANCE_THRESHOLDS"
    SUPPORT_PERSONNEL = "SUPPORT_PERSONNEL"
    BUSINESS_RECEIVER = "BUSINESS_RECEIVER"
    COMMITTED_RESOURCES = "COMMITTED_RESOURCES"


CHECK_KIND_LABELS = {
    ReadinessCheckKind.ACCOUNT_ENVIRONMENT: "账号与运行环境",
    ReadinessCheckKind.DATA_LICENSE: "数据许可与授权范围",
    ReadinessCheckKind.INTERFACE: "业务接口可用性",
    ReadinessCheckKind.BUSINESS_BASELINE: "业务基线记录",
    ReadinessCheckKind.REAL_SAMPLES: "真实任务样本",
    ReadinessCheckKind.ACCEPTANCE_THRESHOLDS: "专属验收阈值",
    ReadinessCheckKind.SUPPORT_PERSONNEL: "支持与维护人员",
    ReadinessCheckKind.BUSINESS_RECEIVER: "业务接收人确认",
    ReadinessCheckKind.COMMITTED_RESOURCES: "预算与工时投入承诺",
}


class ReadinessCheckStatus(StrEnum):
    MISSING = "MISSING"
    VERIFYING = "VERIFYING"
    SATISFIED = "SATISFIED"
    FAILED = "FAILED"
    STALE = "STALE"


class ReadinessDecision(StrEnum):
    PENDING_EVIDENCE = "PENDING_EVIDENCE"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class UseCaseStatus(StrEnum):
    PENDING_DIAGNOSIS = "PendingDiagnosis"
    PENDING_VERIFICATION = "PendingVerification"
    ADMITTED = "Admitted"
    PILOTING = "Piloting"
    OPERATING = "Operating"
    PAUSED = "Paused"
    EXITING = "Exiting"
    EXITED = "Exited"


USE_CASE_STATUS_LABELS = {
    UseCaseStatus.PENDING_DIAGNOSIS: "待诊断",
    UseCaseStatus.PENDING_VERIFICATION: "待验证",
    UseCaseStatus.ADMITTED: "已准入",
    UseCaseStatus.PILOTING: "试点中",
    UseCaseStatus.OPERATING: "运营中",
    UseCaseStatus.PAUSED: "已暂停",
    UseCaseStatus.EXITING: "退出中",
    UseCaseStatus.EXITED: "已退出",
}

DECISION_LABELS = {
    ReadinessDecision.PENDING_EVIDENCE: "证据待补充",
    ReadinessDecision.PENDING_REVIEW: "待评审",
    ReadinessDecision.APPROVED: "已准入",
    ReadinessDecision.REJECTED: "未通过",
}

PositiveVersion = Annotated[str, Field(pattern="^[1-9][0-9]*$")]
NonEmptyText = Annotated[str, Field(min_length=1, max_length=4000, pattern="\\S")]


class FiveElements(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_type: str | None = Field(default=None, min_length=1, max_length=2000)
    interface: str | None = Field(default=None, min_length=1, max_length=2000)
    decision: str | None = Field(default=None, min_length=1, max_length=2000)
    decision_inputs: list[Annotated[str, Field(min_length=1, max_length=2000)]] | None = Field(
        default=None, min_length=1
    )
    action: str | None = Field(default=None, min_length=1, max_length=2000)


class DiagnosticFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["Known", "Unknown"]
    finding: str | None = Field(default=None, min_length=1, max_length=4000)
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        default_factory=list
    )


class UseCaseDiagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    personnel: DiagnosticFinding
    collaboration: DiagnosticFinding
    technology: DiagnosticFinding


class UseCaseDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    five_elements: FiveElements
    trigger: NonEmptyText
    process_ref: UUID | None = None
    exception_rules_ref: UUID | None = None
    final_receiver_id: UUID | None = None
    business_completion_ref: UUID | None = None
    diagnosis: UseCaseDiagnosis | None = None
    baseline_ref: UUID | None = None
    sample_dataset_ref: UUID | None = None
    acceptance_scope_ref: UUID | None = None
    responsibility_ref: UUID | None = None
    resource_plan_ref: UUID | None = None
    dev_maintainer: str | None = Field(default=None, max_length=200)
    receiver_scope: str | None = Field(default=None, max_length=500)
    monthly_budget_yuan: Decimal | None = Field(default=None, ge=0)
    budget_basis: str | None = Field(default=None, max_length=4000)
    evidence_ref: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)


class UseCaseCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opportunity_id: UUID
    scene_code: str | None = Field(default=None, min_length=1, max_length=64, pattern="\\S")
    title: Annotated[str, Field(min_length=1, max_length=200, pattern="\\S")]
    owner_id: UUID
    scope_ref: UUID
    definition: UseCaseDefinition


class UseCasePatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_code: str | None = Field(default=None, min_length=1, max_length=64, pattern="\\S")
    title: Annotated[str, Field(min_length=1, max_length=200, pattern="\\S")] | None = None
    owner_id: UUID | None = None
    scope_ref: UUID | None = None
    definition: UseCaseDefinition | None = None


class UseCaseView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    use_case_id: UUID
    version: PositiveVersion
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    opportunity_id: UUID
    scene_code: str | None
    title: str
    owner_id: UUID
    owner_name: str
    scope_ref: UUID
    status: str
    status_label: str
    definition: UseCaseDefinition
    readiness_ref: UUID | None
    decision_ref: UUID | None
    exit_request_ref: UUID | None


class UseCasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[UseCaseView]
    next_cursor: str | None = None
    total: int
    as_of: AwareDatetime


class ReadinessCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReadinessCheckKind
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        default_factory=list
    )
    owner_id: UUID | None = None
    expires_at: AwareDatetime | None = None
    reason: str | None = Field(default=None, max_length=4000)
    status: ReadinessCheckStatus | None = None


class ReadinessCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReadinessCheckKind
    kind_label: str
    status: ReadinessCheckStatus
    evidence_refs: list[str]
    owner_id: UUID | None
    checked_at: AwareDatetime | None
    expires_at: AwareDatetime | None
    reason: str


class ReadinessCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    use_case_id: UUID
    revision: PositiveVersion
    owner_id: UUID
    scope_ref: UUID
    evidence_ref: UUID
    checks: list[ReadinessCheckInput] = Field(max_length=9)
    scope_version_label: str | None = Field(default=None, max_length=200)
    valid_until: AwareDatetime | None = None


class ReadinessPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: UUID | None = None
    scope_ref: UUID | None = None
    evidence_ref: UUID | None = None
    checks: list[ReadinessCheckInput] | None = Field(default=None, max_length=9)
    scope_version_label: str | None = Field(default=None, max_length=200)
    valid_until: AwareDatetime | None = None


class ReadinessView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    readiness_id: UUID
    version: PositiveVersion
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    use_case_id: UUID
    revision: PositiveVersion
    owner_id: UUID
    owner_name: str
    scope_ref: UUID
    evidence_ref: UUID
    checks: list[ReadinessCheckResult]
    decision: ReadinessDecision
    decision_label: str
    decision_ref: UUID | None
    effective: bool
    valid_until: AwareDatetime | None
    scope_version_label: str | None
    reason: str | None
    missing_conditions: list[str]
    exit_request_ref: UUID | None


class ReadinessPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ReadinessView]
    next_cursor: str | None = None
    total: int
    as_of: AwareDatetime


class PlanningReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["CONTINUE", "REQUEST_CHANGES", "DEFER", "REJECT"]
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(min_length=1)
    owner_id: UUID
    scope_ref: UUID
    reason: NonEmptyText


class PlanningApproveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    readiness_ref: UUID | None = None
    readiness_revision: PositiveVersion | None = None
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(min_length=1)
    owner_id: UUID
    scope_ref: UUID
    reason: NonEmptyText
    scope_version_label: str | None = Field(default=None, max_length=200)
    valid_until: AwareDatetime | None = None


class PlanningExitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_at: AwareDatetime
    open_items_snapshot_ref: UUID
    handoff_refs: list[UUID]
    readiness_ref: UUID | None = None
    value_record_ref: UUID | None = None
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(min_length=1)
    owner_id: UUID
    scope_ref: UUID
    reason: NonEmptyText


class ResourceDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    affected_use_case_ids: list[UUID] = Field(min_length=1)
    decision_type: Annotated[str, Field(min_length=1, max_length=64, pattern="\\S")]
    allocation_summary: NonEmptyText
    reason: NonEmptyText
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(min_length=1)


class ResourceDecisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    decision_id: UUID
    use_case_id: UUID
    affected_use_case_ids: list[UUID]
    decision_type: str
    allocation_summary: str
    reason: str
    evidence_refs: list[str]
    decided_by: UUID
    decided_by_name: str
    decided_at: AwareDatetime


class ResourceDecisionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ResourceDecisionView]
    total: int
    as_of: AwareDatetime
