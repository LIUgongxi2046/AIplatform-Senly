import json
from pathlib import Path

import pytest
from markdown_it import MarkdownIt
from senly.agent.tool_registry import AgentRole, AgentToolPublication, ToolRegistry
from senly.contracts.catalog import ToolCatalog
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_every_documented_tool_has_resolvable_input_and_result() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    catalog = ToolCatalog.model_validate_json((ROOT / "design/lld/tool-catalog.json").read_text())
    upgrade = json.loads((ROOT / "design/lld/governance-upgrade-v1.8.0.schema.json").read_text())
    registry = SchemaRegistry(tools, dependencies=[shared, upgrade])
    catalog.verify_schemas(registry)

    tokens = MarkdownIt().enable("table").parse((ROOT / "design/LLD-AGENT.md").read_text())
    tables: list[list[list[str]]] = []
    table: list[list[str]] = []
    row: list[str] | None = None
    for token in tokens:
        if token.type == "table_open":
            table = []
        elif token.type == "tr_open":
            row = []
        elif token.type == "inline" and row is not None:
            row.append(token.content)
        elif token.type == "tr_close" and row is not None:
            table.append(row)
            row = None
        elif token.type == "table_close":
            tables.append(table)
    tool_table = next(values for values in tables if values[0][0] == "tool_id")
    expected = {values[0] for values in tool_table[1:]}
    assert len(expected) == 11
    read_tools = ("query_ontology_graph", "traverse_ontology_links")
    stage_tool = "stage_ontology_action"
    assert {tool.tool_id for tool in catalog.tools} == expected | {*read_tools, stage_tool}
    assert len(registry.for_resource(upgrade["$id"]).definition_names) == 59

    tools = ToolRegistry(catalog, registry)
    explore = tools.bind(AgentRole.EXPLORE, read_tools)
    for tool_id in read_tools:
        assert tools.resolve(explore, tool_id).side_effect == "READ"
    executor = tools.bind(AgentRole.EXECUTE, (stage_tool,))
    assert tools.resolve(executor, stage_tool).side_effect == "PLATFORM_WRITE"
    for role in (AgentRole.EXPLORE, AgentRole.VERIFICATION):
        with pytest.raises(PermissionError):
            tools.bind(role, (stage_tool,))
    assert tools.bind(AgentRole.PLAN, ()).tool_ids == ()
    for tool_id in (*read_tools, stage_tool, *expected):
        with pytest.raises(PermissionError):
            tools.bind(AgentRole.PLAN, (tool_id,))

    previous = AgentToolPublication(
        role=AgentRole.EXECUTE,
        catalog_digest="3f0ea2f52ccb1b169f7ab442a3808509fc65c7bcae208e0762b62d2d6cb1a6f6",
        tool_ids=("ask_user_question", stage_tool),
    )
    assert tools.resolve(previous, "ask_user_question").operation_id == "persistWait"
    with pytest.raises(PermissionError):
        tools.resolve(previous, stage_tool)
