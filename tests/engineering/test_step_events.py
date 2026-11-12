import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts.models import StreamEvent
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def registry() -> SchemaRegistry:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    return SchemaRegistry(
        shared,
        dependencies=[
            json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
            for name in ("runtime", "tools", "core")
        ],
    )


def step_event(status: str, event_type: str) -> tuple[StreamEvent, dict[str, JsonValue]]:
    identifier = str(uuid5(NAMESPACE_URL, "SIMULATED/step-event"))
    now = "2026-11-11T00:00:00Z"
    wait: JsonValue = {
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "run_id": identifier,
        "step_id": identifier,
        "wait_id": identifier,
        "version": "1",
        "kind": "DEVICE",
        "status": "Pending",
        "object_id": identifier,
        "object_version": "1",
        "parameter_hash": "a" * 64,
        "responsible_principal_id": identifier,
        "responsible_role": None,
        "expires_at": now,
        "wake_condition_ref": "SIMULATED/device",
        "question": None,
        "answer_schema": None,
        "source_ref": None,
        "decision_ref": None,
        "resolution_ref": None,
        "evidence_refs": [],
    }
    step: JsonValue = {
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "run_id": identifier,
        "step_id": identifier,
        "node_key": "SIMULATED",
        "activation_no": 0,
        "status": status,
        "version": "2",
        "result_ref": None,
        "blockers": [wait] if status == "Waiting" else [],
        "started_at": now if status != "Ready" else None,
        "finished_at": now if status in {"Succeeded", "Failed", "Skipped", "Cancelled"} else None,
        "error": None,
    }
    envelope: dict[str, JsonValue] = {
        "result_ref": "SIMULATED/step/version/2",
        "schema_id": "urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
        "schema_version": "1.0.0",
        "content": step,
    }
    event = StreamEvent.model_validate(
        {
            "schema_version": "1.0.0",
            "event_id": identifier,
            "event_type": event_type,
            "run_id": identifier,
            "environment_id": identifier,
            "organization_id": identifier,
            "sequence": "2",
            "cursor": "SIMULATED/cursor",
            "aggregate_version": "3",
            "occurred_at": now,
            "data": {
                "kind": "resource_changed",
                "resource_type": "step",
                "object_id": identifier,
                "version": "2",
                "result_ref": envelope["result_ref"],
            },
        }
    )
    return event, envelope


@pytest.mark.parametrize(
    "status", ["Ready", "Running", "Waiting", "Succeeded", "Failed", "Skipped", "Cancelled"]
)
def test_step_updated_reads_each_versioned_step_status(
    status: str, registry: SchemaRegistry
) -> None:
    event, envelope = step_event(status, "step.updated")
    result = registry.decode_step_event_result(event, envelope)
    assert result.status.value == status
    assert result.version == "2"


@pytest.mark.parametrize("event_type", ["step.started", "step.waiting"])
@pytest.mark.parametrize("status", ["Succeeded", "Failed", "Skipped", "Cancelled"])
def test_terminal_steps_reject_start_and_wait_notifications(
    event_type: str, status: str, registry: SchemaRegistry
) -> None:
    event, envelope = step_event(status, event_type)
    with pytest.raises(ValueError, match="状态不一致"):
        registry.decode_step_event_result(event, envelope)


@pytest.mark.parametrize(
    "field", ["environment_id", "organization_id", "run_id", "step_id", "version"]
)
def test_step_event_rejects_unrelated_result(field: str, registry: SchemaRegistry) -> None:
    event, envelope = step_event("Succeeded", "step.updated")
    content = envelope["content"]
    assert isinstance(content, dict)
    content[field] = "3" if field == "version" else str(uuid5(NAMESPACE_URL, "SIMULATED/other"))
    with pytest.raises(ValueError, match="不一致"):
        registry.decode_step_event_result(event, envelope)
