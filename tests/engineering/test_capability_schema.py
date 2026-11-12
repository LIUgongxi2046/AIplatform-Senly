import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue
from senly.contracts.capability_models import (
    AccessGrantRequestInput,
    AccessGrantView,
    GrantRecord,
    ModelAccessRequestInput,
    ModelAccessView,
)
from senly.contracts.catalog import ToolDefinition
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_capability_configuration_preserves_tool_identity_and_private_references() -> None:
    schema = json.loads((ROOT / "design/lld/capabilities.schema.json").read_text())
    runtime_tool = ToolDefinition.model_json_schema()["properties"]
    tool = schema["$defs"]["ToolConfiguration"]["properties"]
    assert tool["identifier"]["pattern"] == runtime_tool["tool_id"]["pattern"]
    assert tool["side_effect"]["enum"] == runtime_tool["side_effect"]["enum"]
    for name in ("ToolConfiguration", "ModelConfiguration"):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert "credential_ref" in definition["required"]
        assert not {
            "api_key",
            "access_token",
            "cookie",
            "password",
            "command",
            "endpoint_url",
        } & set(definition["properties"])
    model = schema["$defs"]["ModelConfiguration"]
    assert {
        "model_version",
        "region",
        "usage_schema_ref",
        "usage_mapping_ref",
        "pricing_version",
        "native_unit",
        "input_limits_ref",
        "output_limits_ref",
    } <= set(model["required"])


