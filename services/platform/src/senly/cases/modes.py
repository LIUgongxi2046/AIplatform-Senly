from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

CaseMode = Literal[
    "reminder",
    "investigation",
    "resource_plan",
    "multi_position",
    "multi_organization",
    "finance_discrepancy",
    "hr_service",
    "legal_material",
]
CASE_TYPES: dict[str, str] = {
    "reminder": "ops_reminder",
    "investigation": "ops_investigation",
    "resource_plan": "resource_plan",
    "multi_position": "multi_position",
    "multi_organization": "multi_organization",
    "finance_discrepancy": "finance_discrepancy",
    "hr_service": "hr_service",
    "legal_material": "legal_material",
}
MODE_BY_CASE_TYPE = {value: key for key, value in CASE_TYPES.items()}
STATUSES = frozenset(
    {
        "AwaitingAssignment",
        "AwaitingReceipt",
        "InProgress",
        "AwaitingHandoff",
        "WaitingExternal",
        "AwaitingAcceptance",
        "Completed",
        "Cancelled",
        "Reopened",
    }
)
TRANSITION_STATUSES: dict[str, frozenset[str]] = {
    "assign": frozenset({"AwaitingAssignment", "Reopened", "InProgress", "AwaitingReceipt"}),
    "accept": frozenset({"AwaitingReceipt"}),
    "return": frozenset({"AwaitingReceipt", "InProgress"}),
    "decide": frozenset({"InProgress"}),
    "disposal": frozenset({"InProgress"}),
    "stage": frozenset({"InProgress", "WaitingExternal"}),
    "countersign": frozenset({"InProgress", "AwaitingHandoff"}),
    "receipt": frozenset(
        {"InProgress", "AwaitingHandoff", "WaitingExternal", "AwaitingAcceptance"}
    ),
    "complete": frozenset({"AwaitingAcceptance"}),
    "reopen": frozenset({"Completed"}),
    "org_exit": frozenset(
        {"AwaitingAssignment", "AwaitingReceipt", "InProgress", "AwaitingHandoff"}
    ),
}
DECISION_NEXT_STATUS = {
    "confirm": "AwaitingAcceptance",
    "return_materials": "InProgress",
    "hold": "WaitingExternal",
}


class ModeError(ValueError):
    status_code = 409
    code = "CASE_MODE_CONFLICT"


class DecisionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirm", "return_materials", "hold"]
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")
    verified: bool
    result_refs: list[str] = Field(default_factory=list)
    decided_at: AwareDatetime
    decision_ref: UUID


class RecordModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Any
    stage: str = "created"
    decision: DecisionRecord | None = None


class ReminderProfile(ProfileModel):
    mode: Literal["reminder"] = "reminder"
    stage: str = "created"
    rule_ref: str = Field(min_length=1, max_length=4000)
    trigger_key: str = Field(min_length=1, max_length=512)
    priority_reason: str = Field(min_length=1, max_length=500)
    excluded_reason: str | None = Field(default=None, max_length=2000)


class InvestigationProfile(ProfileModel):
    mode: Literal["investigation"] = "investigation"
    stage: str = "created"
    object_type: str = Field(min_length=1, max_length=64)
    query_scope: str = Field(min_length=1, max_length=500)
    filters: dict[str, str] = Field(default_factory=dict)
    data_as_of: AwareDatetime
    snapshot_ref: str = Field(min_length=1, max_length=4000)
    object_ids: list[str] = Field(min_length=1)
    conclusion: str | None = Field(default=None, max_length=2000)
    plan_options: list[str] = Field(min_length=1)
    selected_plan: str | None = Field(default=None, max_length=200)
    resource_constraint: str | None = Field(default=None, max_length=500)
    decision: DecisionRecord | None = None


