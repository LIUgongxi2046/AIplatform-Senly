from dataclasses import dataclass
from graphlib import TopologicalSorter
from typing import Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy.engine import Connection

from senly.agent.skill_bindings import SkillBinding
from senly.agent.tool_registry import AgentRole, AgentToolPublication
from senly.content.run_originals import RunOriginalPolicy
from senly.contracts.models import BusinessState, CreateRunRequest
from senly.contracts.runtime_models import WaitResult
from senly.identity.models import TrustedExecutionContext
from senly.runtime.human_approval import (
    APPROVAL_COMPLETION,
    APPROVAL_QUEUE,
    HumanApprovalPublication,
)
from senly.runtime.results import RunScope
from senly.runtime.trigger_events import TriggerPublication

SCHEMA_DEBUG_RULE = "urn:senly:runtime:schema-debug-valid:1.0.0"
SCHEMA_DEBUG_QUEUE = "application-schema-debug"
SCHEMA_DEBUG_REVIEW_QUEUE = "application-debug-review"
SCHEMA_DEBUG_NODE = "validate-input-schema"
SCHEMA_DEBUG_VARIABLES = "urn:senly:lld:runtime:1.0.0#/$defs/SchemaDebugVariables"
SCHEMA_DEBUG_REPORT = "urn:senly:lld:runtime:1.0.0#/$defs/SchemaDebugReport"
PUBLISHED_WORKFLOW_QUEUE = "application-workflow"


@dataclass(frozen=True)
class ActionPublication:
    definition_version: UUID
    source_system_id: UUID

    def document(self) -> dict[str, str]:
        return {
            "definition_version": str(self.definition_version),
            "source_system_id": str(self.source_system_id),
        }


@dataclass(frozen=True)
class NodeDefinition:
    node_key: str
    dependencies: tuple[str, ...] = ()
    queue: str = "runtime-compute"
    complete_when_wait_resolved: bool = False
    action: ActionPublication | None = None
    agent_tools: AgentToolPublication | None = None
    agent_skills: tuple[SkillBinding, ...] = ()
    human_approval: HumanApprovalPublication | None = None
    ontology_planning: bool = False


@dataclass(frozen=True)
class Admission:
    application_id: UUID
    manifest_id: UUID
    input_schema_ref: str
    completion_rule_ref: str
    nodes: tuple[NodeDefinition, ...]
    business_state: BusinessState
    project_id: UUID | None = None
    original_policy: RunOriginalPolicy | None = None
    trigger: TriggerPublication | None = None

    def document(self) -> dict[str, object]:
        graph = {node.node_key: node.dependencies for node in self.nodes}
        if not graph or len(graph) != len(self.nodes):
            raise ValueError("发布节点必须具有唯一名称")
        if any(
            dependency not in graph
            for dependencies in graph.values()
            for dependency in dependencies
        ):
            raise ValueError("发布节点引用未知前置节点")
        tuple(TopologicalSorter(graph).static_order())
        if any(
            len({binding.skill.asset_id for binding in node.agent_skills}) != len(node.agent_skills)
            for node in self.nodes
        ):
            raise ValueError("同一发布步骤只能固定同一 Skill 的一个版本")
        if self.original_policy is not None and not any(node.agent_tools for node in self.nodes):
            raise ValueError("原件准入政策需要已发布的 Agent 步骤")
        if self.trigger is not None and (
            self.trigger.node_key not in graph or graph[self.trigger.node_key]
        ):
            raise ValueError("已发布触发器必须绑定无前置依赖的节点")
        for node in self.nodes:
            if node.ontology_planning and (
                node.agent_tools is None or node.agent_tools.role is not AgentRole.PLAN
                or node.agent_tools.tool_ids
            ):
                raise ValueError("本体规划步骤需要零工具的 Plan 发布角色")
            if (node.queue == APPROVAL_QUEUE) != (node.human_approval is not None):
                raise ValueError("人工确认队列只接收已发布的人工确认步骤")
            if node.human_approval is not None and (
                node.complete_when_wait_resolved or node.action is not None
                or node.agent_tools is None or node.agent_tools.role is not AgentRole.EXECUTE
                or "ask_user_question" not in node.agent_tools.tool_ids
            ):
                raise ValueError("人工确认步骤需要发布提问工具并由执行者提交原决定回执")
        if self.completion_rule_ref == APPROVAL_COMPLETION and (
            len(self.nodes) != 1 or self.nodes[0].human_approval is None
        ):
            raise ValueError("人工确认完成规则只适用于单独的人工确认任务")
        return {
            "input_schema_ref": self.input_schema_ref,
            "completion_rule_ref": self.completion_rule_ref,
            "project_id": str(self.project_id) if self.project_id is not None else None,
            **(
                {"original_policy": self.original_policy.model_dump(mode="json")}
                if self.original_policy is not None else {}
            ),
            **({"trigger": self.trigger.model_dump(mode="json")} if self.trigger else {}),
            "nodes": [
                {
                    "node_key": node.node_key,
                    "dependencies": list(node.dependencies),
                    "queue": node.queue,
                    "complete_when_wait_resolved": node.complete_when_wait_resolved,
                    **({"action": node.action.document()} if node.action is not None else {}),
                    **({"ontology_planning": True} if node.ontology_planning else {}),
                    **(
                        {"human_approval": node.human_approval.model_dump(mode="json")}
                        if node.human_approval is not None else {}
                    ),
                    **(
                        {"agent_tools": node.agent_tools.model_dump(mode="json")}
                        if node.agent_tools is not None else {}
                    ),
                    **(
                        {
                            "agent_skills": [
                                item.model_dump(mode="json") for item in node.agent_skills
                            ],
                        }
                        if node.agent_skills else {}
                    ),
                }
                for node in self.nodes
            ],
        }


class ManifestProvider(Protocol):
    mode: str

    def admit(self, context: TrustedExecutionContext, request: CreateRunRequest) -> Admission: ...

    def verify_completion(self, scope_run_id: UUID, completion_rule_ref: str) -> bool: ...


@runtime_checkable
class TransactionalManifestProvider(Protocol):
    def admit_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, request: CreateRunRequest
    ) -> Admission: ...


@runtime_checkable
class TransactionalCompletionProvider(Protocol):
    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool: ...


class EffectAuthority(Protocol):
    mode: str

    def verify_unknown(self, wait: WaitResult) -> bool: ...


class SimulatedManifestProvider:
    mode = "SIMULATED"

    def __init__(self, admissions: dict[UUID, Admission]) -> None:
        self.admissions = dict(admissions)
        self.completion_receipts: set[tuple[UUID, str]] = set()

    def admit(self, context: TrustedExecutionContext, request: CreateRunRequest) -> Admission:
        admission = self.admissions.get(request.manifest_id)
        if admission is None or admission.application_id != request.application_id:
            raise PermissionError("当前发布版本不可用")
        if context.resource_id != admission.application_id or context.action != "application.run":
            raise PermissionError("当前主体没有应用执行授权")
        if request.context_grant_id is not None or (
            request.input.resource_ids and admission.original_policy is None
        ):
            raise PermissionError("当前模拟发布未配置内容资源授权入口")
        if request.input.source_event_id is not None:
            raise PermissionError("当前员工入口不能声明触发器事件")
        admission.document()
        return admission

    def verify_completion(self, scope_run_id: UUID, completion_rule_ref: str) -> bool:
        return (scope_run_id, completion_rule_ref) in self.completion_receipts