def test_ac_c02_capability_inputs_exclude_verification_and_authorization_results() -> None:
    schema = json.loads((ROOT / "design/lld/capabilities.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    managed = {
        "environment_id",
        "organization_id",
        "created_by",
        "requested_by",
        "decided_by",
        "effective",
        "status",
        "verification_state",
        "verification_ref",
        "active_configuration",
        "exit_plan",
    }
    for name in (
        "ToolCreateInput",
        "ToolPatchInput",
        "ModelCreateInput",
        "ModelPatchInput",
        "GrantRequestDefinition",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    for name in ("ToolPatchInput", "ModelPatchInput"):
        with pytest.raises(ValueError, match=name):
            registry.validate(name, {})
    with pytest.raises(ValueError, match="AccessGrantRequestInput"):
        registry.validate_reference(
            schema["$id"] + "#/$defs/AccessGrantRequestInput/properties/resource_kind", "MODEL"
        )
    with pytest.raises(ValueError, match="ModelAccessRequestInput"):
        registry.validate_reference(
            schema["$id"] + "#/$defs/ModelAccessRequestInput/properties/resource_kind", "API"
        )
    common = schema["$defs"]["GrantRequestDefinition"]
    for name in ("AccessGrantRequestInput", "ModelAccessRequestInput"):
        assert set(schema["$defs"][name]["required"]) == set(common["required"])
    record = schema["$defs"]["GrantRecord"]
    for name in ("AccessGrantView", "ModelAccessView"):
        view = schema["$defs"][name]
        assert set(view["required"]) == set(record["required"])
        for field in record["properties"]:
            if field != "definition":
                assert view["properties"][field] == {
                    "$ref": "#/$defs/GrantRecord/properties/" + field
                }
        assert view["allOf"] == record["allOf"]
    for model in (
        GrantRecord,
        AccessGrantView,
        ModelAccessView,
        AccessGrantRequestInput,
        ModelAccessRequestInput,
    ):
        definition = schema["$defs"][model.__name__]
        assert set(model.model_fields) == set(definition["properties"])
        assert {name for name, field in model.model_fields.items() if field.is_required()} == set(
            definition["required"]
        )


def test_ac_c02_capability_access_decisions_and_activation_are_independent() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/capabilities.resources.json").read_text()
    )
    for resource in api.resources:
        commands = {command.name: command for command in resource.commands}
        assert commands["verify"].success_status == 202
        assert commands["enable"].success_status == 200
        assert commands["approve"].input_schema.endswith("#/$defs/GrantDecisionInput")
        assert commands["revoke"].input_schema.endswith("#/$defs/GrantStateInput")
        assert commands["approve"].permission != commands["enable"].permission
        if resource.name in {"access-grants", "model-access"}:
            assert resource.patch_schema is None
        else:
            assert [parameter.name for parameter in resource.detail_query_parameters] == [
                "revision"
            ]
    model = next(resource for resource in api.resources if resource.name == "models")
    disable = next(command for command in model.commands if command.name == "disable")
    assert disable.input_schema.endswith("#/$defs/ModelDisableInput")


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("ToolConfiguration", {"protocol": "REST", "api_id": None}),
        ("ToolConfiguration", {"protocol": "MCP", "mcp_service_ref": None}),
        ("ToolConfiguration", {"side_effect": "EXTERNAL_WRITE", "idempotency_policy_ref": None}),
        ("ToolConfiguration", {"side_effect": "EXTERNAL_WRITE", "result_query_ref": None}),
        ("ToolConfiguration", {"side_effect": "EXTERNAL_WRITE", "business_key_schema_ref": None}),
        ("ToolConfiguration", {"side_effect": "EXTERNAL_WRITE", "approval_policy_ref": None}),
        ("ToolView", {"status": "Enabled", "active_configuration": None}),
        ("ToolView", {"status": "Verified", "verification_state": "NOT_RUN"}),
        ("ModelView", {"status": "Retiring", "exit_plan": None}),
        ("ModelView", {"verification_state": "Passed", "verification_ref": None}),
        ("ModelDisableInput", {"mode": "NORMAL_EXIT", "effective_at": None}),
        ("ModelDisableInput", {"mode": "NORMAL_EXIT", "existing_run_set_ref": None}),
        ("ModelDisableInput", {"mode": "NORMAL_EXIT", "continuation_policy_ref": None}),
        ("GrantRequestDefinition", {"resource_kind": "MODEL", "budget_scope_id": None}),
        ("GrantRecord", {"effective": True, "status": "Pending"}),
        ("GrantRecord", {"effective": True, "status": "Expired"}),
        ("GrantRecord", {"effective": True, "enforcement_state": "DISABLED"}),
        ("GrantRecord", {"status": "Approved", "decided_by": None}),
        ("GrantRecord", {"status": "Approved", "approved_expires_at": None}),
        ("GrantRecord", {"status": "Revoked", "revocation_ref": None}),
        ("GrantRecord", {"status": "Superseded", "superseded_by": None}),
        ("GrantDecisionInput", {"decision": "APPROVE", "scope_ref": None}),
        ("GrantDecisionInput", {"decision": "APPROVE", "expires_at": None}),
        ("CapabilityVerificationResult", {"status": "Passed", "checks": []}),
        (
            "CapabilityVerificationResult",
            {"status": "Passed", "checks": [{"required": True, "status": "NOT_RUN"}]},
        ),
        (
            "CapabilityVerificationResult",
            {"resource_kind": "MODEL", "status": "Passed", "call_ids": []},
        ),
        ("CapabilityVerificationResult", {"status": "Failed", "error": None}),
        ("CapabilityVerificationCheck", {"status": "Passed", "evidence_refs": []}),
        ("CapabilityVerificationCheck", {"status": "NOT_APPLICABLE", "reason_ref": None}),
        ("McpCapabilityDescriptor", {"kind": "RESOURCE", "resource_uri": None}),
        ("McpCapabilityDescriptor", {"kind": "TOOL", "input_schema_ref": None}),
    ],
)
def test_ac_c02_capability_conditions_reject_unproven_access_and_execution(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/capabilities.schema.json").read_text())
    validator = cast(Validator, Draft202012Validator({"allOf": schema["$defs"][name]["allOf"]}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)


def test_ac_c02_mcp_discovery_conditions_preserve_optional_remote_metadata() -> None:
    schema = json.loads((ROOT / "design/lld/capabilities.schema.json").read_text())
    conditions = schema["$defs"]["McpCapabilityDescriptor"]["allOf"]
    validator = cast(Validator, Draft202012Validator({"allOf": conditions}))
    validator.validate({"kind": "TOOL", "registration_ref": None, "output_schema_ref": None})
    validator.validate(
        {"kind": "PROMPT", "registration_ref": None, "input_schema_ref": None, "content_ref": None}
    )
    registered_tool = next(
        condition
        for condition in conditions
        if condition["if"]["properties"].get("kind") == {"const": "TOOL"}
        and "registration_ref" in condition["if"]["properties"]
    )
    assert registered_tool["then"]["properties"]["output_schema_ref"] == {"type": "string"}
