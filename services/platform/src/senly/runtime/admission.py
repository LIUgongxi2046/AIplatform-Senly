from dataclasses import dataclass
from graphlib import TopologicalSorter
from typing import Protocol
from uuid import UUID

from senly.contracts.models import BusinessState, CreateRunRequest
from senly.contracts.runtime_models import WaitResult
from senly.identity.models import TrustedExecutionContext


@dataclass(frozen=True)
class NodeDefinition:
    node_key: str
    dependencies: tuple[str, ...] = ()
    queue: str = "runtime-compute"
    complete_when_wait_resolved: bool = False


@dataclass(frozen=True)
class Admission:
    application_id: UUID
    manifest_id: UUID
    input_schema_ref: str
    completion_rule_ref: str
    nodes: tuple[NodeDefinition, ...]
    business_state: BusinessState
    project_id: UUID | None = None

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
        return {
            "input_schema_ref": self.input_schema_ref,
            "completion_rule_ref": self.completion_rule_ref,
            "project_id": str(self.project_id) if self.project_id is not None else None,
            "nodes": [
                {
                    "node_key": node.node_key,
                    "dependencies": list(node.dependencies),
                    "queue": node.queue,
                    "complete_when_wait_resolved": node.complete_when_wait_resolved,
                }
                for node in self.nodes
            ],
        }


class ManifestProvider(Protocol):
    mode: str

    def admit(self, context: TrustedExecutionContext, request: CreateRunRequest) -> Admission: ...

    def verify_completion(self, scope_run_id: UUID, completion_rule_ref: str) -> bool: ...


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
        if request.input.resource_ids or request.context_grant_id is not None:
            raise PermissionError("当前模拟发布未配置内容资源授权入口")
        if request.input.source_event_id is not None:
            raise PermissionError("当前员工入口不能声明触发器事件")
        admission.document()
        return admission

    def verify_completion(self, scope_run_id: UUID, completion_rule_ref: str) -> bool:
        return (scope_run_id, completion_rule_ref) in self.completion_receipts