class PlanOption(RecordModel):
    name: str = Field(min_length=1, max_length=200)
    parameter_summary: str = Field(min_length=1, max_length=500)
    cost: Decimal = Field(ge=0)
    estimated_benefit: Decimal = Field(ge=0)
    benefit_is_estimate: Literal[True] = True
    constraints_satisfied: bool


class AdjustmentRecord(RecordModel):
    reason: str = Field(min_length=1, max_length=2000)
    changed_by: UUID
    changed_at: AwareDatetime


class ResourcePlanProfile(ProfileModel):
    mode: Literal["resource_plan"] = "resource_plan"
    stage: str = "created"
    objective: str = Field(min_length=1, max_length=500)
    resource_refs: list[str] = Field(min_length=1)
    constraint_version: UUID
    constraints_satisfied: bool
    plans: list[PlanOption] = Field(min_length=1)
    selected_plan: str | None = Field(default=None, max_length=200)
    adjustments: list[AdjustmentRecord] = []
    approval_ref: UUID | None = None
    decision: DecisionRecord | None = None


class PositionRole(RecordModel):
    role: str = Field(min_length=1, max_length=128)
    required: bool
    parallel: bool


class PartialResult(RecordModel):
    role: str = Field(min_length=1, max_length=128)
    result_ref: str = Field(min_length=1, max_length=4000)
    recorded_at: AwareDatetime


class MultiPositionProfile(ProfileModel):
    mode: Literal["multi_position"] = "multi_position"
    stage: str = "created"
    roles: list[PositionRole] = Field(min_length=1)
    partial_results: list[PartialResult] = []
    decision: DecisionRecord | None = None


class OrganizationShare(RecordModel):
    organization_id: UUID
    shared_fields: list[str] = Field(min_length=1)
    shared_actions: list[str] = Field(min_length=1)
    state: Literal["Invited", "Joined", "Exited"]
    exited_at: AwareDatetime | None = None


class MultiOrganizationProfile(ProfileModel):
    mode: Literal["multi_organization"] = "multi_organization"
    stage: str = "created"
    shares: list[OrganizationShare] = Field(min_length=1)
    private_field_policy: str = Field(min_length=1, max_length=500)
    unresolved_organization_ids: list[UUID] = []
    decision: DecisionRecord | None = None


class FinanceCheckItem(RecordModel):
    name: str = Field(min_length=1, max_length=200)
    source_location: str = Field(min_length=1, max_length=500)
    fact: str = Field(min_length=1, max_length=2000)
    owner: UUID


class FinanceDisposalItem(RecordModel):
    object_name: str = Field(min_length=1, max_length=200)
    expected: str = Field(min_length=1, max_length=500)
    boundary: str = Field(min_length=1, max_length=500)
    verified: bool = False


class FinanceDisposal(RecordModel):
    explanation: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[str] = Field(min_length=1)
    approval_ref: str = Field(min_length=1, max_length=256)
    decided_at: AwareDatetime
    decision_ref: UUID


class FinanceProfile(ProfileModel):
    mode: Literal["finance_discrepancy"] = "finance_discrepancy"
    stage: str = "created"
    period: str = Field(min_length=1, max_length=64)
    entity: str = Field(min_length=1, max_length=200)
    statement_ref: str = Field(min_length=1, max_length=256)
    statement_version: str = Field(min_length=1, max_length=64)
    source_amount: Decimal
    statement_amount: Decimal
    difference_amount: Decimal | None = None
    difference_reason: str = Field(min_length=1, max_length=1000)
    quality_state: Literal["Pending", "Passed", "Failed"] = "Pending"
    check_items: list[FinanceCheckItem] = Field(min_length=1)
    disposal_items: list[FinanceDisposalItem] = Field(min_length=1)
    original_approval_ref: str | None = Field(default=None, max_length=256)
    disposal: FinanceDisposal | None = None
    receipt_state: Literal["Pending", "Received"] = "Pending"
    decision: DecisionRecord | None = None

    @model_validator(mode="after")
    def recompute_difference(self) -> "FinanceProfile":
        difference = self.statement_amount - self.source_amount
        if self.difference_amount is not None and self.difference_amount != difference:
            raise ValueError("财务差异金额必须等于账单金额减源业务金额")
        self.difference_amount = difference
        return self


