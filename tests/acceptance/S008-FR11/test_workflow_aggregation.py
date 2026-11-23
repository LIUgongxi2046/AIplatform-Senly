from uuid import uuid4

import pytest
from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import (
    ApplicationWorkflowView,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNode,
)
from senly.runtime.workflow_debug import VariableRef, WorkflowAggregation, WorkflowDebugPlan


def test_workflow_compiles_aggregation_sources_in_configured_order() -> None:
    aggregation = WorkflowNode(
        id="aggregate", kind="variable-aggregator", title="合并经营结果", x=200, y=0,
        configuration={"变量分组": "经营结果", "输入": "{{stock.text}}，{{sales.text}}",
                       "输出类型": "array"},
    )
    view = ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64,
        workflow=WorkflowGraph(nodes=[
            WorkflowNode(id="start", kind="start", title="开始", x=0, y=0),
            WorkflowNode(id="sales", kind="template-transform", title="销售", x=100, y=0),
            WorkflowNode(id="stock", kind="template-transform", title="库存", x=100, y=100),
            aggregation,
            WorkflowNode(id="end", kind="end", title="结束", x=300, y=0,
                         configuration={"输出变量": "summary={{aggregate.output}}"}),
        ], edges=[
            WorkflowEdge(id="a", source_id="start", target_id="sales", condition="完成"),
            WorkflowEdge(id="b", source_id="start", target_id="stock", condition="完成"),
            WorkflowEdge(id="c", source_id="sales", target_id="aggregate", condition="完成"),
            WorkflowEdge(id="d", source_id="stock", target_id="aggregate", condition="完成"),
            WorkflowEdge(id="e", source_id="aggregate", target_id="end", condition="完成"),
        ]),
    )
    plan = WorkflowDebugPlan.compile(view, None)
    node = plan.nodes["aggregate"]
    assert node.aggregation is not None and node.aggregation.group == "经营结果"
    assert tuple(node.references) == ("stock.text", "sales.text")

    aggregation.configuration["输入"] = "{{sales.text}},{{sales.text}}"
    with pytest.raises(AssetFailure, match="聚合"):
        WorkflowDebugPlan.compile(view, None)
    aggregation.configuration["输入"] = "{{end.output}}"
    with pytest.raises(AssetFailure, match="上游"):
        WorkflowDebugPlan.compile(view, None)


def test_aggregation_preserves_branch_status_and_never_merges_ambiguous_values() -> None:
    references = {
        "first.output": VariableRef("first.output", "first", ("output",)),
        "second.output": VariableRef("second.output", "second", ("output",)),
    }
    states = {"first": "Succeeded", "second": "Succeeded"}
    aggregation = WorkflowAggregation("业务合计", "object")
    inputs, result, issues = aggregation.evaluate(references, {
        "first": {"output": {"sales": 23}}, "second": {"output": {"stock": 6}},
    }, states)
    assert tuple(inputs) == ("first.output", "second.output")
    assert result["output"] == {"sales": 23, "stock": 6}
    assert not issues

    _, conflicting, conflict = aggregation.evaluate(references, {
        "first": {"output": {"sales": 23}}, "second": {"output": {"sales": 6}},
    }, states)
    assert conflict == [("second.output", "aggregation_conflict")]
    assert "output" not in conflicting

    _, incomplete, missing = aggregation.evaluate(
        references, {"first": {}}, {"first": "Succeeded", "second": "Failed"},
    )
    assert incomplete["sources"] == [
        {"reference": "first.output", "state": "Missing"},
        {"reference": "second.output", "state": "Failed"},
    ]
    assert missing == [
        ("first.output", "aggregation_source_missing"),
        ("second.output", "aggregation_source_failed"),
    ]
    assert "output" not in incomplete

    single = WorkflowAggregation("业务合计", "number")
    _, selected, errors = single.evaluate(references, {"second": {"output": 0}}, {
        "first": "Skipped", "second": "Succeeded",
    })
    assert selected["output"] == 0 and not errors
