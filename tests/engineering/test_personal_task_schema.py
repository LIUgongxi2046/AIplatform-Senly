import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_personal_task_read_protocol_preserves_original_run(
    contract_bundle: ContractBundle,
) -> None:
    path = ROOT / "services/platform/openapi/personal-tasks.resources.json"
    api = ResourceApi.model_validate_json(path.read_text())
    resource = api.resources[0]
    assert resource.create_schema is None
    assert resource.patch_schema is None
    assert resource.commands == ()
    assert set(resource.operation_ids()) == {"listPersonalTasks", "getPersonalTask"}
    assert {parameter.name for parameter in resource.query_parameters} == {
        "execution_state",
        "execution_location",
        "schedule_id",
        "created_after",
        "search",
    }
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    fields = schema["$defs"]["PersonalTaskView"]["properties"]
    assert fields["run"] == {"$ref": "#/$defs/RunView"}
    assert {
        "parent_run_id",
        "child_run_ids",
        "cases",
        "artifacts",
        "steps",
        "actual_costs",
    } <= fields.keys()
    assert "state" not in fields
    verify_publication(contract_bundle, ROOT, set(resource.operation_ids()), set())


@pytest.mark.parametrize(
    ("location", "device", "accepted"),
    [
        ("CLOUD", None, True),
        ("CLOUD", "DEVICE", False),
        ("DEVICE", None, True),
        ("DEVICE", "DEVICE", True),
    ],
)
def test_simulated_personal_task_steps_preserve_device_session_availability(
    location: str, device: str | None, accepted: bool
) -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema)
    identifier = str(uuid5(NAMESPACE_URL, "SIMULATED/personal-task"))
    step: JsonValue = {
        "step_id": identifier,
        "run_id": identifier,
        "version": "1",
        "execution_location": location,
        "device_session_id": identifier if device else None,
        "result_ref": "SIMULATED/personal-task/step",
    }
    if accepted:
        registry.validate("PersonalTaskStep", step)
    else:
        with pytest.raises(ValueError, match="PersonalTaskStep"):
            registry.validate("PersonalTaskStep", step)


@pytest.mark.parametrize(
    ("state", "amount", "accepted"),
    [("Unknown", None, True), ("Unknown", "0", False), ("Reconciled", None, False)],
)
def test_simulated_personal_task_cost_retains_child_call_scope(
    state: str, amount: str | None, accepted: bool
) -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema)
    cost: JsonValue = {
        "currency": "CNY",
        "actual_amount": amount,
        "metering_state": state,
        "call_set_snapshot_ref": "SIMULATED/personal-task/calls",
        "includes_child_runs": True,
    }
    if accepted:
        registry.validate("PersonalTaskCost", cost)
    else:
        with pytest.raises(ValueError, match="PersonalTaskCost"):
            registry.validate("PersonalTaskCost", cost)
