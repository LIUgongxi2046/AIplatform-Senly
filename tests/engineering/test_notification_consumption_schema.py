import json
from pathlib import Path

import pytest
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_notification_consumption_preserves_original_source_and_job() -> None:
    personal = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(personal, dependencies=[shared])
    registry.require_definitions(["NotificationConsumptionInput", "NotificationConsumptionResult"])
    identifier = "00000000-0000-4000-8000-000000000001"
    source: dict[str, JsonValue] = {
        "source_kind": "WAIT",
        "event_id": identifier,
        "source_resource_id": identifier,
        "source_version": "1",
        "receiver_id": identifier,
    }
    registry.validate("NotificationConsumptionInput", source)
    result: dict[str, JsonValue] = {
        **source,
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "run_id": identifier,
        "step_id": identifier,
        "job_id": identifier,
        "state": "SUCCEEDED",
        "notification_ids": [identifier],
        "error": None,
    }
    registry.validate("NotificationConsumptionResult", result)
    for field in ("environment_id", "organization_id", "run_id", "step_id", "job_id"):
        invalid = dict(result)
        invalid.pop(field)
        with pytest.raises(ValueError):
            registry.validate("NotificationConsumptionResult", invalid)
    for invalid in (
        {**source, "source_kind": "runtime"},
        {**source, "source_version": "0"},
        {**source, "receiver_id": ""},
        {**source, "authorized": True},
    ):
        with pytest.raises(ValueError):
            registry.validate("NotificationConsumptionInput", invalid)
    invalid_results: tuple[dict[str, JsonValue], ...] = (
        {**result, "state": "FAILED"},
        {**result, "state": "REJECTED"},
        {**result, "notification_ids": [identifier, identifier]},
        {**result, "state": "DELIVERED"},
    )
    for invalid in invalid_results:
        with pytest.raises(ValueError):
            registry.validate("NotificationConsumptionResult", invalid)
