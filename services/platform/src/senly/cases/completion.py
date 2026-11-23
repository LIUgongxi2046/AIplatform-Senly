from dataclasses import dataclass
from uuid import UUID

from senly.contracts.case_models import Authority, BusinessState
from senly.identity.models import TrustedExecutionContext


class CaseIncomplete(ValueError):
    status_code = 409
    code = "CASE_COMPLETION_INCOMPLETE"


@dataclass(frozen=True)
class CompletionFacts:
    environment_id: UUID
    organization_id: UUID
    case_id: UUID
    status: str
    authority: Authority
    required_work_items: frozenset[UUID]
    completed_work_items: frozenset[UUID]
    pending_handoffs: frozenset[UUID]
    source_business_state: BusinessState
    source_terminal: bool | None
    acceptance_ref: UUID | None
    requires_constraints: bool
    constraint_version: UUID | None
    constraints_satisfied: bool | None
    unresolved_result_refs: frozenset[str]


def assert_can_complete(context: TrustedExecutionContext, facts: CompletionFacts) -> None:
    if context.action != "case.complete" or (
        context.environment_id,
        context.organization_id,
        context.resource_id,
    ) != (facts.environment_id, facts.organization_id, facts.case_id):
        raise PermissionError("当前授权不能完成此事项")
    if facts.status != "AwaitingAcceptance" or facts.acceptance_ref is None:
        raise CaseIncomplete("事项需要进入验收并取得最终接收依据")
    if not facts.required_work_items.issubset(facts.completed_work_items):
        raise CaseIncomplete("必需岗位任务尚未全部完成")
    if facts.pending_handoffs or facts.unresolved_result_refs:
        raise CaseIncomplete("事项仍有未确认交接或结果未知的原请求")
    source = facts.source_business_state
    if source.authority.value != facts.authority.value:
        raise CaseIncomplete("事项权威与当前业务状态不一致")
    if facts.authority == Authority.SOURCE_SYSTEM and (
        facts.source_terminal is not True
        or not all((source.object_id, source.state, source.version, source.evidence_refs))
    ):
        raise CaseIncomplete("源业务终态、原对象版本及依据尚未全部取得")
    if facts.requires_constraints and (
        facts.constraint_version is None or facts.constraints_satisfied is not True
    ):
        raise CaseIncomplete("资源方案缺少当前有效约束核查")
