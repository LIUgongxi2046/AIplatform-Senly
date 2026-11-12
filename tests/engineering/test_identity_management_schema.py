import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from referencing.exceptions import Unresolvable
from senly.contracts.core_models import MembershipView, SessionScopeSelectionInput
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
IDENTIFIER = str(uuid5(NAMESPACE_URL, "SIMULATED/identity-management"))
TIME = "2026-11-11T00:00:00Z"


@pytest.fixture(scope="module")
def registry() -> SchemaRegistry:
    schemas = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("identity", "shared", "core", "governance", "capabilities")
    ]
    return SchemaRegistry(schemas[0], dependencies=schemas[1:])


def test_fr14_identity_management_operations_are_published(contract_bundle: ContractBundle) -> None:
    verify_publication(
        contract_bundle,
        ROOT,
        {
            "listOrganizations",
            "getOrganization",
            "createOrganization",
            "verifyOrganization",
            "listIdentityMappings",
            "getIdentityMapping",
            "correctIdentityMapping",
            "listAuthorizationRoles",
            "createAuthorizationRole",
            "approveAuthorizationRole",
            "listServiceIdentities",
            "createServiceIdentity",
            "delegateServiceIdentity",
            "listWorkspaces",
            "createWorkspace",
            "updateWorkspace",
            "createResourceAuthorization",
            "approveResourceAuthorization",
            "verifyResourceAuthorization",
            "enableResourceAuthorization",
            "revokeResourceAuthorization",
            "listCredentialReferences",
            "rotateCredentialReference",
            "verifyCredentialReference",
            "recoverCredentialReference",
            "revokeCredentialReference",
        },
        set(),
    )


def authorization_request(
    subject: str = "EMPLOYEE", resource: str = "KNOWLEDGE"
) -> dict[str, JsonValue]:
    return {
        "boundary": {
            "subject_kind": subject,
            "subject_id": IDENTIFIER,
            "resource_kind": resource,
            "resource_id": IDENTIFIER,
            "resource_revision": "1",
            "actions": ["read", "export"],
            "scope_ref": IDENTIFIER,
            "purpose": "SIMULATED身份协议检查",
            "valid_from": TIME,
            "expires_at": "2026-11-12T00:00:00Z",
            "source_permission_ref": None,
        },
        "approver_id": IDENTIFIER,
        "policy_ref": IDENTIFIER,
        "separation_policy_ref": IDENTIFIER,
        "replaces_grant_id": None,
        "reason": "SIMULATED当前岗位申请",
    }


@pytest.mark.parametrize(
    "subject", ["EMPLOYEE", "SERVICE", "APPLICATION", "TEAM", "ROLE", "EXTERNAL"]
)
@pytest.mark.parametrize(
    "resource",
    [
        "APPLICATION",
        "MODEL",
        "TOOL",
        "WORKFLOW",
        "SKILL",
        "KNOWLEDGE",
        "FILE",
        "DATA_PRODUCT",
        "BUSINESS_OBJECT",
        "RUN",
        "EVIDENCE",
        "SCHEDULE",
        "MEMORY",
        "ARTIFACT",
        "USAGE",
        "DEVICE",
        "CREDENTIAL",
        "WORKSPACE",
        "ORGANIZATION",
        "API",
    ],
)
def test_general_resource_authorization_preserves_complete_boundary(
    subject: str, resource: str, registry: SchemaRegistry
) -> None:
    registry.validate("ResourceAuthorizationInput", authorization_request(subject, resource))


@pytest.mark.parametrize(
    "field", ["requested_by", "status", "effective", "decision_ref", "policy_version"]
)
def test_authorization_request_cannot_supply_authoritative_result(
    field: str, registry: SchemaRegistry
) -> None:
    request = authorization_request()
    registry.validate("ResourceAuthorizationInput", request)
    request[field] = "SIMULATED"
    with pytest.raises(ValueError):
        registry.validate("ResourceAuthorizationInput", request)


