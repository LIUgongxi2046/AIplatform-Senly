import hashlib
from graphlib import TopologicalSorter
from typing import Any, Literal, cast
from uuid import UUID, uuid4

import rfc8785
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.registry import SchemaRegistry
from senly.contracts.workflow_models import WorkflowGraph, WorkflowNode
from senly.identity.models import TrustedExecutionContext

from .errors import AssetFailure

WORKFLOW_KIND = "WORKFLOW"
WORKFLOW_SCHEMA = "urn:senly:lld:catalog:1.0.0#/$defs/WorkflowGraph"
ENTRY_KINDS = {"start", "datasource", "trigger-schedule", "trigger-webhook", "trigger-plugin"}
OUTPUT_KINDS = {"end", "answer", "knowledge-index"}
CONTAINER_KINDS = {"loop", "iteration"}
ERROR_LABELS = {"error", "异常"}


def append_application_workflow(
    connection: Connection, context: TrustedExecutionContext, schemas: SchemaRegistry,
    graph: WorkflowGraph,
) -> UUID:
    if not connection.in_transaction() or context.action != "application.update_draft":
        raise PermissionError("工作流写入需要当前应用草稿编辑授权和事务")
    return _write_application_workflow(
        connection, context, schemas, graph, context.resource_id, "append_application_workflow",
    )


def create_initial_application_workflow(
    connection: Connection, context: TrustedExecutionContext, schemas: SchemaRegistry,
    graph: WorkflowGraph, application_id: UUID,
) -> UUID:
    if not connection.in_transaction() or (context.action, context.resource_id) != (
        "application.create", context.organization_id,
    ):
        raise PermissionError("首份工作流写入需要当前组织的应用创建授权和事务")
    return _write_application_workflow(
        connection, context, schemas, graph, application_id, "create_initial_application_workflow",
    )


def _write_application_workflow(
    connection: Connection, context: TrustedExecutionContext, schemas: SchemaRegistry,
    graph: WorkflowGraph, application_id: UUID,
    operation: Literal["append_application_workflow", "create_initial_application_workflow"],
) -> UUID:
    source = graph.model_dump(mode="json", exclude_unset=True)
    if not schemas.is_valid_reference(WORKFLOW_SCHEMA, source):
        raise AssetFailure(422, "INVALID_ASSET_INPUT", "工作流图不满足当前Schema")
    validate_workflow(source, complete=False)
    encoded = rfc8785.dumps(source)
    if len(encoded) > 2 * 1024 * 1024:
        raise AssetFailure(413, "ASSET_CONTENT_TOO_LARGE", "资产正文超过当前接口容量")
    result = connection.execute(text(f"""
        SELECT assets.{operation}(
            :application, :actor, :graph, :digest, :content_id, :revision_id
        )
    """).bindparams(bindparam("graph", type_=JSONB)), {
        "application": application_id, "actor": context.executor_id,
        "graph": source, "digest": hashlib.sha256(encoded).hexdigest(),
        "content_id": uuid4(), "revision_id": uuid4(),
    }).scalar_one()
    if not isinstance(result, UUID):
        raise AssetFailure(409, "WORKFLOW_ASSET_IDENTIFIER_TAKEN", "应用编号已由其他资产使用")
    return result


def read_application_workflow(
    connection: Connection, application_id: UUID, revision: int, checksum: str,
) -> WorkflowGraph:
    source = connection.scalar(
        text("SELECT assets.read_application_workflow(:application,:revision)"),
        {"application": application_id, "revision": revision},
    )
    if source is None or hashlib.sha256(rfc8785.dumps(source)).hexdigest() != checksum:
        raise AssetFailure(409, "ASSET_CONTENT_CHANGED", "工作流图与固定资产摘要不一致")
    return WorkflowGraph.model_validate(source)


