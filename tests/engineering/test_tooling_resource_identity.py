import json
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import JsonValue, ValidationError
from senly.contracts import capability_models
from senly.contracts.registry import SchemaRegistry


@pytest.mark.parametrize("kind", ["API", "TOOL"])
def test_tooling_resource_identity_preserves_scope_and_version(kind: str) -> None:
    root = Path(__file__).resolve().parents[2]
    documents = [
        json.loads(path.read_text())
        for path in (root / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    ]
    schema = next(item for item in documents if item["$id"] == "urn:senly:lld:capabilities:1.0.0")
    registry = SchemaRegistry(schema, [item for item in documents if item is not schema])
    payload: dict[str, JsonValue] = {
        "environment_id": str(uuid4()),
        "organization_id": str(uuid4()),
        "resource_kind": kind,
        "resource_id": str(uuid4()),
        "resource_revision": "3",
    }
    registry.validate("ToolingResourceIdentity", payload)
    model = capability_models.ToolingResourceIdentity.model_validate(payload)
    assert model.model_dump(mode="json") == payload
    for changed in (
        {"resource_kind": "MODEL"},
        {"resource_revision": "0"},
        {"resource_id": "API-1"},
    ):
        invalid = {**payload, **changed}
        with pytest.raises(ValidationError):
            capability_models.ToolingResourceIdentity.model_validate(invalid)
