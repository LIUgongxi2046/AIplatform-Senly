from uuid import uuid4

import pytest
from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import (
    ApplicationWorkflowView,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNode,
)
from senly.model_gateway.openai_provider import _build_messages
from senly.runtime.workflow_debug import WorkflowDebugPlan


def test_compiles_llm_and_tool_node_chain() -> None:
    llm = WorkflowNode(
        id="llm_step",
        kind="llm",
        title="真实模型总结",
        x=120,
        y=0,
        configuration={
            "System": "你是简洁的助手，用一句话总结用户输入。",
            "User": "{{start.query}}",
            "输出格式": "文本",
        },
    )
    tool = WorkflowNode(
        id="tool_step",
        kind="tool",
        title="HTTP 只读工具",
        x=260,
        y=0,
        configuration={
            "工具": "TOOL-HTTP-ECHO",
            "参数": '{"query": "{{llm_step.text}}", "tag": "m2"}',
        },
    )
    end = WorkflowNode(
        id="end",
        kind="end",
        title="流程输出",
        x=400,
        y=0,
        configuration={
            "输出变量": "summary={{llm_step.text}},tool_data={{tool_step.output}}",
        },
    )
    view = ApplicationWorkflowView(
        application_id=uuid4(),
        application_revision="1",
        mode="Workflow",
        workflow_revision_ref=uuid4(),
        asset_revision="1",
        checksum="2" * 64,
        workflow=WorkflowGraph(
            nodes=[
                WorkflowNode(id="start", kind="start", title="开始", x=0, y=0),
                llm,
                tool,
                end,
            ],
            edges=[
                WorkflowEdge(id="e1", source_id="start", target_id="llm_step", condition="完成"),
                WorkflowEdge(
                    id="e2", source_id="llm_step", target_id="tool_step", condition="完成"
                ),
                WorkflowEdge(id="e3", source_id="tool_step", target_id="end", condition="完成"),
            ],
        ),
    )
    plan = WorkflowDebugPlan.compile(view, None)
    assert plan.model_node_ids == ("llm_step",)
    assert plan.tool_node_ids == ("tool_step",)
    compiled_tool = plan.nodes["tool_step"]
    assert compiled_tool.tool_node is not None
    assert compiled_tool.tool_node.tool_id == "TOOL-HTTP-ECHO"
    inputs, evaluated, missing = compiled_tool.evaluate({"llm_step": {"text": "总结内容"}})
    assert missing == []
    assert inputs == {"llm_step.text": "总结内容"}
    assert evaluated == {"query": "总结内容", "tag": "m2"}


def test_rejects_invalid_tool_node_configuration() -> None:
    bad_tool = WorkflowNode(
        id="tool_step",
        kind="tool",
        title="坏工具",
        x=120,
        y=0,
        configuration={"参数": "{}"},
    )
    view = ApplicationWorkflowView(
        application_id=uuid4(),
        application_revision="1",
        mode="Workflow",
        workflow_revision_ref=uuid4(),
        asset_revision="1",
        checksum="3" * 64,
        workflow=WorkflowGraph(
            nodes=[
                WorkflowNode(id="start", kind="start", title="开始", x=0, y=0),
                bad_tool,
                WorkflowNode(id="end", kind="end", title="输出", x=240, y=0),
            ],
            edges=[
                WorkflowEdge(id="e1", source_id="start", target_id="tool_step", condition="完成"),
                WorkflowEdge(id="e2", source_id="tool_step", target_id="end", condition="完成"),
            ],
        ),
    )
    with pytest.raises(AssetFailure, match="工具编号"):
        WorkflowDebugPlan.compile(view, None)


def test_openai_build_messages_supports_workflow_system_and_user_keys() -> None:
    messages = _build_messages(
        {"system": "你是专家", "user": "请总结以下内容", "temperature": 0.2, "format": "文本"}
    )
    assert messages == [
        {"role": "system", "content": "你是专家"},
        {"role": "user", "content": "请总结以下内容"},
    ]