@pytest.mark.parametrize(
    "field",
    [
        "principal_id",
        "identity_provider_id",
        "external_subject",
        "employee_id",
        "authentication_version",
        "policy_version",
    ],
)
def test_mapping_patch_preserves_original_identity(field: str, registry: SchemaRegistry) -> None:
    with pytest.raises(ValueError):
        registry.validate("IdentityMappingPatchInput", {field: IDENTIFIER})


@pytest.mark.parametrize("state", ["Pending", "Unknown"])
def test_unconfirmed_effect_receipt_preserves_unknown_delivery(
    state: str, registry: SchemaRegistry
) -> None:
    receipt: dict[str, JsonValue] = {
        "consumer_ref": "SIMULATED/consumer",
        "policy_version": "2",
        "state": state,
        "enforced_at": None,
        "verification_ref": None,
        "audit_event_id": IDENTIFIER,
        "error": None,
    }
    registry.validate("AuthorizationEffectReceipt", receipt)
    receipt["enforced_at"] = TIME
    with pytest.raises(ValueError):
        registry.validate("AuthorizationEffectReceipt", receipt)


def test_applied_effect_requires_actual_verification(registry: SchemaRegistry) -> None:
    receipt: dict[str, JsonValue] = {
        "consumer_ref": "SIMULATED/consumer",
        "policy_version": "2",
        "state": "Applied",
        "enforced_at": TIME,
        "verification_ref": IDENTIFIER,
        "audit_event_id": IDENTIFIER,
        "error": None,
    }
    registry.validate("AuthorizationEffectReceipt", receipt)
    receipt["verification_ref"] = None
    with pytest.raises(ValueError):
        registry.validate("AuthorizationEffectReceipt", receipt)


@pytest.mark.parametrize("field", ["value", "secret", "token", "client_secret", "encrypted_value"])
def test_credential_reference_rejects_secret_content(field: str, registry: SchemaRegistry) -> None:
    definition: dict[str, JsonValue] = {
        "credential_ref": IDENTIFIER,
        "name": "SIMULATED凭证引用",
        "provider_ref": IDENTIFIER,
        "consumer_ids": [IDENTIFIER],
        "owner_id": IDENTIFIER,
        "purpose": "SIMULATED协议检查",
        "scope_ref": IDENTIFIER,
        "valid_from": TIME,
        "valid_until": "2026-11-12T00:00:00Z",
        "rotation_policy_ref": IDENTIFIER,
        "retention_policy_ref": IDENTIFIER,
    }
    registry.validate("CredentialReferenceDefinition", definition)
    definition[field] = "SIMULATED禁止字段"
    with pytest.raises(ValueError):
        registry.validate("CredentialReferenceDefinition", definition)


def test_legacy_membership_serialization_preserves_unknown_fields(registry: SchemaRegistry) -> None:
    membership = MembershipView.model_validate(
        {"organization_id": IDENTIFIER, "valid_from": TIME, "valid_until": None}
    )
    registry.validate_reference(
        "urn:senly:lld:core:1.0.0#/$defs/MembershipView", membership.model_dump(mode="json")
    )
    assert membership.membership_id is None
    assert membership.position_id is None
    assert membership.role_ids is None


def test_scope_selection_records_versions_and_rejects_client_authority(
    registry: SchemaRegistry,
) -> None:
    selection: dict[str, JsonValue] = {
        "environment_id": IDENTIFIER,
        "organization_id": IDENTIFIER,
        "membership_id": IDENTIFIER,
        "position_id": IDENTIFIER,
        "purpose": "SIMULATED组织与岗位选择",
        "policy_version": "2",
        "expected_scope_version": None,
    }
    reference = "urn:senly:lld:core:1.0.0#/$defs/SessionScopeSelectionInput"
    registry.validate_reference(reference, selection)
    selection["expected_scope_version"] = "1"
    registry.validate_reference(reference, selection)
    assert SessionScopeSelectionInput.model_validate(selection).expected_scope_version == "1"
    selection["principal_id"] = IDENTIFIER
    with pytest.raises(ValueError):
        registry.validate_reference(reference, selection)


