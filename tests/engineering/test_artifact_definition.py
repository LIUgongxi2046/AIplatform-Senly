import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_artifact_cp05_definition_fixes_original_file_and_business_provenance() -> None:
    schema = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    definition = schema["$defs"]["ArtifactDefinition"]
    assert definition["additionalProperties"] is False
    assert set(definition["required"]) == {
        "artifact_id",
        "artifact_version",
        "object_ref",
        "source_run_id",
        "template_ref",
        "source_refs",
        "source_bindings",
        "purpose",
        "retention_policy_id",
        "license_ref",
        "media_type",
        "checksum",
    }
    assert set(definition["required"]) == set(definition["properties"])
    creation = schema["$defs"]["ArtifactCreateInput"]["properties"]
    assert {"checksum", "media_type", "review_state", "status"}.isdisjoint(creation)


def test_artifact_source_binding_fixes_original_result_schema_and_content_digest() -> None:
    schema = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    binding = schema["$defs"]["ArtifactSourceBinding"]
    assert binding["additionalProperties"] is False
    assert set(binding["required"]) == {
        "result_ref",
        "schema_id",
        "schema_version",
        "content_checksum",
    }
    assert schema["$defs"]["ArtifactDefinition"]["properties"]["source_bindings"]["items"] == {
        "$ref": "#/$defs/ArtifactSourceBinding"
    }
