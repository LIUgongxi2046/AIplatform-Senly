import json
from pathlib import Path
from typing import cast
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts.core_models import NativeUsageEntry
from senly.contracts.metering_models import BudgetScopeInput, MeteringNativeUsageEntry, PricingRate
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
IDENTIFIER = str(uuid5(NAMESPACE_URL, "SIMULATED/FR07/public-metering"))
START = "2026-11-11T00:00:00Z"
END = "2026-12-11T00:00:00Z"


@pytest.fixture(scope="module")
def registry() -> SchemaRegistry:
    documents = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("metering", "shared", "core", "governance")
    ]
    return SchemaRegistry(documents[0], documents[1:])


def usage() -> dict[str, JsonValue]:
    return {
        "source_field": "input_tokens_details.cached_tokens",
        "native_unit": "token",
        "quantity": "128",
        "state": "Known",
        "category": "CACHE_READ",
        "accounting_role": "SUBSET",
        "included_in": ["input_tokens"],
        "reason": None,
        "evidence_ref": "SIMULATED/usage/original/1",
    }


def metadata() -> dict[str, JsonValue]:
    return {
        "schema_version": "1.0.0",
        "environment_id": IDENTIFIER,
        "organization_id": IDENTIFIER,
        "version": "1",
        "created_at": START,
        "created_by": IDENTIFIER,
        "updated_at": START,
    }


def attribution() -> dict[str, JsonValue]:
    return {
        "initiator_type": "EMPLOYEE",
        "initiator_id": IDENTIFIER,
        "executor_id": IDENTIFIER,
        "initiator_employee_id": IDENTIFIER,
        "service_principal_id": None,
        "owner_org_id": IDENTIFIER,
        "department_id": None,
        "responsible_employee_id": None,
        "cost_center_id": None,
        "organization_snapshot_ref": IDENTIFIER,
        "trigger_origin": "INTERACTIVE",
        "schedule_id": None,
        "delegation_id": None,
    }


def model_call() -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {
        "call_id": IDENTIFIER,
        "run_id": IDENTIFIER,
        "step_id": IDENTIFIER,
        "parent_call_id": None,
        "application_id": IDENTIFIER,
        "execution_manifest_id": IDENTIFIER,
        "attribution": attribution(),
        "configuration": {
            "model_id": IDENTIFIER,
            "model_revision": "1",
            "model_version": "SIMULATED-1",
            "configuration_ref": IDENTIFIER,
            "pricing_version": IDENTIFIER,
            "provider": "SIMULATED",
            "endpoint_ref": IDENTIFIER,
            "region": "SIMULATED-local",
            "credential_ref": IDENTIFIER,
            "credential_version": IDENTIFIER,
        },
        "purpose": "SIMULATED-FR07公开计量",
        "request_id": IDENTIFIER,
        "trace_id": "0123456789abcdef0123456789abcdef",
        "span_id": "0123456789abcdef",
        "provider_request_id": "SIMULATED-request-1",
        "send_state": "SendUnknown",
        "usage_state": "Unknown",
        "sent_at": None,
        "finished_at": None,
        "request_ref": "SIMULATED/request/1",
        "response_ref": None,
        "raw_usage_ref": None,
        "usage_definition_ref": IDENTIFIER,
        "native_usage": [],
        "actual_amount": None,
        "currency": "CNY",
        "cost_source_ref": None,
        "reservations": [
            {
                "scope_id": IDENTIFIER,
                "call_id": IDENTIFIER,
                "amount": "20.00000000",
                "currency": "CNY",
                "status": "Open",
                "version": "1",
                "estimate_basis_ref": IDENTIFIER,
                "settled_amount": None,
                "resolution_ref": None,
            }
        ],
        "reconciliation_ref": None,
        "correction_refs": [],
        "error": None,
    }
    return metadata() | payload


