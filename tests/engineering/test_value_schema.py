import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts import value_models
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "design/lld/value.schema.json").read_text())


def test_value_resources_publish_with_independent_permissions(
    contract_bundle: ContractBundle,
) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/value.resources.json").read_text()
    )
    operations = {name for resource in api.resources for name in resource.operation_ids()}
    assert len(operations) == 19
    for resource in api.resources:
        assert resource.patch_schema is None
        assert {command.name for command in resource.commands} == {"record", "verify", "confirm"}
        assert len({command.permission for command in resource.commands}) == 3
    verify_publication(contract_bundle, ROOT, operations, set())


def test_value_models_preserve_complete_fields() -> None:
    for name, definition in SCHEMA["$defs"].items():
        if "properties" not in definition:
            continue
        fields = set(definition["properties"])
        required = set(definition["required"])
        if name in {"AdoptionView", "ValueRecordView", "SupportItemView"}:
            fields |= set(SCHEMA["$defs"]["ValueMetadata"]["properties"])
            required |= set(SCHEMA["$defs"]["ValueMetadata"]["required"])
        model = getattr(value_models, name)
        assert set(model.model_fields) == fields
        actual_required = {
            name for name, field in model.model_fields.items() if field.is_required()
        }
        assert actual_required == required


@pytest.mark.parametrize(
    "name",
    [
        "AdoptionCohortDefinition",
        "AdoptionTaskInput",
        "ValueCheckInput",
        "ValueRecordDefinition",
        "ValueRecordInput",
        "SupportDefinition",
        "SupportRecordInput",
        "SupportVerifyInput",
    ],
)
def test_value_requests_exclude_trusted_results(name: str) -> None:
    definition = SCHEMA["$defs"][name]
    assert definition["additionalProperties"] is False
    assert (
        not {
            "created_by",
            "confirmed_by",
            "finance_decision_ref",
            "verification_ref",
            "requester_id",
        }
        & definition["properties"].keys()
    )
    with pytest.raises(ValueError, match=name):
        SchemaRegistry(SCHEMA).validate(name, {})


@pytest.mark.parametrize(
    ("eligible", "entered", "run", "adoption", "complete", "quality", "accepted"),
    [
        (True, True, True, "ORIGINAL", True, True, True),
        (False, False, False, "UNUSED", False, False, True),
        (False, True, True, "ORIGINAL", True, True, False),
        (True, True, False, "ORIGINAL", True, True, False),
        (True, False, False, "MODIFIED", True, True, False),
        (True, True, True, "ORIGINAL", False, True, False),
    ],
)
def test_simulated_adoption_preserves_eligibility_and_business_acceptance(
    eligible: bool,
    entered: bool,
    run: bool,
    adoption: str,
    complete: bool,
    quality: bool,
    accepted: bool,
) -> None:
    identifier = str(uuid5(NAMESPACE_URL, "SIMULATED/value/task"))
    payload: JsonValue = {
        "expected_version": "1",
        "business_key": "SIMULATED/business-key",
        "source_task_ref": "SIMULATED/source-task",
        "run_id": identifier if run else None,
        "eligible": eligible,
        "entered_ai": entered,
        "adoption": adoption,
        "business_complete": complete,
        "quality_accepted": quality,
        "reason": "模拟任务采用检查",
        "evidence_refs": ["SIMULATED/evidence"],
        "occurred_at": "2026-11-11T00:00:00Z",
        "supersedes_record_id": None,
    }
    registry = SchemaRegistry(SCHEMA)
    if accepted:
        registry.validate("AdoptionTaskInput", payload)
    else:
        with pytest.raises(ValueError, match="AdoptionTaskInput"):
            registry.validate("AdoptionTaskInput", payload)
