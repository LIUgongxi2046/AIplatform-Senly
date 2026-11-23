import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import JsonValue, ValidationError
from senly.contracts.identity_models import (
    CredentialReferencePage,
    IdentityDirectoryExportResult,
    IdentityMappingPage,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi, ResourceCollectionRead

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "missing", ["lookup_operation_id", "lookup_permission", "lookup_query_parameter"]
)
def test_identity_export_lookup_requires_complete_public_metadata(missing: str) -> None:
    definition = {
        "name": "export",
        "operation_id": "readIdentityMappingExport",
        "permission": "identity_mapping.export",
        "output_schema": "urn:senly:lld:governance:1.0.0#/$defs/GovernanceExportResult",
        "lookup_operation_id": "readIdentityMappingExportRequest",
        "lookup_permission": "identity_mapping.export",
        "lookup_query_parameter": {
            "name": "request_key",
            "schema_ref": "urn:senly:lld:identity:1.0.0#/$defs/IdentityExportRequestKey",
            "required": True,
        },
    }
    definition.pop(missing)
    with pytest.raises(ValidationError, match="集合原请求查询"):
        ResourceCollectionRead.model_validate(definition)


def test_identity_export_has_fixed_scope_and_closed_content() -> None:
    documents: list[dict[str, Any]] = []
    for path in (ROOT / "design/lld").glob("*.schema.json"):
        document = json.loads(path.read_text())
        if "$id" in document:
            documents.append(document)
    identity = next(
        document for document in documents if document["$id"] == "urn:senly:lld:identity:1.0.0"
    )
    registry = SchemaRegistry(
        identity, [document for document in documents if document is not identity]
    )
    registry.require_definitions(["IdentityDirectoryExportResult"])
    prior_page: dict[str, JsonValue] = {
        "items": [],
        "next_cursor": None,
        "as_of": "2026-11-17T00:00:00Z",
    }
    for page_model in (IdentityMappingPage, CredentialReferencePage):
        registry.validate(
            page_model.__name__, page_model.model_validate(prior_page).model_dump(mode="json")
        )
        for count in (None, "0", "101"):
            registry.validate(page_model.__name__, {**prior_page, "total_count": count})
        for count in (0, "-1", "01"):
            with pytest.raises(ValueError):
                registry.validate(page_model.__name__, {**prior_page, "total_count": count})
    identifier = "00000000-0000-4000-8000-000000000001"
    payload: dict[str, JsonValue] = {
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "export_id": identifier,
        "snapshot_id": identifier,
        "run_id": identifier,
        "step_id": identifier,
        "job_id": identifier,
        "scope_version": "1",
        "policy_version": "1",
        "resource_kind": "organizations",
        "filters": {},
        "selected_ids": [],
        "purpose": "SIMULATED目录Schema检查",
        "as_of": "2026-11-17T00:00:00Z",
        "generated_at": "2026-11-17T00:00:01Z",
        "items": [],
    }
    registry.validate("IdentityDirectoryExportResult", payload)
    document: dict[str, JsonValue] = {
        "environment_id": identifier,
        "organization_id": identifier,
        "resource_id": identifier,
        "version": "1",
        "created_by": identifier,
        "created_at": "2026-11-17T00:00:00Z",
        "updated_at": "2026-11-17T00:00:00Z",
        "definition": {
            "name": "SIMULATED组织",
            "code": "SIMULATED-ORG",
            "kind": "GROUP",
            "parent_organization_id": None,
            "legal_entity_id": None,
            "region_ref": None,
            "owner_id": identifier,
            "source": {
                "source_system_id": identifier,
                "external_id": "SIMULATED-ORG",
                "source_version": "1",
                "source_record_ref": "SIMULATED-source",
            },
        },
        "status": "Pending",
        "verification_ref": None,
    }
    populated: dict[str, JsonValue] = {
        **payload,
        "items": [{"resource_id": identifier, "version": "1", "document": document}],
    }
    registry.validate("IdentityDirectoryExportResult", populated)
    assert IdentityDirectoryExportResult.model_validate(populated).items[0].version == "1"
    invalid_payloads: tuple[dict[str, JsonValue], ...] = (
        {**payload, "resource_kind": "unknown"},
        {**payload, "scope_version": "0"},
        {**payload, "run_id": None},
        {**payload, "secret_value": "SIMULATED禁止字段"},
        {**populated, "resource_kind": "workspaces"},
        {
            **payload,
            "items": [
                {
                    "resource_id": identifier,
                    "version": "1",
                    "document": {"secret_value": "SIMULATED禁止字段"},
                }
            ],
        },
    )
    for invalid in invalid_payloads:
        with pytest.raises(ValueError):
            registry.validate("IdentityDirectoryExportResult", invalid)
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/identity.resources.json").read_text()
    )
    api.verify_schemas(registry)
    paths = api.to_openapi()["paths"]
    for resource in ("organizations", "identity-mappings", "workspaces", "credential-references"):
        assert paths[f"/api/v1/{resource}/export/{{id}}"]["get"]["responses"]["200"]
        content = paths[f"/api/v1/{resource}/export/{{id}}/content"]["get"]
        assert content["responses"]["200"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("#/$defs/IdentityDirectoryExportResult")
        lookup = paths[f"/api/v1/{resource}/export"]["get"]
        assert lookup["operationId"].endswith("ExportRequest")
        assert lookup["parameters"] == [
            {
                "name": "request_key",
                "in": "query",
                "required": True,
                "schema": {"$ref": "urn:senly:lld:identity:1.0.0#/$defs/IdentityExportRequestKey"},
            },
        ]
        assert lookup["x-permission"] == content["x-permission"]
        assert lookup["responses"]["200"]["content"]["application/json"]["schema"] == {
            "$ref": "urn:senly:lld:governance:1.0.0#/$defs/GovernanceExportResult"
        }