class HrMaterial(RecordModel):
    name: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=500)
    version: str = Field(min_length=1, max_length=64)
    delivery_condition: str = Field(min_length=1, max_length=500)


class HrStage(RecordModel):
    stage: str = Field(min_length=1, max_length=128)
    owner_id: UUID
    result: str = Field(min_length=1, max_length=500)
    at: AwareDatetime
    deadline_at: AwareDatetime
    evidence_refs: list[str] = Field(default_factory=list)


class HrProfile(ProfileModel):
    mode: Literal["hr_service"] = "hr_service"
    stage: str = "created"
    request_type: Literal["在职证明", "收入证明", "资料更正"]
    applicant: str = Field(min_length=1, max_length=200)
    applicant_id: UUID
    organization: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=500)
    policy: str = Field(min_length=1, max_length=200)
    delivery_method: Literal["电子文件", "纸质文件"]
    material_scope: str = Field(min_length=1, max_length=500)
    materials: list[HrMaterial] = Field(min_length=1)
    process_ref: str | None = Field(default=None, max_length=256)
    stages: list[HrStage] = []
    supplement_request: str | None = Field(default=None, max_length=2000)
    receipt_state: Literal["Pending", "Received"] = "Pending"


class LegalCheckItem(RecordModel):
    item: str = Field(min_length=1, max_length=200)
    location: str = Field(min_length=1, max_length=500)
    fact: str = Field(min_length=1, max_length=2000)
    owner: UUID


class LegalSignature(RecordModel):
    role: str = Field(min_length=1, max_length=128)
    material_version: str = Field(min_length=1, max_length=64)
    decision: Literal["Approved", "Rejected", "Returned"]
    evidence_refs: list[str] = Field(min_length=1)
    signed_at: AwareDatetime
    signature_ref: UUID


class LegalProfile(ProfileModel):
    mode: Literal["legal_material"] = "legal_material"
    stage: str = "created"
    material_name: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=500)
    version: str = Field(min_length=1, max_length=64)
    policy_basis: str = Field(min_length=1, max_length=200)
    clauses: list[str] = Field(min_length=1)
    pending_check: str = Field(min_length=1, max_length=500)
    professional_owner: UUID
    checks: list[LegalCheckItem] = Field(min_length=1)
    required_signers: list[str] = Field(min_length=1)
    signatures: list[LegalSignature] = []
    countersign_ref: str | None = Field(default=None, max_length=256)
    receiver_id: UUID | None = None
    body: str = ""
    receipt_state: Literal["Pending", "Received"] = "Pending"
    decision: DecisionRecord | None = None


CaseProfile = Annotated[
    ReminderProfile
    | InvestigationProfile
    | ResourcePlanProfile
    | MultiPositionProfile
    | MultiOrganizationProfile
    | FinanceProfile
    | HrProfile
    | LegalProfile,
    Field(discriminator="mode"),
]
PROFILE_MODELS: dict[str, type[ProfileModel]] = {
    "reminder": ReminderProfile,
    "investigation": InvestigationProfile,
    "resource_plan": ResourcePlanProfile,
    "multi_position": MultiPositionProfile,
    "multi_organization": MultiOrganizationProfile,
    "finance_discrepancy": FinanceProfile,
    "hr_service": HrProfile,
    "legal_material": LegalProfile,
}


def parse_profile(mode: str, value: object) -> ProfileModel:
    if mode not in PROFILE_MODELS:
        raise ModeError("未登记的事项工作模式")
    profile = PROFILE_MODELS[mode].model_validate(value)
    return profile


