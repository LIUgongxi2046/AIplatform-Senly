from typing import cast
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from senly.assets.errors import AssetFailure
from senly.contracts.workflow_models import (
    ApplicationWorkflowView,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNode,
)
from senly.runtime.workflow_debug import WorkflowDebugPlan


def test_compiles_classifier_routes_and_extracts_only_declared_fields() -> None:
    classify = WorkflowNode(
        id="classify", kind="question-classifier", title="问题分类", x=100, y=0,
        configuration={"输入": "{{start.query}}", "指令": "按业务范围选择",
                       "categories": ["库存查询", "知识查询"]},
    )
    extract = WorkflowNode(
        id="extract", kind="parameter-extractor", title="参数提取", x=200, y=0,
        configuration={"输入": "{{start.query}}", "提取模式": "Function Calling",
                       "参数": "store_id:string, quantity:number"},
    )
    view = ApplicationWorkflowView(
        application_id=uuid4(), application_revision="1", mode="Workflow",
        workflow_revision_ref=uuid4(), asset_revision="1", checksum="1" * 64,
        workflow=WorkflowGraph(nodes=[
            WorkflowNode(id="start", kind="start", title="开始", x=0, y=0), classify, extract,
            WorkflowNode(id="end", kind="end", title="交付", x=300, y=0),
        ], edges=[
            WorkflowEdge(id="a", source_id="start", target_id="classify", condition="完成"),
            WorkflowEdge(id="b", source_id="classify", target_id="extract", condition=" 库存查询 "),
            WorkflowEdge(id="c", source_id="classify", target_id="end", condition="知识查询"),
            WorkflowEdge(id="d", source_id="extract", target_id="end", condition="完成"),
        ]),
    )
    plan = WorkflowDebugPlan.compile(view, None)
    assert plan.model_node_ids == ("classify", "extract")
    assert [route.branch for route in plan.routes] == [None, "库存查询", "知识查询", None]
    classifier_schema = plan.nodes["classify"].model_output_schema
    extractor_schema = plan.nodes["extract"].model_output_schema
    assert isinstance(classifier_schema, dict) and isinstance(extractor_schema, dict)
    category = cast(Validator, Draft202012Validator(classifier_schema))
    assert category.is_valid({"category": "库存查询"})
    assert not category.is_valid({"category": "未登记分类"})
    params = cast(Validator, Draft202012Validator(extractor_schema))
    assert params.is_valid({"store_id": "门店甲", "quantity": 0})
    assert not params.is_valid({"store_id": "门店甲", "quantity": "0"})
    assert not params.is_valid({"store_id": "门店甲"})
    assert not params.is_valid({"store_id": "门店甲", "quantity": 0, "approval": True})

    extract.configuration["参数"] = "store_id:string, store_id:number"
    with pytest.raises(AssetFailure, match="参数"):
        WorkflowDebugPlan.compile(view, None)
