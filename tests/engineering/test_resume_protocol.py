import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts.models import CreateRunRequest, RunView
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_resume_field_preserves_parent_relationship_and_existing_callers() -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    identifier = str(uuid5(NAMESPACE_URL, "SIMULATED/resumed-run"))
    request: dict[str, JsonValue] = {
        "application_id": identifier,
        "manifest_id": identifier,
        "input": {"text": "模拟关联恢复检查", "resource_ids": [], "variables": {}},
        "purpose": "SIMULATED",
        "deadline_at": "2026-11-11T10:00:00Z",
    }
    registry = SchemaRegistry(schema)
    registry.validate("CreateRunRequest", request)
    assert CreateRunRequest.model_validate(request).resumed_from_run_id is None
    request["resumed_from_run_id"] = identifier
    registry.validate("CreateRunRequest", request)
    decoded = CreateRunRequest.model_validate(request)
    assert str(decoded.resumed_from_run_id) == identifier
    assert decoded.parent_run_id is None
    assert RunView.model_fields["resumed_from_run_id"].is_required() is False
    request["initiator_id"] = identifier
    with pytest.raises(ValueError, match="CreateRunRequest"):
        registry.validate("CreateRunRequest", request)