def profile_for_case_type(case_type: str, value: object) -> ProfileModel | None:
    mode = MODE_BY_CASE_TYPE.get(case_type)
    if mode is None:
        return None
    return parse_profile(mode, value)


def next_status(
    mode: str,
    transition: str,
    current: str,
    profile: ProfileModel,
    decision: str | None = None,
    decision_ref: UUID | None = None,
    now: datetime | None = None,
) -> str:
    if mode not in PROFILE_MODELS:
        raise ModeError("未登记的事项工作模式")
    if current not in STATUSES:
        raise ModeError("事项当前状态未登记")
    if current not in TRANSITION_STATUSES.get(transition, frozenset()):
        raise ModeError("当前事项状态不允许该操作")
    moment = datetime.now(UTC) if now is None else now
    if transition == "assign":
        return "AwaitingReceipt"
    if transition == "accept":
        return "InProgress"
    if transition == "return":
        return "AwaitingAssignment"
    if transition == "decide":
        if decision not in DECISION_NEXT_STATUS:
            raise ModeError("处理决定未登记")
        _guard_decision(mode, profile, decision)
        if decision == "confirm" and mode == "finance_discrepancy":
            return "InProgress"
        if decision == "confirm" and mode == "legal_material":
            return "AwaitingHandoff"
        return DECISION_NEXT_STATUS[decision]
    if transition == "disposal":
        _guard_finance_disposal(profile)
        return "AwaitingAcceptance"
    if transition == "stage":
        _guard_hr_stage(profile)
        return "InProgress"
    if transition == "countersign":
        _guard_countersign(mode, profile, decision)
        return "AwaitingAcceptance" if signatures_complete(profile) else "AwaitingHandoff"
    if transition == "receipt":
        _guard_receipt(mode, profile)
        return "AwaitingAcceptance"
    if transition == "complete":
        _guard_complete(mode, profile, now=moment)
        return "Completed"
    if transition == "reopen":
        return "Reopened"
    if transition == "org_exit":
        if mode != "multi_organization":
            raise ModeError("只有多组织协作事项可以退出组织")
        return "WaitingExternal"
    raise ModeError("事项状态迁移未登记")


def _guard_decision(mode: str, profile: ProfileModel, decision: str) -> None:
    if decision == "confirm":
        if mode == "investigation":
            assert isinstance(profile, InvestigationProfile)
            if not (profile.conclusion and profile.conclusion.strip()):
                raise ModeError("调查结论是确认的前提")
            if profile.selected_plan not in profile.plan_options:
                raise ModeError("处理方案必须来自已登记选项")
        if mode == "resource_plan":
            assert isinstance(profile, ResourcePlanProfile)
            if not profile.constraints_satisfied:
                raise ModeError("资源方案缺少当前有效约束核查")
            selected = [plan for plan in profile.plans if plan.name == profile.selected_plan]
            if not selected:
                raise ModeError("需要选择已登记的资源方案")
            if not selected[0].constraints_satisfied:
                raise ModeError("所选资源方案不满足当前约束")
        if mode == "multi_organization":
            assert isinstance(profile, MultiOrganizationProfile)
            joined = [share for share in profile.shares if share.state == "Joined"]
            if not joined:
                raise ModeError("多组织协作需要至少一个已加入组织")
        if mode == "finance_discrepancy":
            assert isinstance(profile, FinanceProfile)
            if profile.quality_state != "Passed":
                raise ModeError("财务差异核查未通过质量检查")
        if mode == "legal_material":
            assert isinstance(profile, LegalProfile)
            if not profile.checks:
                raise ModeError("法务材料缺少核查项")
    if decision == "return_materials":
        if mode == "finance_discrepancy":
            assert isinstance(profile, FinanceProfile)
            profile.quality_state = "Pending"
        if mode == "legal_material":
            assert isinstance(profile, LegalProfile)
            profile.stage = "materials_returned"
    if decision == "hold":
        if mode == "multi_organization":
            assert isinstance(profile, MultiOrganizationProfile)
            if not profile.unresolved_organization_ids:
                raise ModeError("多组织等待需要登记未结组织")


