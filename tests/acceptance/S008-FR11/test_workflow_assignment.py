from uuid import uuid4

import pytest
from pydantic import JsonValue
from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import ApplicationWorkflowView, WorkflowGraph
from senly.runtime.workflow_debug import WorkflowDebugPlan


def assignment_plan(kind: str, target: str, operation: str) -> WorkflowDebugPlan:
    graph = WorkflowGraph.model_validate({
        "nodes": [
            {"id": "start", "kind": "start", "title": "输入", "x": 0, "y": 0},
            {"id": "update", "kind": kind, "title": "更新会话", "x": 100, "y": 0,
             "configuration": {"目标变量": target, "赋值方式": operation, "值": "{{start.text}}"}},
            {"id": "end", "kind": "end", "title": "输出", "x": 200, "y": 0,
             "configuration": {"输出变量": "value={{update.value}}"}},
        ],
        "edges": [
            {"id": "a", "source_id": "start", "target_id": "update", "condition": "完成"},
            {"id": "b", "source_id": "update", "target_id": "end", "condition": "完成"},
        ],
        "variables": [
            {"name": "report", "scope": "SESSION", "type": "string",
             "required": False, "purpose": "当前报告"},
            {"name": "report.history", "scope": "SESSION", "type": "array[string]",
             "required": False, "purpose": "历次报告"},
            {"name": "region", "scope": "ENVIRONMENT", "type": "string",
             "required": False, "purpose": "服务地区"},
        ],
    })
    return WorkflowDebugPlan.compile(ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64, workflow=graph,
    ), None)


@pytest.mark.parametrize(("kind", "target", "operation", "previous", "expected"), [
    ("variable-assigner", "conversation.report", "覆盖", "旧报告", "当前报告"),
    ("assigner", "conversation.report.history", "追加", ["旧报告"], ["旧报告", "当前报告"]),
    ("assigner", "conversation.report.history", "追加", None, ["当前报告"]),
])
def test_assignment_reads_upstream_and_validates_session_value(
    kind: str, target: str, operation: str, previous: JsonValue, expected: JsonValue,
) -> None:
    plan = assignment_plan(kind, target, operation)
    node = plan.nodes["update"]
    assignment = node.assignment
    assert assignment is not None
    _, binding, issues = node.evaluate({"start": {"text": "当前报告"}})
    assert binding is not None and not issues
    assert assignment.apply(previous, binding["value"]) == (True, expected)
    assert assignment.apply(previous, True) == (False, None)


@pytest.mark.parametrize(("target", "operation"), [
    ("env.region", "覆盖"),
    ("sys.user_id", "覆盖"),
    ("conversation.missing", "覆盖"),
    ("conversation.report", "追加"),
    ("conversation.report", "未知操作"),
])
def test_assignment_rejects_unwritable_target_and_invalid_operation(
    target: str, operation: str,
) -> None:
    with pytest.raises(AssetFailure) as failure:
        assignment_plan("assigner", target, operation)
    assert failure.value.code == "DEBUG_WORKFLOW_ASSIGNMENT_INVALID"
