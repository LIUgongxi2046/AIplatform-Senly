import json
from pathlib import Path

from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_asset_packages_preserve_complete_published_content() -> None:
    schema = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    dependencies = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("shared", "core", "tools")
    ]
    registry = SchemaRegistry(schema, dependencies=dependencies)
    registry.require_definitions({
        "SkillPackage", "ContextProfilePackage", "AssetPackageFile", "AssetPackageFileDescriptor",
    })
    skill = schema["$defs"]["SkillPackage"]
    expected = {
        "skill_id",
        "version",
        "owner",
        "purpose",
        "input_schema_ref",
        "output_schema_ref",
        "workflow_ref",
        "tool_versions",
        "knowledge_manifest",
        "required_permissions",
        "completion_rule",
        "evaluation_ref",
        "checksum",
        "context_profile",
        "files",
        "entrypoint",
    }
    assert expected <= set(skill["required"])
    assert skill["properties"]["entrypoint"] == {"const": "SKILL.md"}
    definition = schema["$defs"]["SkillDefinition"]
    for name in definition["properties"]:
        assert name in skill["required"]
        assert skill["properties"][name] == {"$ref": f"#/$defs/SkillDefinition/properties/{name}"}
    for name in ("SkillPackage", "ContextProfilePackage"):
        package = schema["$defs"][name]
        assert package["additionalProperties"] is False
        assert not {"status", "manifest_ref", "created_by", "effective"} & set(
            package["properties"]
        )
        assert {"source_environment_id", "source_organization_id", "format_version"} <= set(
            package["required"]
        )
        files = package["properties"]["files"]
        assert files["minItems"] == 1
        assert files["items"] == {"$ref": "#/$defs/AssetPackageFile"}
    file = schema["$defs"]["AssetPackageFile"]
    assert set(file["required"]) == {
        "path",
        "resource_id",
        "resource_version",
        "media_type",
        "encoding",
        "content",
        "byte_length",
        "checksum",
        "license_ref",
    }
    descriptor = schema["$defs"]["AssetPackageFileDescriptor"]
    assert descriptor["additionalProperties"] is False
    assert set(descriptor["required"]) == set(file["required"]) - {"content"}
    assert descriptor["properties"]["encoding"]["enum"] == ["UTF8", "BASE64"]
    for key in descriptor["properties"]:
        assert file["properties"][key] == {
            "$ref": f"#/$defs/AssetPackageFileDescriptor/properties/{key}",
        }
