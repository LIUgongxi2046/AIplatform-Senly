import subprocess
from pathlib import Path

from markdown_it import MarkdownIt
from senly.contracts.publication import ContractBundle, verify_publication

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_run_openapi_and_external_references_validate() -> None:
    subprocess.run(
        ["openapi-spec-validator", "services/platform/openapi/runs.openapi.json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )


def test_ac_c02_core_openapi_and_external_references_validate(
    contract_bundle: ContractBundle,
) -> None:
    tokens = MarkdownIt().enable("table").parse((ROOT / "design/LLD-BACK.md").read_text())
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
    core_table = next(values for values in tables if values[0][0] == "operation_id")
    expected = {name for values in core_table[1:] for name in values[0].split(" / ")}
    assert len(expected) == 29
    verify_publication(contract_bundle, ROOT, expected, set())