def test_fr07_read_and_budget_operations_publish(contract_bundle: ContractBundle) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/metering.resources.json").read_text()
    )
    identifiers = {name for resource in api.resources for name in resource.operation_ids()}
    assert len(identifiers) == 15
    assert {"getModelCall", "requestBudgetScope", "approveBudgetAdjustment"} <= identifiers
    verify_publication(contract_bundle, ROOT, identifiers | {"createUsageCorrection"}, set())
    specification = api.to_openapi()
    assert "/api/v1/model-calls/{id}" in specification["paths"]
    assert "post" not in specification["paths"]["/api/v1/model-calls"]


def test_native_classification_preserves_original_unit_and_inclusion(
    registry: SchemaRegistry,
) -> None:
    payload = usage()
    registry.validate("MeteringNativeUsageEntry", payload)
    result = MeteringNativeUsageEntry.model_validate(payload)
    assert result.quantity == "128"
    assert [item.root for item in result.included_in] == ["input_tokens"]


@pytest.mark.parametrize(
    "change",
    [
        {"quantity": None},
        {"quantity": 128},
        {"quantity": "-1"},
        {"included_in": []},
        {"included_in": ["input_tokens", "input_tokens"]},
        {"evidence_ref": None},
        {"state": "Unknown", "quantity": "128", "reason": "尚未取得"},
        {"state": "NotApplicable", "quantity": None, "reason": None},
        {"accounting_role": "INDEPENDENT", "included_in": ["input_tokens"]},
    ],
)
def test_invalid_native_classification_fails(
    registry: SchemaRegistry, change: dict[str, JsonValue]
) -> None:
    with pytest.raises(ValueError):
        registry.validate("MeteringNativeUsageEntry", usage() | change)


@pytest.mark.parametrize("state", ["Unknown", "NotApplicable"])
def test_missing_or_unsupported_usage_retains_null(registry: SchemaRegistry, state: str) -> None:
    payload = usage() | {
        "state": state,
        "quantity": None,
        "accounting_role": "NOT_APPLICABLE" if state == "NotApplicable" else "UNKNOWN",
        "included_in": [],
        "reason": "SIMULATED原生口径核查依据",
    }
    registry.validate("MeteringNativeUsageEntry", payload)


@pytest.mark.parametrize("state", ["Known", "Unknown"])
def test_existing_usage_round_trip_retains_compatibility(
    registry: SchemaRegistry, state: str
) -> None:
    payload: dict[str, JsonValue] = {
        "source_field": "input_tokens",
        "native_unit": "token",
        "quantity": "512" if state == "Known" else None,
        "state": state,
    }
    result = NativeUsageEntry.model_validate(payload)
    registry.validate_reference(
        "urn:senly:lld:core:1.0.0#/$defs/NativeUsageEntry",
        result.model_dump(mode="json"),
    )


def test_budget_request_contains_application_and_separate_approval(
    registry: SchemaRegistry,
) -> None:
    payload: dict[str, JsonValue] = {
        "parent_scope_id": None,
        "scope_kind": "COST_CENTER",
        "subject_ref": IDENTIFIER,
        "currency": "CNY",
        "requested_limit_amount": "2000.00000000",
        "valid_from": START,
        "valid_until": END,
        "reason": "SIMULATED新增调用与核查费用",
        "evidence_refs": [IDENTIFIER],
    }
    registry.validate("BudgetScopeInput", payload)
    assert BudgetScopeInput.model_validate(payload).requested_limit_amount == "2000.00000000"
    for field in ("approved_by", "confirmed_amount", "reserved_amount"):
        with pytest.raises(ValueError):
            registry.validate("BudgetScopeInput", payload | {field: IDENTIFIER})