def validate_workflow(source: dict[str, Any], *, complete: bool) -> None:
    graph = WorkflowGraph.model_validate(source)
    nodes = {node.id: node for node in graph.nodes}
    if len(nodes) != len(graph.nodes) or len({edge.id for edge in graph.edges}) != len(graph.edges):
        raise AssetFailure(422, "WORKFLOW_ID_DUPLICATE", "节点或连接标识重复")
    dependencies: dict[str, set[str]] = {node_id: set() for node_id in nodes}
    successors: dict[str, set[str]] = {node_id: set() for node_id in nodes}
    routes: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    for node in graph.nodes:
        if node.parent_id is None:
            continue
        parent = nodes.get(node.parent_id)
        if parent is None or parent.kind not in CONTAINER_KINDS:
            raise AssetFailure(422, "WORKFLOW_CONTAINER_INVALID", f"节点 {node.id} 的循环容器无效")
        dependencies[node.id].add(parent.id)
        successors[parent.id].add(node.id)
    for edge in graph.edges:
        if edge.source_id not in nodes or edge.target_id not in nodes:
            raise AssetFailure(422, "WORKFLOW_EDGE_INVALID", f"连接 {edge.id} 指向不存在的节点")
        dependencies[edge.target_id].add(edge.source_id)
        successors[edge.source_id].add(edge.target_id)
        routes[edge.source_id].append(edge.condition.strip())
    order = tuple(TopologicalSorter(dependencies).static_order())
    if not complete:
        return
    entries = [
        node.id for node in graph.nodes if node.parent_id is None and node.kind in ENTRY_KINDS
    ]
    if len(entries) != 1 or dependencies[entries[0]]:
        raise AssetFailure(
            422, "WORKFLOW_ENTRY_INVALID", "主流程需要唯一入口，且入口不能有上游连接",
        )
    reachable = set(entries)
    for node_id in order:
        if node_id in reachable:
            reachable.update(successors[node_id])
    if len(reachable) != len(nodes):
        raise AssetFailure(422, "WORKFLOW_NODE_UNREACHABLE", "流程存在入口无法到达的节点")
    for node in graph.nodes:
        _validate_node_routes(node, routes[node.id])
    if not any(
        node.parent_id is None and node.kind in OUTPUT_KINDS and not routes[node.id]
        for node in graph.nodes
    ):
        raise AssetFailure(422, "WORKFLOW_OUTPUT_REQUIRED", "主流程需要可达的输出节点")


def _validate_node_routes(node: WorkflowNode, routes: list[str]) -> None:
    normal = [label for label in routes if label.casefold() not in ERROR_LABELS]
    if node.failure_route == "ERROR_EDGE" and len(routes) - len(normal) != 1:
        raise AssetFailure(422, "WORKFLOW_ERROR_PATH_INVALID", f"节点 {node.id} 需要一条异常分支")
    if node.kind == "if-else" and sorted(label.casefold() for label in normal) != ["else", "if"]:
        raise AssetFailure(422, "WORKFLOW_BRANCH_INVALID", f"节点 {node.id} 需要 IF 和 ELSE 连接")
    if node.kind == "question-classifier":
        raw_categories: object = node.configuration.get("categories")
        if not isinstance(raw_categories, list):
            raise AssetFailure(422, "WORKFLOW_BRANCH_INVALID", f"节点 {node.id} 需要分类列表")
        declared = cast(list[object], raw_categories)
        categories = [value for value in declared if isinstance(value, str) and value.strip()]
        if (
            not categories
            or len(categories) != len(declared)
            or len(categories) != len(set(categories))
            or sorted(categories) != sorted(normal)
        ):
            raise AssetFailure(422, "WORKFLOW_BRANCH_INVALID", f"节点 {node.id} 的分类和分支不一致")
    if (node.kind == "loop" and node.max_iterations is None) or (
        node.kind == "iteration" and node.concurrency is None
    ):
        raise AssetFailure(422, "WORKFLOW_CONTAINER_LIMIT_REQUIRED", f"节点 {node.id} 缺少执行限制")
    if node.parent_id is None and node.kind not in OUTPUT_KINDS and not normal:
        raise AssetFailure(422, "WORKFLOW_OUTPUT_REQUIRED", f"节点 {node.id} 缺少后续连接")
