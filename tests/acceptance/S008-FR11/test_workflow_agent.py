from uuid import uuid4

import pytest
from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import (
    ApplicationWorkflowView,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNode,
)
from senly.runtime.workflow_debug import WorkflowDebugPlan


def test_workflow_agent_v2_compiles_fixed_skills_and_explicit_iteration_budget() -> None:
    skill_id = uuid4()
    graph = ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64,
        workflow=WorkflowGraph(nodes=[
            WorkflowNode(id="start", kind="start", title="开始", x=0, y=0),
            WorkflowNode(id="plan", kind="agent-v2", title="编制日报", x=100, y=0,
                         configuration={"策略": "规划与执行", "Skills": f"{skill_id}@1",
                                        "最大迭代": "2", "记忆": "关闭"}),
            WorkflowNode(id="end", kind="end", title="结束", x=200, y=0,
                         configuration={"输出变量": "result={{plan.output}}"}),
        ], edges=[
            WorkflowEdge(id="e1", source_id="start", target_id="plan", condition="默认"),
            WorkflowEdge(id="e2", source_id="plan", target_id="end", condition="默认"),
        ]),
    )
    plan = WorkflowDebugPlan.compile(graph, None)
    assert plan.model_node_ids == ("plan",)
    agent = plan.nodes["plan"].planner
    assert agent is not None
    assert agent.skills == ((skill_id, "1"),)
    assert agent.maximum_iterations == 2

    assert graph.workflow is not None
    configuration = graph.workflow.nodes[1].configuration
    configuration["最大迭代"] = "1"
    with pytest.raises(AssetFailure, match="迭代次数"):
        WorkflowDebugPlan.compile(graph, None)
    configuration["最大迭代"] = "2"
    configuration["Skills"] = f"{skill_id}@1,{skill_id}@2"
    with pytest.raises(AssetFailure, match="Skill"):
        WorkflowDebugPlan.compile(graph, None)
