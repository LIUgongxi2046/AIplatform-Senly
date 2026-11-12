import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from referencing.exceptions import Unresolvable
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_history_query_parameters_apply_only_to_detail_reads() -> None:
    source = json.loads((ROOT / "services/platform/openapi/catalog.resources.json").read_text())
    source["resources"][0]["detail_query_parameters"] = [
        {"name": "revision", "schema_ref": "urn:senly:lld:shared:1.0.0#/$defs/Version"}
    ]
    specification = ResourceApi.model_validate(source).to_openapi()
    detail = specification["paths"]["/api/v1/projects/{id}"]
    assert detail["parameters"] == [{"$ref": "#/components/parameters/Id"}]
    assert detail["get"]["parameters"] == [
        {
            "name": "revision",
            "in": "query",
            "required": False,
            "schema": {"$ref": "urn:senly:lld:shared:1.0.0#/$defs/Version"},
        }
    ]
    assert not any(
        parameter.get("name") == "revision" for parameter in detail["patch"]["parameters"]
    )


@pytest.mark.parametrize(
    ("name", "count"), [("id", 1), ("cursor", 1), ("limit", 1), ("revision", 2)]
)
def test_ac_c02_history_rejects_reserved_and_duplicate_parameters(name: str, count: int) -> None:
    source = json.loads((ROOT / "services/platform/openapi/catalog.resources.json").read_text())
    parameter = {"name": name, "schema_ref": "urn:senly:lld:shared:1.0.0#/$defs/Version"}
    source["resources"][0]["detail_query_parameters"] = [parameter] * count
    with pytest.raises(ValidationError, match="详情查询参数"):
        ResourceApi.model_validate(source)


def test_ac_c02_history_requires_registered_parameter_schemas() -> None:
    source = json.loads((ROOT / "services/platform/openapi/catalog.resources.json").read_text())
    source["resources"][0]["detail_query_parameters"] = [
        {"name": "revision", "schema_ref": "urn:senly:unregistered:1.0.0"}
    ]
    schema = json.loads((ROOT / "design/lld/catalog.schema.json").read_text())
    dependencies = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("shared", "core", "assets", "tools")
    ]
    registry = SchemaRegistry(schema, dependencies=dependencies)
    with pytest.raises(Unresolvable, match="urn:senly:unregistered"):
        ResourceApi.model_validate(source).verify_schemas(registry)


@pytest.mark.parametrize(
    ("family", "expected"),
    [
        (
            "assets",
            {"skills": "revision", "context-profiles": "revision", "artifacts": "artifact_version"},
        ),
        ("catalog", {"projects": "revision", "applications": "revision"}),
        (
            "opportunities",
            {"opportunities": "revision", "use-cases": "revision", "readiness": "revision"},
        ),
    ],
)
def test_ac_c02_versioned_resources_register_selected_history(
    family: str, expected: dict[str, str]
) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / f"services/platform/openapi/{family}.resources.json").read_text()
    )
    specification = api.to_openapi()
    for resource in api.resources:
        if resource.name in expected:
            name = expected[resource.name]
            parameters = specification["paths"]["/api/v1/" + resource.name + "/{id}"]["get"][
                "parameters"
            ]
            assert parameters == [
                {
                    "name": name,
                    "in": "query",
                    "required": False,
                    "schema": {"$ref": "urn:senly:lld:shared:1.0.0#/$defs/Version"},
                }
            ]
