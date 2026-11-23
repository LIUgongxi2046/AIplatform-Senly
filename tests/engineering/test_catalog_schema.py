import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_catalog_publication_preserves_release_and_asset_inputs() -> None:
    schema = json.loads((ROOT / "design/lld/catalog.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    assets = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    for name in core["$defs"]["PublishReleaseInput"]["required"]:
        assert schema["$defs"]["CatalogPublishInput"]["properties"][name] == {
            "$ref": core["$id"] + "#/$defs/PublishReleaseInput/properties/" + name
        }
    asset_input = schema["$defs"]["AssetRevisionPublishInput"]
    assert "application_id" not in asset_input["properties"]
    for name in assets["$defs"]["AssetPublishInput"]["required"]:
        assert asset_input["properties"][name] == {
            "$ref": assets["$id"] + "#/$defs/AssetPublishInput/properties/" + name
        }
    assert schema["$defs"]["CatalogSubmitInput"]["properties"]["dependency_versions"] == {
        "$ref": assets["$id"] + "#/$defs/AssetPublishInput/properties/dependency_versions"
    }
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/catalog.resources.json").read_text()
    )
    revision = next(resource for resource in api.resources if resource.name == "asset-revisions")
    assert revision.patch_schema is None
    publish = next(command for command in revision.commands if command.name == "publish")
    assert publish.input_schema == schema["$id"] + "#/$defs/AssetRevisionPublishInput"
    workflow = api.to_openapi()["paths"]["/api/v1/applications/{id}/workflow"]
    assert workflow["get"]["operationId"] == "getApplicationWorkflow"
    assert workflow["put"]["operationId"] == "saveApplicationWorkflow"
    assert workflow["put"]["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": schema["$id"] + "#/$defs/ApplicationWorkflowInput",
    }
    paths = api.to_openapi()["paths"]
    package = paths["/api/v1/applications/{id}/workflow-package"]
    assert package["get"]["operationId"] == "exportWorkflowPackage"
    assert package["get"]["x-permission"] == "application.export"
    assert package["put"]["x-required-readback"] == "getApplicationWorkflow"
    assert package["put"]["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": schema["$id"] + "#/$defs/ApplicationWorkflowView",
    }
    preview = paths["/api/v1/applications/{id}/preview-workflow-package"]["post"]
    assert preview["operationId"] == "previewWorkflowPackage"
    assert preview["x-permission"] == "application.read"
    assert "x-required-readback" not in preview and "x-idempotency-scope" not in preview
    assert preview["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": schema["$id"] + "#/$defs/WorkflowPackagePreviewInput",
    }
    assert preview["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": schema["$id"] + "#/$defs/WorkflowPackagePreview",
    }
    copy = paths["/api/v1/applications/{id}/copy-workflow-package"]["post"]
    assert copy["operationId"] == "copyWorkflowPackage"
    assert copy["x-permission"] == "application.create"
    assert copy["x-required-readback"] == "getApplication"
    assert "201" in copy["responses"]
    assert {"$ref": "#/components/parameters/IfMatch"} in copy["parameters"]


def test_ac_c02_catalog_inputs_exclude_publication_and_review_results() -> None:
    schema = json.loads((ROOT / "design/lld/catalog.schema.json").read_text())
    dependencies = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("shared", "core", "assets", "tools")
    ]
    registry = SchemaRegistry(schema, dependencies=dependencies)
    registry.validate_reference(
        schema["$id"] + "#/$defs/CatalogSubmitInput/properties/dependency_versions", []
    )
    with pytest.raises(ValueError, match="dependency_versions"):
        registry.validate_reference(
            schema["$id"] + "#/$defs/CatalogPublishInput/properties/dependency_versions", []
        )
    managed = {
        "environment_id",
        "organization_id",
        "created_by",
        "checksum",
        "status",
        "review_state",
        "review_ref",
        "evaluation_ref",
        "release_pointer",
        "manifest_ref",
    }
    for name in (
        "ProjectCreateInput",
        "ProjectPatchInput",
        "ApplicationCreateInput",
        "ApplicationPatchInput",
        "AssetRevisionCreateInput",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    for name in ("ProjectPatchInput", "ApplicationPatchInput"):
        with pytest.raises(ValueError, match=name):
            registry.validate(name, {})


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("ProjectView", {"status": "Published", "review_state": "PendingReview"}),
        ("ProjectView", {"status": "Published", "release_refs": []}),
        ("ApplicationView", {"status": "Published", "release_pointer": None}),
        (
            "ApplicationView",
            {"status": "Published", "release_pointer": {"status": "DISABLED"}},
        ),
        ("AssetRevisionView", {"status": "Published", "evaluation_ref": None}),
        ("AssetRevisionView", {"status": "Published", "manifest_ref": None}),
    ],
)
def test_ac_c02_catalog_rejects_incomplete_publication_fields(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/catalog.schema.json").read_text())
    validator = cast(Validator, Draft202012Validator({"allOf": schema["$defs"][name]["allOf"]}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)
