from typing import Literal, TypedDict

from senly.assets.workflow import validate_workflow
from senly.contracts.catalog_models import ApplicationDefinition, CatalogDependency
from senly.contracts.workflow_feature_models import ChatflowFeatures, EmptyPackageFeatures
from senly.contracts.workflow_legacy_models import (
    LegacyDependencyKind,
    LegacyWorkflowDependency,
    LegacyWorkflowPackage,
)
from senly.contracts.workflow_models import WorkflowGraph, WorkflowNode, workflow_system_variables
from senly.contracts.workflow_package_models import (
    LegacyDependencyReview,
    LegacyWorkflowPreview,
    WorkflowPackage,
    WorkflowPackageApplication,
    WorkflowPackageContent,
)
from senly.contracts.workflow_trigger_models import WorkflowTriggerDrafts

type ResourceKind = Literal["tool", "model", "knowledge", "skill"]


class PackageDraftFields(TypedDict, total=False):
    features: ChatflowFeatures | EmptyPackageFeatures
    triggers: WorkflowTriggerDrafts


DEPENDENCY_FIELDS: dict[str, tuple[ResourceKind, str]] = {
    "工具": ("tool", "工具版本"), "模型": ("model", "模型版本"),
    "知识集合": ("knowledge", "知识版本"), "知识空间": ("knowledge", "知识版本"),
    "Skills": ("skill", "Skill版本"),
}


def preview_legacy_package(
    source: LegacyWorkflowPackage, target: ApplicationDefinition,
) -> LegacyWorkflowPreview:
    content = source.workflow
    dependencies: dict[tuple[LegacyDependencyKind, str], LegacyWorkflowDependency] = {
        (item.type, item.id): item for item in content.dependencies
    }
    issues: list[str] = []
    if len(dependencies) != len(content.dependencies):
        issues.append("旧版应用包包含重复依赖，请核对来源记录")
    agent_tool_names: set[str] = set()
    for node in content.graph.nodes:
        for field, (kind, version_field) in DEPENDENCY_FIELDS.items():
            value = node.properties.config.get(field)
            if not isinstance(value, str) or not value.strip() or value.startswith("{{"):
                continue
            if kind == "tool" and node.properties.kind == "agent":
                agent_tool_names.add(value)
            version = node.properties.config.get(version_field)
            dependencies.setdefault((kind, value), LegacyWorkflowDependency(
                type=kind, id=value, version=version if isinstance(version, str) and version.strip()
                else "待绑定",
            ))

    bindings = target.dependency_bindings
    policy = target.inference_policy
    candidates: dict[ResourceKind, CatalogDependency | None] = {
        "model": policy.primary_model if policy else None,
        "tool": bindings.read_tool if bindings else None,
        "knowledge": bindings.knowledge if bindings else None,
        "skill": bindings.skill if bindings else None,
    }
    review: dict[tuple[LegacyDependencyKind, str], LegacyDependencyReview] = {}
    independent_bindings = False
    for (kind, alias), dependency in dependencies.items():
        if kind == "credential":
            continue
        matching = [item for item in dependencies.values() if item.type == kind]
        selected = candidates[kind]
        if selected not in target.dependency_versions:
            selected = None
        if (kind == "tool" and alias in agent_tool_names) or (
            kind == "skill" and any(mark in alias for mark in (",", "，"))
        ):
            selected = None
            independent_bindings = True
        if selected is not None and len(matching) > 1 and (
            str(selected.resource_id), selected.version,
        ) != (alias, dependency.version):
            selected = None
        review[(kind, alias)] = LegacyDependencyReview(
            kind=kind, name=alias, source_version=dependency.version, binding=selected,
        )

    if independent_bindings:
        issues.append("旧版 Agent 工具名称或多个 Skill 需要分别绑定")
    if any(item.binding is None for item in review.values()):
        issues.append("请在项目配置中登记待匹配的依赖版本，然后重新预览")
    chatflow = content.chatflow_data
    if chatflow is None and (content.features or "F12" in content.settings):
        issues.append("旧版 Chatflow 功能字段不齐全，或两处设置不一致")
    if chatflow is not None and chatflow[0] != source.app.mode:
        issues.append("旧版 Chatflow 功能中的应用类型与应用包不一致")
    if content.trigger_data is None and (content.triggers or "F08" in content.settings):
        issues.append("旧版触发器字段不一致，或认证缺少对应的环境凭证变量")
    if content.observability or (content.settings.keys() - {"F08", "F12"}):
        issues.append("应用包包含尚未接通导入的观测或应用设置")
    secrets = {
        item.credential_ref: item.name for item in content.environment_variables
        if item.type == "secret"
    }
    if len(secrets) != sum(item.type == "secret" for item in content.environment_variables):
        issues.append("旧版凭证变量需要各自明确的引用")
    if any(kind == "credential" and alias not in secrets for kind, alias in dependencies):
        issues.append("声明的凭证依赖需要对应受控环境变量")
    nodes: list[WorkflowNode] = []
    for source_node in content.graph.nodes:
        node = source_node.normalized()
        props = source_node.properties
        if props.retry or props.errorStrategy == "返回默认值" or props.defaultValue not in (
            None, "", "{}",
        ):
            issues.append(f"节点 {node.id} 的重试或默认输出策略需要先在原应用中调整")
        config = node.configuration.copy()
        for field, (kind, version_field) in DEPENDENCY_FIELDS.items():
            value = config.get(field)
            if isinstance(value, str) and (matched := review.get((kind, value))):
                if matched.binding is not None:
                    binding = matched.binding
                    config[field] = (
                        f"{binding.resource_id}@{binding.version}"
                        if kind in {"model", "skill"} else str(binding.resource_id)
                    )
                    config[version_field] = binding.version
        if node.kind == "tool" and config.get("凭证"):
            raw = config.pop("凭证")
            alias = raw.removeprefix("凭证引用").strip() if isinstance(raw, str) else None
            name = secrets.get(alias)
            if name is None:
                issues.append(f"节点 {node.id} 的凭证需要在旧版包中登记为环境变量")
            else:
                config["凭证"] = f"{{{{env.{name}}}}}"
        nodes.append(node.model_copy(update={"configuration": config}))

    graph = WorkflowGraph(
        nodes=nodes, edges=[item.normalized() for item in content.graph.edges],
        notes=content.graph.notes,
    )
    if issues:
        validate_workflow(graph.model_dump(exclude_unset=True), complete=True)
    draft_fields: PackageDraftFields = {}
    if chatflow is not None:
        draft_fields["features"] = chatflow[1]
    elif "features" in content.model_fields_set:
        draft_fields["features"] = EmptyPackageFeatures()
    if content.trigger_data is not None:
        draft_fields["triggers"] = content.trigger_data
    return LegacyWorkflowPreview(
        format="logicflow",
        package=None if issues else WorkflowPackage(
            kind=source.kind, version="1.0" if source.version in (1, "1.0") else "2.0",
            app=WorkflowPackageApplication(name=source.app.name, mode=source.app.mode),
            workflow=WorkflowPackageContent(
                graph=graph,
                input_variables=[item.normalized("INPUT") for item in content.input_variables],
                environment_variables=[
                    item.normalized("ENVIRONMENT") for item in content.environment_variables
                ],
                conversation_variables=[
                    item.normalized("SESSION") for item in content.conversation_variables
                ],
                system_variables=workflow_system_variables(graph),
                dependencies=target.dependency_versions,
                **draft_fields,
            ),
        ),
        dependency_review=list(review.values()), issues=issues,
    )
