import json
from pathlib import Path

import pytest
from senly.contracts import native_models
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "design/lld/native.schema.json").read_text())


def test_fleet_resources_publish_without_redeclaring_core_operations(
    contract_bundle: ContractBundle,
) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/fleet.resources.json").read_text()
    )
    assert {resource.name for resource in api.resources} == {
        "devices",
        "desktop-sessions",
        "client-releases",
        "context-grants",
        "execution-leases",
        "device-actions",
    }
    operations = {name for resource in api.resources for name in resource.operation_ids()}
    assert {"createContextGrant", "stopDeviceAction"}.isdisjoint(operations)
    assert all(resource.patch_schema is None for resource in api.resources)
    verify_publication(
        contract_bundle, ROOT, operations | {"createContextGrant", "stopDeviceAction"}, set()
    )


def test_fleet_models_preserve_fields_and_trusted_metadata() -> None:
    for name in (
        "FleetMetadata",
        "EndpointCombination",
        "EndpointCertificationInput",
        "EndpointCertification",
        "EndpointCertificationPage",
        "InstallReceipt",
        "InstallReceiptPage",
        "ClientDeploymentResult",
        "DesktopSessionReviewInput",
        "DeviceEnrollmentInput",
        "FleetRevokeInput",
        "FleetReconcileInput",
        "DeviceView",
        "DesktopSessionCreateInput",
        "DesktopSessionView",
        "ClientReleaseDefinition",
        "ClientDeployInput",
        "ClientReleaseView",
        "ContextGrantView",
        "DeviceActionView",
        "DevicePage",
        "DesktopSessionPage",
        "ClientReleasePage",
        "ContextGrantPage",
        "ExecutionLeasePage",
        "DeviceActionPage",
    ):
        definition = SCHEMA["$defs"][name]
        fields = set(definition["properties"])
        required = set(definition["required"])
        if name in {
            "DeviceView",
            "DesktopSessionView",
            "ClientReleaseView",
            "ContextGrantView",
            "DeviceActionView",
        }:
            fields |= set(SCHEMA["$defs"]["FleetMetadata"]["properties"])
            required |= set(SCHEMA["$defs"]["FleetMetadata"]["required"])
        model = getattr(native_models, name)
        assert set(model.model_fields) == fields
        actual_required = {
            name for name, field in model.model_fields.items() if field.is_required()
        }
        assert actual_required == required


@pytest.mark.parametrize(
    "name",
    [
        "EndpointCertificationInput",
        "DesktopSessionCreateInput",
        "DeviceEnrollmentInput",
        "ClientReleaseDefinition",
        "ClientDeployInput",
        "FleetRevokeInput",
        "FleetReconcileInput",
    ],
)
def test_fleet_requests_exclude_trusted_identity_and_results(name: str) -> None:
    definition = SCHEMA["$defs"][name]
    assert definition["additionalProperties"] is False
    assert (
        not {
            "principal_id",
            "checked_by",
            "created_by",
            "signature_verification_ref",
            "revocation_delivery_state",
            "local_stop_receipt_ref",
        }
        & definition["properties"].keys()
    )
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    registry = SchemaRegistry(SCHEMA, dependencies=[shared, core])
    with pytest.raises(ValueError, match=name):
        registry.validate(name, {})


def test_context_grant_view_reuses_exact_core_request_fields() -> None:
    definition = SCHEMA["$defs"]["ContextGrantView"]
    for name in ("device_session_id", "types", "targets", "purpose", "expires_at"):
        assert definition["properties"][name] == {
            "$ref": "urn:senly:lld:core:1.0.0#/$defs/CreateContextGrantInput/properties/" + name
        }
