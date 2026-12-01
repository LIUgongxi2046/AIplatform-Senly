from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.engine import RowMapping

from senly.cases.modes import (
    MODE_BY_CASE_TYPE,
    CaseProfile,
    DecisionRecord,
    FinanceDisposalItem,
    ModeError,
    ProfileModel,
    parse_profile,
)
from senly.contracts.case_models import BusinessState, CaseView, HandoffView, WorkItemView
from senly.identity.errors import IdentityFailure

EVENT_TITLES = {
    "createCase": "新建事项",
    "assignCase": "事项已分配",
    "acceptCase": "事项已接收",
    "returnCase": "事项已退回",
    "decideCase": "事项处理决定已记录",
    "disposeFinanceDifference": "财务差异处置已确认",
    "recordHrStage": "人事服务进度已更新",
    "recordCaseReceipt": "事项结果已接收",
    "recordCountersign": "会签记录已保存",
    "saveCaseBody": "事项正文已保存",
    "completeCase": "事项已完成",
    "reopenCase": "事项已重新开启",
    "createWorkItem": "岗位任务已创建",
    "completeWorkItem": "岗位任务已完成",
}
EVENT_BY_OPERATION = {
    "createCase": "createCase",
    "assignCase": "assignCase",
    "acceptCase": "acceptCase",
    "returnCase": "returnCase",
    "decideCase": "decideCase",
    "disposeFinanceDifference": "disposeFinanceDifference",
    "recordHrStage": "recordHrStage",
    "recordCaseReceipt": "recordCaseReceipt",
    "recordCountersign": "recordCountersign",
    "saveCaseBody": "saveCaseBody",
    "completeCase": "completeCase",
    "reopenCase": "reopenCase",
}
DELIVERY_TITLES = {
    "Pending": "待送达",
    "Delivered": "已送达",
    "Received": "已阅读",
    "Failed": "送达失败",
    "Unknown": "送达结果未知",
    "Cancelled": "已取消",
}


class CaseWorkItemSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: UUID
    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    required: bool = True
    deadline_at: AwareDatetime
    predecessor_indexes: list[int] = []


class CaseOpenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal[
        "reminder",
        "investigation",
        "resource_plan",
        "multi_position",
        "multi_organization",
        "finance_discrepancy",
        "hr_service",
        "legal_material",
    ]
    title: str = Field(min_length=1, max_length=200, pattern="\\S")
    business_key: str = Field(min_length=1, max_length=512, pattern="\\S")
    owner_id: UUID
    priority: str = Field(default="Medium", min_length=1, max_length=32)
    deadline_at: AwareDatetime
    receiver_role: str = Field(min_length=1, max_length=128)
    source_refs: list[str] = Field(min_length=1)
    source_case_ref: str | None = Field(default=None, max_length=256)
    completion_rule_id: UUID | None = None
    profile: CaseProfile
    work_items: list[CaseWorkItemSpec] = []


class CaseAssignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receiver_id: UUID
    receiver_role: str = Field(min_length=1, max_length=128)
    deadline_at: AwareDatetime
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirm", "return_materials", "hold"]
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")
    verified: bool
    result_refs: list[str] = []
    conclusion: str | None = Field(default=None, max_length=2000)
    selected_plan: str | None = Field(default=None, max_length=200)
    supplement_request: str | None = Field(default=None, max_length=2000)
    quality_state: Literal["Pending", "Passed", "Failed"] | None = None


class DisposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str = Field(min_length=1, max_length=2000, pattern="\\S")
    evidence_refs: list[str] = Field(min_length=1)
    approval_ref: str = Field(min_length=1, max_length=256)
    items: list[FinanceDisposalItem] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class StageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: str = Field(min_length=1, max_length=128)
    owner_id: UUID
    result: str = Field(min_length=1, max_length=500)
    deadline_at: AwareDatetime
    process_ref: str | None = Field(default=None, max_length=256)
    evidence_refs: list[str] = []


class ReceiptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_refs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class CountersignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(min_length=1, max_length=128)
    material_version: str = Field(min_length=1, max_length=64)
    decision: Literal["Approved", "Rejected", "Returned"]
    evidence_refs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class BodyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(max_length=20000)
    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class TimelineEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_id: UUID
    at: AwareDatetime
    kind: str
    actor_id: UUID
    title: str
    detail: str
    status: str


class NotificationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    notification_id: UUID
    version: str
    created_at: AwareDatetime
    updated_at: AwareDatetime
    case_id: UUID
    event_id: UUID
    event_type: str
    recipient_id: UUID
    purpose: str
    status: str
    title: str
    delivery_ref: str | None
    receipt_ref: str | None


class NotificationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[NotificationView]
    next_cursor: str | None
    as_of: AwareDatetime


class CaseWorkbenchView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case: CaseView
    mode: str | None
    profile: dict[str, Any] | None
    work_items: list[WorkItemView]
    handoffs: list[HandoffView]
    notifications: list[NotificationView]
    timeline: list[TimelineEntry]
    allowed_actions: list[str]
    can_read_work_items: bool
    can_read_handoffs: bool


@dataclass
class Mutation:
    status: str
    profile: ProfileModel | None
    title: str
    detail: str
    event_type: str
    acceptance_ref: UUID | None = None
    recipients: set[UUID] = field(default_factory=set[UUID])
    evidence_refs: list[str] = field(default_factory=list[str])
    source_ref: str | None = None
    source_event_key: str | None = None


type Mutator = Callable[[RowMapping, ProfileModel | None, datetime], Mutation]


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def project_state(state: Any) -> dict[str, Any]:
    return {name: state.get(name) for name in BusinessState.model_fields}


def case_view(row: Mapping[Any, Any], run_ids: list[UUID] | None = None) -> CaseView:
    document: dict[str, Any] = {}
    for name in CaseView.model_fields:
        if name == "run_ids":
            continue
        value = row[name]
        if isinstance(value, datetime):
            value = utc(value)
        if name == "business_state":
            value = project_state(value)
        document[name] = value
    document["version"] = str(row["version"])
    document["run_ids"] = run_ids or []
    return CaseView.model_validate(document)


def profile(value: dict[str, Any] | None, case_type: str) -> ProfileModel | None:
    if value is None:
        return None
    mode = MODE_BY_CASE_TYPE.get(case_type)
    if mode is None:
        return None
    try:
        return parse_profile(mode, value)
    except ModeError as error:
        raise IdentityFailure(409, error.code, str(error)) from error


def work_item_view(row: Mapping[Any, Any]) -> WorkItemView:
    document = {
        name: utc(row[name]) if isinstance(row[name], datetime) else row[name]
        for name in WorkItemView.model_fields
    }
    document["version"] = str(row["version"])
    return WorkItemView.model_validate(document)


def handoff_view(row: Mapping[Any, Any]) -> HandoffView:
    document = {
        name: utc(row[name]) if isinstance(row[name], datetime) else row[name]
        for name in HandoffView.model_fields
    }
    document["version"] = str(row["version"])
    return HandoffView.model_validate(document)


def assign(target: object, name: str, value: Any) -> None:
    setattr(target, name, value)


def validated[ModelT: BaseModel](model: type[ModelT], value: object) -> ModelT:
    try:
        return model.model_validate(value)
    except ValidationError as error:
        raise IdentityFailure(422, "CASE_INPUT_INVALID", "请求不符合当前事项输入要求") from error


def decision_record(request: DecisionInput, decision_ref: UUID, now: datetime) -> DecisionRecord:
    return DecisionRecord(
        decision=request.decision,
        reason=request.reason,
        verified=request.verified,
        result_refs=request.result_refs,
        decided_at=now,
        decision_ref=decision_ref,
    )
