import json
from pathlib import Path

from markdown_it import MarkdownIt
from senly.contracts.catalog import ToolCatalog
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_every_documented_tool_has_resolvable_input_and_result() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    catalog = ToolCatalog.model_validate_json((ROOT / "design/lld/tool-catalog.json").read_text())
    registry = SchemaRegistry(tools, dependencies=[shared])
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
    assert expected == {tool.tool_id for tool in catalog.tools}
    assert len(expected) == 11