def _guard_finance_disposal(profile: ProfileModel) -> None:
    assert isinstance(profile, FinanceProfile)
    if profile.decision is None or profile.decision.decision != "confirm":
        raise ModeError("财务差异处置需要先确认核查记录")
    if any(not item.verified for item in profile.disposal_items):
        raise ModeError("财务动作前核对仍有未确认项")


def _guard_hr_stage(profile: ProfileModel) -> None:
    assert isinstance(profile, HrProfile)
    if not profile.process_ref:
        raise ModeError("人事服务需要先提交原人事流程")


def signatures_complete(profile: ProfileModel) -> bool:
    if not isinstance(profile, LegalProfile):
        return False
    latest: dict[str, LegalSignature] = {}
    for signature in profile.signatures:
        latest[signature.role] = signature
    return all(
        role in latest
        and latest[role].decision == "Approved"
        and latest[role].material_version == profile.version
        for role in profile.required_signers
    )


def _guard_countersign(mode: str, profile: ProfileModel, decision: str | None) -> None:
    if mode != "legal_material":
        raise ModeError("只有法务行政材料需要会签")
    assert isinstance(profile, LegalProfile)
    if decision not in {"Approved", "Rejected", "Returned"}:
        raise ModeError("会签决定未登记")


def _guard_receipt(mode: str, profile: ProfileModel) -> None:
    if mode == "hr_service":
        assert isinstance(profile, HrProfile)
        if not profile.process_ref:
            raise ModeError("人事服务进度缺少原流程编号")
    elif mode == "legal_material":
        assert isinstance(profile, LegalProfile)
        if not signatures_complete(profile):
            raise ModeError("会签尚未全部通过，不能接收材料")
    elif mode == "finance_discrepancy":
        assert isinstance(profile, FinanceProfile)
        if profile.disposal is None:
            raise ModeError("财务差异处置尚未确认")


def _guard_complete(mode: str, profile: ProfileModel, now: datetime) -> None:
    if mode == "hr_service":
        assert isinstance(profile, HrProfile)
        if profile.receipt_state != "Received":
            raise ModeError("人事服务结果尚未接收")
    if mode == "legal_material":
        assert isinstance(profile, LegalProfile)
        if profile.receipt_state != "Received":
            raise ModeError("会签材料尚未接收")
    if mode == "finance_discrepancy":
        assert isinstance(profile, FinanceProfile)
        if profile.receipt_state != "Received":
            raise ModeError("财务差异结果尚未接收")
    if mode == "multi_organization":
        assert isinstance(profile, MultiOrganizationProfile)
        if profile.unresolved_organization_ids:
            raise ModeError("仍有未结组织责任，不能完成事项")
    if mode == "resource_plan":
        assert isinstance(profile, ResourcePlanProfile)
        if not profile.constraints_satisfied:
            raise ModeError("资源方案约束核查无效")
    if mode == "reminder":
        assert isinstance(profile, ReminderProfile)
        if not profile.excluded_reason and profile.stage not in {
            "resolved",
            "AwaitingAcceptance",
        }:
            raise ModeError("提醒需要登记处置结果或有据排除")


DELIVERY_TRANSITIONS = {
    ("Pending", "Delivered"),
    ("Pending", "Failed"),
    ("Pending", "Unknown"),
    ("Delivered", "Received"),
    ("Unknown", "Delivered"),
    ("Unknown", "Failed"),
}


def delivery_next_status(current: str, next_status_value: str) -> str:
    if current not in {"Pending", "Delivered", "Received", "Failed", "Unknown", "Cancelled"}:
        raise ModeError("通知状态未登记")
    if (current, next_status_value) not in DELIVERY_TRANSITIONS:
        raise ModeError("通知状态不允许该迁移")
    return next_status_value