def test_session_scope_normal_entry_is_published(contract_bundle: ContractBundle) -> None:
    verify_publication(contract_bundle, ROOT, {"getSession", "selectSessionScope"}, set())
    document = json.loads((ROOT / "services/platform/openapi/core.openapi.json").read_text())
    operation = document["paths"]["/api/v1/session/scope"]["post"]
    assert operation["security"] == [{"session": []}]
    assert operation["x-permission"] == "session.select_scope"
    required_headers = {item["name"] for item in operation["parameters"] if item.get("required")}
    assert {"Origin", "X-CSRF-Token"} <= required_headers


def test_identity_history_and_exports_reuse_governed_schemas() -> None:
    document = (ROOT / "services/platform/openapi/identity.resources.json").read_text()
    api = ResourceApi.model_validate_json(document)
    assert len(api.resources) == 7
    for resource in api.resources:
        assert resource.reads[0].output_schema == "urn:senly:lld:governance:1.0.0#/$defs/AuditPage"
        for command in (*resource.commands, *resource.collection_commands):
            if command.name == "export":
                assert command.output_schema == (
                    "urn:senly:lld:governance:1.0.0#/$defs/GovernanceExportResult"
                )


def test_directory_exports_bind_filters_and_current_session_scope(registry: SchemaRegistry) -> None:
    request: dict[str, JsonValue] = {
        "filters": {"employment_state": "Active", "organization_id": IDENTIFIER},
        "selected_ids": [],
        "purpose": "SIMULATED当前组织导出",
        "expected_scope_version": "2",
    }
    registry.validate("IdentityDirectoryExportInput", request)
    request["expected_scope_version"] = None
    with pytest.raises(ValueError):
        registry.validate("IdentityDirectoryExportInput", request)


def test_directory_exports_use_normal_collection_routes() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/identity.resources.json").read_text()
    )
    specification = api.to_openapi()
    resources = [resource for resource in api.resources if resource.collection_commands]
    assert {resource.name for resource in resources} == {
        "organizations",
        "identity-mappings",
        "workspaces",
        "credential-references",
    }
    for resource in resources:
        operation = specification["paths"][f"/api/v1/{resource.name}/export"]["post"]
        assert operation["responses"]["202"]
        assert operation["x-required-readback"] == "list" + resource.plural
        assert operation["x-csrf-required-for-session"] is True
        assert {entry["$ref"] for entry in operation["parameters"]} == {
            "#/components/parameters/IdempotencyKey",
            "#/components/parameters/CsrfToken",
            "#/components/parameters/Origin",
        }


def test_separation_policy_preserves_approved_compatibility_and_independent_acceptance(
    registry: SchemaRegistry,
) -> None:
    rule: dict[str, JsonValue] = {
        "rule_id": IDENTIFIER,
        "decision_domain": "GENERAL",
        "initiator_action": "application.edit",
        "decision_action": "application.publish",
        "role_ids": [],
        "scope_ref": IDENTIFIER,
        "require_distinct_principals": True,
        "approved_compatibility_ref": None,
        "evidence_refs": ["SIMULATED批准职责依据"],
    }
    registry.validate("SeparationRule", rule)
    rule["require_distinct_principals"] = False
    with pytest.raises(ValueError):
        registry.validate("SeparationRule", rule)
    rule["approved_compatibility_ref"] = IDENTIFIER
    registry.validate("SeparationRule", rule)
    rule["decision_domain"] = "INDEPENDENT_ACCEPTANCE"
    with pytest.raises(ValueError):
        registry.validate("SeparationRule", rule)
    rule["require_distinct_principals"] = True
    rule["approved_compatibility_ref"] = None
    registry.validate("SeparationRule", rule)


def test_role_publication_requires_precise_policy_content_schema() -> None:
    schemas = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("identity", "shared", "core", "governance", "capabilities")
    ]
    del schemas[0]["$defs"]["IdentityPolicyVersionContent"]
    scoped = SchemaRegistry(schemas[0], dependencies=schemas[1:])
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/identity.resources.json").read_text()
    )
    with pytest.raises(Unresolvable):
        api.verify_schemas(scoped)