@pytest.mark.parametrize("amount", ["0", "0.0", "0.00000000", "-1", "0.000000001"])
def test_pricing_units_require_positive_exact_decimal(
    registry: SchemaRegistry, amount: str
) -> None:
    payload: dict[str, JsonValue] = {
        "source_field": "input_tokens",
        "native_unit": "token",
        "unit_amount": "2.00000000",
        "units_per_rate": amount,
        "cost_kind": "PROVIDER_USAGE",
        "allocation_rule_ref": None,
    }
    with pytest.raises(ValueError):
        registry.validate("PricingRate", payload)
    with pytest.raises(ValueError):
        PricingRate.model_validate(payload)


def test_resource_allocation_requires_approved_rule(registry: SchemaRegistry) -> None:
    payload: dict[str, JsonValue] = {
        "source_field": "gpu_seconds",
        "native_unit": "second",
        "unit_amount": "0.00000001",
        "units_per_rate": "0.00000001",
        "cost_kind": "RESOURCE_ALLOCATION",
        "allocation_rule_ref": IDENTIFIER,
    }
    registry.validate("PricingRate", payload)
    assert PricingRate.model_validate(payload).units_per_rate == "0.00000001"
    with pytest.raises(ValueError):
        registry.validate("PricingRate", cast(JsonValue, payload | {"allocation_rule_ref": None}))


def test_unknown_call_retains_reservation_and_original_identity(registry: SchemaRegistry) -> None:
    registry.validate("ModelCallView", model_call())


@pytest.mark.parametrize(
    "change",
    [
        {"actual_amount": "0"},
        {"usage_state": "Reconciled", "actual_amount": "20"},
        {"send_state": "Sent", "sent_at": None},
        {"reservations": []},
        {"trace_id": "SIMULATED-trace"},
        {"credential_value": "invalid-public-field"},
    ],
)
def test_model_call_rejects_missing_truth_or_public_secret_field(
    registry: SchemaRegistry, change: dict[str, JsonValue]
) -> None:
    with pytest.raises(ValueError):
        registry.validate("ModelCallView", model_call() | change)


def test_reconciled_cost_can_exceed_original_reservation(registry: SchemaRegistry) -> None:
    change: dict[str, JsonValue] = {
        "send_state": "Sent",
        "sent_at": START,
        "usage_state": "Reconciled",
        "actual_amount": "21.00000000",
        "cost_source_ref": "SIMULATED/bill/1",
        "reconciliation_ref": IDENTIFIER,
        "native_usage": [usage()],
        "raw_usage_ref": "SIMULATED/usage/original/1",
    }
    registry.validate("ModelCallView", model_call() | change)


@pytest.mark.parametrize("field", ["department_id", "responsible_employee_id", "cost_center_id"])
def test_service_attribution_requires_responsible_organization(
    registry: SchemaRegistry, field: str
) -> None:
    payload = attribution() | {
        "initiator_type": "SERVICE",
        "initiator_employee_id": None,
        "service_principal_id": IDENTIFIER,
        "department_id": IDENTIFIER,
        "responsible_employee_id": IDENTIFIER,
        "cost_center_id": IDENTIFIER,
    }
    registry.validate("ModelCallAttribution", payload)
    with pytest.raises(ValueError):
        registry.validate("ModelCallAttribution", payload | {field: None})


def test_active_budget_preserves_spent_amount_above_limit(registry: SchemaRegistry) -> None:
    payload = metadata() | {
        "scope_id": IDENTIFIER,
        "parent_scope_id": None,
        "scope_kind": "COST_CENTER",
        "subject_ref": IDENTIFIER,
        "currency": "CNY",
        "limit_amount": "2000.00000000",
        "confirmed_amount": "2001.00000000",
        "reserved_amount": "20.00000000",
        "state": "Active",
        "valid_from": START,
        "valid_until": END,
        "approval_ref": IDENTIFIER,
        "approved_by": IDENTIFIER,
        "approved_at": START,
        "latest_adjustment_ref": IDENTIFIER,
    }
    registry.validate("BudgetScopeView", payload)
    with pytest.raises(ValueError):
        registry.validate("BudgetScopeView", payload | {"approval_ref": None})
