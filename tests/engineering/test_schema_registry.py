import json
from pathlib import Path

import pytest
from referencing.exceptions import Unresolvable
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_current_shared_schema_registers_all_definitions() -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema)
    assert registry.definition_names == frozenset(schema["$defs"])


def test_ac_c02_missing_schema_rejects_release() -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema)
    with pytest.raises(ValueError, match="MissingProductionOperation"):
        registry.require_definitions(["RunInput", "MissingProductionOperation"])


def test_ac_c02_empty_run_input_is_rejected() -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema)
    with pytest.raises(ValueError, match="RunInput"):
        registry.validate("RunInput", {})


def test_ac_c02_tool_schema_resolves_shared_types_before_publication() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    registry = SchemaRegistry(tools, dependencies=[shared])
    registry.require_definitions(["AskUserQuestionInput", "ToolResultEnvelope"])


def test_ac_c02_unregistered_schema_dependency_is_rejected() -> None:
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    with pytest.raises(Unresolvable):
        SchemaRegistry(tools)


def test_ac_c02_duplicate_schema_identity_is_rejected() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    with pytest.raises(ValueError, match="Schema标识重复"):
        SchemaRegistry(shared, dependencies=[shared])


def test_ac_c02_actual_document_sample_schema_supports_explicit_artifact_uri() -> None:
    path = ROOT / "design/lld/sample.schema.json"
    schema = json.loads(path.read_text())
    samples = json.loads((ROOT / "design/lld/sample_dataset.json").read_text())
    registry = SchemaRegistry(schema, base_uri=path.as_uri())
    registry.validate_reference(path.as_uri(), samples)


def test_ac_c02_registered_resource_scope_preserves_local_definitions() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    registry = SchemaRegistry(shared, dependencies=[core])
    scoped = registry.for_resource(core["$id"])
    scoped.require_definitions(["ControlledResult"])
    scoped.require_schema_references(["#/$defs/ControlledResult"])
    registry.require_definitions(["RunView"])
    with pytest.raises(ValueError, match="ControlledResult"):
        registry.require_definitions(["ControlledResult"])
    with pytest.raises(Unresolvable):
        registry.for_resource("urn:senly:unregistered")
