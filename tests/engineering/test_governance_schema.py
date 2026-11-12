import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts import governance_models
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "design/lld/governance.schema.json").read_text())


@pytest.fixture(scope="module")
def registry() -> SchemaRegistry:
    return SchemaRegistry(
        SCHEMA,
        dependencies=[
            json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
            for name in ("shared", "core")
        ],
    )


def test_governance_operations_publish(contract_bundle: ContractBundle) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/governance.resources.json").read_text()
    )
    operations = {name for resource in api.resources for name in resource.operation_ids()}
    assert len(operations) == 13
    assert api.resources[2].create_schema == (
        "urn:senly:lld:governance:1.0.0#/$defs/UsageCorrectionInput"
    )
    assert all(resource.patch_schema is None for resource in api.resources)
    verify_publication(contract_bundle, ROOT, operations, set())


@pytest.mark.parametrize(
    "name",
    [
        "AuditCorrectionInput",
        "AuditExportInput",
        "IncidentAcknowledgeInput",
        "IncidentResolveInput",
        "UsageCorrectionInput",
        "UsageCorrectionReviewInput",
    ],
)
def test_governance_commands_exclude_trusted_results(name: str, registry: SchemaRegistry) -> None:
    definition = SCHEMA["$defs"][name]
    assert definition["additionalProperties"] is False
    assert (
        not {"created_by", "actor_id", "reviewed_by", "reviewed_at", "resolved_by", "state"}
        & definition["properties"].keys()
    )
    with pytest.raises(ValueError, match=name):
        registry.validate(name, {})


def test_governance_models_preserve_all_fields() -> None:
    definitions = SCHEMA["$defs"]
    for name, definition in definitions.items():
        if "properties" not in definition:
            continue
        expected = set(definition["properties"])
        required = set(definition["required"])
        if name in {"AuditEventView", "IncidentView", "UsageCorrectionView"}:
            expected |= set(definitions["GovernanceMetadata"]["properties"])
            required |= set(definitions["GovernanceMetadata"]["required"])
        model = getattr(governance_models, name)
        assert set(model.model_fields) == expected
        actual_required = {
            name for name, field in model.model_fields.items() if field.is_required()
        }
        assert actual_required == required


@pytest.mark.parametrize(
    ("state", "amount", "reviewed", "accepted"),
    [
        ("Unknown", None, False, True),
        ("Unknown", "0", False, False),
        ("Verified", None, True, False),
        ("Verified", "0", False, False),
        ("Verified", "0", True, True),
    ],
)
def test_simulated_usage_correction_retains_unknown_and_review(
    state: str, amount: str | None, reviewed: bool, accepted: bool, registry: SchemaRegistry
) -> None:
    identifier = str(uuid5(NAMESPACE_URL, "SIMULATED/governance/correction"))
    now = "2026-11-11T00:00:00Z"
    payload: JsonValue = {
        "environment_id": identifier,
        "organization_id": identifier,
        "resource_id": identifier,
        "version": "1",
        "created_by": identifier,
        "created_at": now,
        "call_id": identifier,
        "correction_version": "1",
        "previous_correction_id": None,
        "reason": "模拟账单核查",
        "evidence_refs": ["SIMULATED/bill"],
        "bill_ref": identifier,
        "original_usage_ref": "SIMULATED/original",
        "pricing_version": identifier,
        "corrected_usage": [],
        "corrected_amount": amount,
        "currency": "CNY",
        "state": state,
        "reviewed_by": identifier if reviewed else None,
        "reviewed_at": now if reviewed else None,
        "review_ref": identifier if reviewed else None,
    }
    if accepted:
        registry.validate("UsageCorrectionView", payload)
        decoded = governance_models.UsageCorrectionView.model_validate(payload)
        assert decoded.corrected_amount == amount
    else:
        with pytest.raises(ValueError, match="UsageCorrectionView"):
            registry.validate("UsageCorrectionView", payload)
