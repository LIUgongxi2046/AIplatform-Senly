import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue
from senly.contracts.data_models import (
    DataProductView,
    DataResourceMetadata,
    ObjectView,
    RuleView,
    SourceConnectionView,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_quality_rules_and_consumers_preserve_current_source_requirements() -> None:
    definitions = json.loads((ROOT / "design/lld/data.schema.json").read_text())["$defs"]
    assert {"PROJECT", "TOOL", "MEMORY", "CACHE", "EXPORT", "BACKUP"} <= set(
        definitions["DataConsumerKind"]["enum"]
    )
    rule = definitions["DataQualityRule"]
    assert {
        "rule_id",
        "revision",
        "scope_ref",
        "expression_ref",
        "threshold_source",
        "severity",
        "owner_id",
        "action",
        "evidence_ref",
    } == set(rule["required"])
    assert rule["additionalProperties"] is False
    policy = definitions["DataQualityPolicy"]
    assert "quality_rules" in policy["required"]
    assert policy["properties"]["quality_rules"]["items"] == {"$ref": "#/$defs/DataQualityRule"}


def test_ac_c02_data_inputs_keep_results_and_trusted_identity_separate() -> None:
    schema = json.loads((ROOT / "design/lld/data.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    managed = {
        "environment_id",
        "organization_id",
        "created_by",
        "published_by",
        "published_at",
        "status",
        "quality_state",
        "counts",
        "counts_reconciled",
        "watermark",
        "active_publication",
        "consumer_set",
        "execute_business_actions",
    }
    for resource in ("SourceConnection", "DataProduct", "Object", "Rule"):
        for operation in ("Create", "Patch"):
            name = resource + operation + "Input"
            definition = schema["$defs"][name]
            assert definition["additionalProperties"] is False
            assert definition["required"] == ["definition"]
            assert set(definition["properties"]) == {"definition"}
            with pytest.raises(ValueError, match=name):
                registry.validate(name, {})
        view = schema["$defs"][resource + "View"]
        assert view["unevaluatedProperties"] is False
        assert view["allOf"] == [{"$ref": "#/$defs/DataResourceMetadata"}]
    for name in ("DataSyncInput", "DataValidateInput", "DataPublishInput", "DataDisableInput"):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    source = schema["$defs"]["SourceConnectionDefinition"]
    assert {"credential_ref", "read_scope_ref", "license_ref", "order_policy_ref"} <= set(
        source["required"]
    )
    assert not {"password", "token", "cookie", "connection_string"} & set(source["properties"])


def test_ac_c02_data_definitions_preserve_semantics_and_versioned_dependencies() -> None:
    definitions = json.loads((ROOT / "design/lld/data.schema.json").read_text())["$defs"]
    assert definitions["ObjectDefinition"]["oneOf"] == [
        {"$ref": "#/$defs/" + name}
        for name in (
            "ObjectTypeDefinition",
            "RelationTypeDefinition",
            "MetricDefinition",
            "IdentityMappingDefinition",
        )
    ]
    assert definitions["RuleDefinition"]["oneOf"] == [
        {"$ref": "#/$defs/ComputationRuleDefinition"},
        {"$ref": "#/$defs/ActionDefinition"},
    ]
    assert {
        "formula_ref",
        "unit_mapping_binding",
        "returns_policy_ref",
        "tax_policy_ref",
        "channel_mapping_ref",
        "time_boundary_ref",
        "timezone",
        "late_data_policy_ref",
        "recompute_policy_ref",
    } <= set(definitions["MetricDefinition"]["required"])
    assert {
        "allowed_subject_policy_ref",
        "current_state_schema_ref",
        "parameter_schema_ref",
        "precondition_ref",
        "approval_policy_ref",
        "idempotency_policy_ref",
        "business_key_schema_ref",
        "tool_binding",
        "completion_evidence_schema_ref",
    } <= set(definitions["ActionDefinition"]["required"])
    for name in (
        "DataSyncCheckpoint",
        "DataLineageRecord",
        "DataSyncResult",
        "DataValidationResult",
        "BusinessObjectRecord",
        "BusinessRelationRecord",
        "RuleComputationResult",
        "DataConsumer",
    ):
        assert {"environment_id", "organization_id"} <= set(definitions[name]["required"])
        assert definitions[name]["additionalProperties"] is False
    assert definitions["DataDefinitionBinding"]["required"] == ["resource_id", "revision"]
    assert definitions["DataSyncResult"]["properties"]["execute_business_actions"] == {
        "const": False
    }


def test_ac_c02_data_resource_metadata_preserves_history_and_async_readback() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/data.resources.json").read_text()
    )
    specification = api.to_openapi()
    assert sum(len(resource.operation_ids()) for resource in api.resources) == 33
    for resource in api.resources:
        assert [parameter.name for parameter in resource.detail_query_parameters] == ["revision"]
        for command in resource.commands:
            assert command.success_status == 202
            assert command.output_schema == resource.view_schema
            operation = specification["paths"][
                "/api/v1/" + resource.name + "/{id}/" + command.name
            ]["post"]
            readback = (
                "getRuleValidationResult" if (resource.name, command.name) == ("rules", "validate")
                else "get" + resource.singular
            )
            assert operation["x-required-readback"] == readback
            assert operation["x-permission"] == resource.permission_prefix + "." + command.name
    result = specification["paths"]["/api/v1/rules/{id}/validations/{operation_id}"]["get"]
    assert result["operationId"] == "getRuleValidationResult"
    assert result["x-permission"] == "business_rule.read"


def test_ac_c02_data_views_keep_all_metadata_and_reject_unknown_fields() -> None:
    schema = json.loads((ROOT / "design/lld/data.schema.json").read_text())
    common = schema["$defs"]["DataResourceMetadata"]
    assert set(DataResourceMetadata.model_fields) == set(common["properties"])
    for model in (SourceConnectionView, DataProductView, ObjectView, RuleView):
        assert model.model_config.get("extra") == "forbid"
        assert set(model.model_fields) == set(common["properties"]) | {"definition"}
        assert {name for name, field in model.model_fields.items() if field.is_required()} == set(
            common["required"]
        ) | {"definition"}
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    assert schema["$defs"]["DataOptionalCount"]["pattern"] == shared["$defs"]["Sequence"]["pattern"]


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("SourceConnectionDefinition", {"source_kind": "REST_API", "api_id": None}),
        ("SourceConnectionDefinition", {"source_kind": "DATABASE_API", "api_id": None}),
        ("SourceConnectionDefinition", {"source_kind": "FILE", "file_source_ref": None}),
        ("SourceConnectionDefinition", {"source_kind": "EVENT", "event_subscription_ref": None}),
        ("ObjectTypeDefinition", {"origin_kind": "SOURCE", "source_ids": []}),
        ("ObjectTypeDefinition", {"origin_kind": "SOURCE", "identity_mapping_bindings": []}),
        ("DataResourceMetadata", {"status": "Published", "active_publication": None}),
        ("DataResourceMetadata", {"status": "Restricted", "restriction_ref": None}),
        ("DataSyncInput", {"mode": "INCREMENTAL", "cursor_ref": None}),
        ("DataSyncInput", {"mode": "REPLAY", "cursor_ref": None}),
        ("DataSyncInput", {"mode": "BACKFILL", "range_ref": None}),
        ("DataSyncInput", {"mode": "BACKFILL", "backfill_approval_ref": None}),
        ("DataCheckResult", {"state": "Passed", "checked_at": None}),
        ("DataCheckResult", {"state": "Passed", "evidence_refs": []}),
        ("DataCheckResult", {"state": "Failed", "error": None}),
        ("DataCheckResult", {"state": "NOT_APPLICABLE", "not_applicable_reason": None}),
        ("DataValidationResult", {"state": "Passed", "checks": []}),
        (
            "DataValidationResult",
            {"state": "Passed", "checks": [{"required": True, "state": "NOT_RUN"}]},
        ),
        (
            "DataValidationResult",
            {"state": "Passed", "checks": [{"required": False, "state": "Passed"}]},
        ),
        ("DataValidationResult", {"state": "Passed", "impact_snapshot_ref": None}),
        ("DataValidationResult", {"state": "Failed", "error": None}),
        ("DataSyncResult", {"status": "Succeeded", "counts": None}),
        ("DataSyncResult", {"status": "Succeeded", "counts_reconciled": False}),
        ("DataSyncResult", {"status": "Succeeded", "quality_state": "Unknown"}),
        ("DataSyncResult", {"status": "Succeeded", "cursor_ref": None}),
        ("DataSyncResult", {"status": "Succeeded", "watermark": None}),
        ("DataSyncResult", {"status": "Succeeded", "lineage_ref": None}),
        ("DataSyncResult", {"status": "Partial", "affected_scope_ref": None}),
        ("DataSyncResult", {"status": "Failed", "error": None}),
        ("DataSyncResult", {"counts": None, "counts_reconciled": True}),
        ("DataSyncResult", {"counts": {"read": None}, "counts_reconciled": True}),
        ("DataSyncResult", {"counts": {"quarantined": "1"}, "rejected_records_ref": None}),
        ("BusinessObjectRecord", {"origin_kind": "SOURCE", "external_id": None}),
        ("BusinessObjectRecord", {"origin_kind": "SOURCE", "source_version": None}),
        ("BusinessObjectRecord", {"deleted": False, "content_ref": None}),
        ("RuleComputationResult", {"state": "Ready", "output_ref": None}),
        ("RuleComputationResult", {"state": "Ready", "computed_at": None}),
        ("RuleComputationResult", {"state": "Invalidated", "invalidation_ref": None}),
        ("RuleComputationResult", {"state": "Failed", "error": None}),
    ],
)
def test_ac_c02_data_conditions_reject_unproven_results(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/data.schema.json").read_text())
    validator = cast(Validator, Draft202012Validator({"allOf": schema["$defs"][name]["allOf"]}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)


@pytest.mark.parametrize("value", ["-0.1", "1.1", "01", "unknown", 0, None])
def test_ac_c02_quality_thresholds_require_decimal_ratios(value: JsonValue) -> None:
    schema = json.loads((ROOT / "design/lld/data.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    for name in ("null_ratio_limit", "duplicate_ratio_limit"):
        with pytest.raises(ValueError, match=name):
            registry.validate_reference(
                schema["$id"] + "#/$defs/DataQualityPolicy/properties/" + name, value
            )
