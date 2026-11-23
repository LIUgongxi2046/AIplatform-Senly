from uuid import uuid4

import pytest
from pydantic import JsonValue, ValidationError
from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import ApplicationWorkflowView, WorkflowGraph
from senly.runtime.workflow_debug import WorkflowDebugPlan


def test_workflow_declared_inputs_validate_defaults_before_start() -> None:
    graph = WorkflowGraph.model_validate({
        "nodes": [
            {"id": "start", "kind": "start", "title": "开始", "x": 0, "y": 0},
            {"id": "end", "kind": "end", "title": "交付", "x": 100, "y": 0,
             "configuration": {"输出变量": "checked={{env.threshold.maximum}}"}},
        ],
        "edges": [{"id": "a", "source_id": "start", "target_id": "end", "condition": "完成"}],
        "variables": [
            {"name": "total", "scope": "INPUT", "type": "integer", "required": True,
             "default_value": 0, "purpose": "经营数量"},
            {"name": "region", "scope": "INPUT", "type": "string", "required": True,
             "purpose": "组织地区"},
            {"name": "threshold.maximum", "scope": "ENVIRONMENT", "type": "number",
             "required": False, "default_value": 7, "purpose": "核查阈值"},
            {"name": "credential", "scope": "ENVIRONMENT", "type": "secret", "required": False,
             "credential_ref": "CREDENTIAL-REGISTERED", "purpose": "受控接口引用"},
        ],
    })
    plan = WorkflowDebugPlan.compile(ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64, workflow=graph,
    ), None)
    variables, issues = plan.prepare_input({"region": "广州"})
    assert not issues and variables == {"total": 0, "region": "广州"}
    _, issues = plan.prepare_input({"total": True})
    assert issues == [("total", "type"), ("region", "required")]
    node = plan.nodes["end"]
    scoped_values = plan.scoped_values({})
    _, evaluated, missing = node.evaluate(scoped_values)
    assert not missing and evaluated == {"checked": 7}

    with pytest.raises(ValidationError):
        WorkflowGraph.model_validate({
            "nodes": [], "edges": [], "variables": [{
                "name": "credential", "scope": "ENVIRONMENT", "type": "secret",
                "required": False, "credential_ref": "CREDENTIAL-REGISTERED",
                "default_value": "禁止写入的测试值", "purpose": "受控接口引用",
            }],
        })


def test_system_references_use_original_run_context_without_draft_declarations() -> None:
    graph = WorkflowGraph.model_validate({
        "nodes": [
            {"id": "start", "kind": "start", "title": "开始", "x": 0, "y": 0},
            {"id": "end", "kind": "end", "title": "交付", "x": 100, "y": 0,
             "configuration": {"输出变量": (
                 "employee={{sys.user_id}},run={{sys.run_id}},"
                 "organization={{sys.organization_id}},application={{sys.application_id}},"
                 "session={{sys.session_id}}"
             )}},
        ],
        "edges": [{"id": "a", "source_id": "start", "target_id": "end", "condition": "完成"}],
    })
    source = ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64, workflow=graph,
    )
    plan = WorkflowDebugPlan.compile(source, None)
    system: dict[str, JsonValue] = {
        name: str(uuid4())
        for name in ("user_id", "run_id", "organization_id", "application_id", "session_id")
    }
    _, output, missing = plan.nodes["end"].evaluate(plan.scoped_values(system))
    assert not missing and output == {
        "employee": system["user_id"], "run": system["run_id"],
        "organization": system["organization_id"], "application": system["application_id"],
        "session": system["session_id"],
    }

    graph.nodes[1].configuration["输出变量"] = "employee={{sys.unknown}}"
    with pytest.raises(AssetFailure) as failure:
        WorkflowDebugPlan.compile(source, None)
    assert failure.value.code == "DEBUG_WORKFLOW_VARIABLE_UNAVAILABLE"


def test_historical_node_named_sys_keeps_its_original_reference() -> None:
    graph = WorkflowGraph.model_validate({
        "nodes": [
            {"id": "start", "kind": "start", "title": "开始", "x": 0, "y": 0},
            {"id": "sys", "kind": "template-transform", "title": "转换", "x": 100, "y": 0,
             "configuration": {"模板": "节点结果"}},
            {"id": "end", "kind": "end", "title": "交付", "x": 200, "y": 0,
             "configuration": {"输出变量": "text={{sys.text}}"}},
        ],
        "edges": [
            {"id": "a", "source_id": "start", "target_id": "sys", "condition": "完成"},
            {"id": "b", "source_id": "sys", "target_id": "end", "condition": "完成"},
        ],
    })
    plan = WorkflowDebugPlan.compile(ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64, workflow=graph,
    ), None)
    assert "sys" not in plan.namespace_names
    _, output, missing = plan.nodes["end"].evaluate({"sys": {"text": "节点结果"}})
    assert not missing and output == {"text": "节点结果"}
