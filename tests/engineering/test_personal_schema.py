import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue, ValidationError
from referencing.exceptions import Unresolvable
from senly.contracts.personal_models import (
    MemoryDataView,
    MemoryDeletedView,
    MemoryRestrictedView,
    NotificationDeletedView,
    NotificationMessageView,
    NotificationSettingsView,
    ScheduleDataView,
    ScheduleDeletedView,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi, ResourceRead

ROOT = Path(__file__).resolve().parents[2]


def test_notification_export_accepts_filters_and_requires_scope_version() -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    request = {"filters": {"read_state": "UNREAD"}, "purpose": "通知复核",
               "expected_scope_version": "4"}
    registry.validate("NotificationExportInput", request)
    for invalid in (
        {**request, "expected_scope_version": "0"},
        {**request, "filters": {"search": " "}},
        {**request, "filters": {"receiver_id": "00000000-0000-4000-8000-000000000001"}},
    ):
        with pytest.raises(ValueError):
            registry.validate("NotificationExportInput", invalid)
    assert set(schema["$defs"]["NotificationExportContent"]["required"]) >= {
        "export_id", "snapshot_id", "run_id", "step_id", "job_id", "scope_id", "scope_version",
        "as_of", "filters", "items",
    }


def test_delivered_notification_preserves_unknown_send_time() -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    condition = next(
        clause
        for clause in schema["$defs"]["NotificationMessageView"]["allOf"]
        if clause.get("if", {}).get("properties", {}).get("delivery_status")
        == {"const": "Delivered"}
    )
    validator = cast(Validator, Draft202012Validator(condition))
    received = {
        "delivery_status": "Delivered",
        "receipt_ref": "00000000-0000-4000-8000-000000000001",
        "sent_at": None,
        "delivered_at": "2026-11-18T00:00:00Z",
    }
    validator.validate(received)
    for field in ("receipt_ref", "delivered_at"):
        with pytest.raises(SchemaValidationError):
            validator.validate({**received, field: None})


def test_ac_c02_notification_source_preserves_original_resource_and_version() -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    message = schema["$defs"]["NotificationMessageView"]
    assert {
        "source_kind",
        "source_resource_id",
        "source_version",
        "source_run_id",
        "title",
    } <= set(message["required"])
    assert schema["$defs"]["NotificationSourceKind"]["enum"] == ["RUN", "WAIT", "CASE"]
    required_run = message["allOf"][1]
    validator = cast(Validator, Draft202012Validator(required_run))
    for source_kind in ("RUN", "WAIT"):
        with pytest.raises(SchemaValidationError):
            validator.validate({"source_kind": source_kind, "source_run_id": None})
    validator.validate({"source_kind": "CASE", "source_run_id": None})
    for name, value in (("source_version", "0"), ("source_resource_id", ""), ("title", " ")):
        with pytest.raises(ValueError):
            registry.validate_reference(
                schema["$id"] + "#/$defs/NotificationMessageView/properties/" + name, value
            )


def test_ac_c02_personal_inputs_separate_configuration_from_trusted_results() -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    managed = {
        "environment_id",
        "organization_id",
        "owner_id",
        "created_by",
        "initiator_id",
        "executor_id",
        "activated_by",
        "attribution",
        "active_configuration",
        "confirmation_ref",
        "read_by",
        "read_at",
        "delivery_status",
        "receipt_ref",
        "effective_sharing",
    }
    for name in (
        "ScheduleCreateInput",
        "SchedulePatchInput",
        "ScheduleDefinition",
        "ScheduleResumeInput",
        "MemoryCreateInput",
        "MemoryPatchInput",
        "MemoryDefinition",
        "MemoryConsentInput",
        "NotificationCreateInput",
        "NotificationPatchInput",
        "NotificationAcknowledgeInput",
        "PersonalCommandInput",
        "PersonalDeleteInput",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    for name in ("SchedulePatchInput", "MemoryPatchInput", "NotificationPatchInput"):
        with pytest.raises(ValueError, match=name):
            registry.validate(name, {})
    for name in ("application_id", "manifest_id"):
        assert schema["$defs"]["ScheduleDefinition"]["properties"][name] == {
            "$ref": shared["$id"] + "#/$defs/CreateRunRequest/properties/" + name
        }
    for name in ("NotificationCreateInput", "NotificationPatchInput"):
        with pytest.raises(ValueError, match=name):
            registry.validate_reference(
                schema["$id"] + "#/$defs/" + name + "/properties/kind", "NOTIFICATION"
            )
    with pytest.raises(ValueError, match="MemoryContentStatus"):
        registry.validate("MemoryContentStatus", "Restricted")


def test_ac_c02_personal_definitions_preserve_runtime_and_lifecycle_fields() -> None:
    definitions = json.loads((ROOT / "design/lld/personal.schema.json").read_text())["$defs"]
    assert {
        "starts_at",
        "ends_at",
        "timezone",
        "single_budget",
        "period_budget",
        "maximum_concurrency",
        "maximum_pending_occurrences",
        "overlap_policy",
        "missed_policy",
        "failure_threshold",
        "allow_cloud_continuation",
    } <= set(definitions["ScheduleDefinition"]["required"])
    assert set(definitions["PersonalExecutionBudget"]["required"]) == {
        "max_calls",
        "max_tokens",
        "max_audio_seconds",
        "max_tool_calls",
        "max_runtime_seconds",
        "max_cost",
        "currency",
        "max_child_runs",
        "max_loop_iterations",
    }
    assert definitions["ScheduleTrigger"]["oneOf"] == [
        {"$ref": "#/$defs/" + name}
        for name in ("ScheduleDailyTrigger", "ScheduleWeeklyTrigger", "ScheduleEventTrigger")
    ]
    for name in ("ScheduleDeletedView", "MemoryDeletedView", "NotificationDeletedView"):
        view = definitions[name]
        assert view["unevaluatedProperties"] is False
        assert view["allOf"] == [{"$ref": "#/$defs/PersonalDeletedMetadata"}]
        assert set(view["properties"]) == {"kind"}
    restricted = definitions["MemoryRestrictedView"]
    assert restricted["unevaluatedProperties"] is False
    assert not {"definition", "content", "content_ref"} & set(restricted["properties"])
    assert not {"content", "definition"} & set(
        definitions["PersonalResourceMetadata"]["properties"]
    )
    assert {"source_ref", "policy_ref", "propagation_result_ref"} <= set(
        definitions["PersonalDeletedMetadata"]["required"]
    )
    for name in (
        "PersonalCommandInput",
        "ScheduleResumeInput",
        "MemoryConsentInput",
        "NotificationAcknowledgeInput",
    ):
        assert {"version", "source_ref", "reason"} <= set(definitions[name]["required"])


def test_ac_c02_personal_views_keep_all_fields_and_close_restricted_content() -> None:
    definitions = json.loads((ROOT / "design/lld/personal.schema.json").read_text())["$defs"]
    for model, parent in (
        (ScheduleDataView, "PersonalResourceMetadata"),
        (ScheduleDeletedView, "PersonalDeletedMetadata"),
        (MemoryDataView, "PersonalResourceMetadata"),
        (MemoryRestrictedView, "PersonalResourceMetadata"),
        (MemoryDeletedView, "PersonalDeletedMetadata"),
        (NotificationSettingsView, "PersonalResourceMetadata"),
        (NotificationMessageView, "PersonalResourceMetadata"),
        (NotificationDeletedView, "PersonalDeletedMetadata"),
    ):
        definition = definitions[model.__name__]
        assert model.model_config.get("extra") == "forbid"
        assert set(model.model_fields) == set(definitions[parent]["properties"]) | set(
            definition["properties"]
        )
        assert {name for name, field in model.model_fields.items() if field.is_required()} == set(
            definitions[parent]["required"]
        ) | set(definition["required"])
    assert "definition" not in MemoryRestrictedView.model_fields
    assert not {"definition", "content_ref"} & set(NotificationDeletedView.model_fields)


def test_ac_c02_personal_reads_have_fixed_parent_scope_pagination_and_permission() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/personal.resources.json").read_text()
    )
    specification = api.to_openapi()
    assert sum(len(resource.operation_ids()) for resource in api.resources) == 34
    export = specification["paths"]["/api/v1/notifications/export"]
    assert export["post"]["responses"]["202"]["content"]["application/json"]["schema"] == {
        "$ref": "urn:senly:lld:governance:1.0.0#/$defs/GovernanceExportResult",
    }
    assert export["get"]["operationId"] == "readNotificationExportRequest"
    for suffix, name in (
        ("", "readNotificationExport"), ("/content", "readNotificationExportContent"),
    ):
        action = specification["paths"]["/api/v1/notifications/export/{id}" + suffix]["get"]
        assert action["operationId"] == name
        assert action["x-permission"] == "notification.export"
    assert {read.operation_id for resource in api.resources for read in resource.reads} == {
        "listScheduleOccurrences",
        "listMemoryRevisions",
        "listNotificationReceipts",
        "readNotificationDeliveryAttempt",
    }
    for resource in api.resources:
        assert resource.patch_permission_action == (
            "update_draft" if resource.name == "schedules" else "update"
        )
        assert [parameter.name for parameter in resource.detail_query_parameters] == ["revision"]
        for read in resource.reads:
            read_path = "/api/v1/" + resource.name + "/{id}/" + read.name
            expected_parameters: list[dict[str, JsonValue]] = [
                {"$ref": "#/components/parameters/Id"}
            ]
            if read.item_parameter is not None:
                item = read.item_parameter
                read_path += "/{" + item.name + "}"
                expected_parameters.append(
                    {
                        "name": item.name,
                        "in": "path",
                        "required": True,
                        "schema": {"$ref": item.schema_ref},
                    }
                )
            path = specification["paths"][read_path]
            assert set(path) == {"parameters", "get"}
            assert path["parameters"] == expected_parameters
            operation = path["get"]
            assert operation["operationId"] == read.operation_id
            assert operation["x-permission"] == read.permission
            assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
                "$ref": read.output_schema
            }
            assert {
                parameter["$ref"] for parameter in operation["parameters"] if "$ref" in parameter
            } == (
                {
                    "#/components/parameters/Cursor",
                    "#/components/parameters/Limit",
                }
                if read.paginated
                else set()
            )
            assert "requestBody" not in operation
            assert "x-required-readback" not in operation
        commands = {command.name: command for command in resource.commands}
        assert commands["delete"].success_status == 202
        assert commands["acknowledge"].success_status == 200
        assert commands["pause"].input_schema.endswith("#/$defs/PersonalCommandInput")


def test_ac_c02_resource_reads_reject_collisions_reserved_queries_and_missing_schemas() -> None:
    path = ROOT / "services/platform/openapi/personal.resources.json"
    api = ResourceApi.model_validate_json(path.read_text())
    first = api.resources[0].reads[0]
    with pytest.raises(ValidationError, match="保留参数"):
        ResourceRead.model_validate(
            {
                **first.model_dump(),
                "query_parameters": [{"name": "cursor", "schema_ref": first.output_schema}],
            }
        )
    document = json.loads(path.read_text())
    document["resources"][0]["reads"][0]["name"] = "pause"
    with pytest.raises(ValidationError, match="附属路径重复"):
        ResourceApi.model_validate(document)
    document = json.loads(path.read_text())
    document["resources"][1]["reads"][0]["operation_id"] = first.operation_id
    with pytest.raises(ValidationError, match="operation_id"):
        ResourceApi.model_validate(document)
    document = json.loads(path.read_text())
    document["resources"][0]["reads"][0]["output_schema"] += "Missing"
    broken = ResourceApi.model_validate(document)
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    with pytest.raises(Unresolvable):
        broken.verify_schemas(SchemaRegistry(schema, dependencies=[shared]))


@pytest.mark.parametrize(
    "catalog_name",
    ["cases", "opportunities", "assets", "catalog", "knowledge", "capabilities", "data"],
)
def test_ac_c02_existing_resources_keep_fixed_paths_and_draft_permissions(
    catalog_name: str,
) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / f"services/platform/openapi/{catalog_name}.resources.json").read_text()
    )
    specification = api.to_openapi()
    expected_paths: set[str] = set()
    revision = "urn:senly:lld:shared:1.0.0#/$defs/Version"
    expected_reads = {
        "catalog": {
            "asset-revisions": {
                "content": ("getAssetRevisionContent", "asset_revision.read",
                            "catalog", "AssetRevisionContentView", None, None),
            },
            "applications": {
                "workflow": ("getApplicationWorkflow", "application.read", "catalog",
                             "ApplicationWorkflowView", revision,
                             ("saveApplicationWorkflow", "ApplicationWorkflowInput")),
                "workflow-package": ("exportWorkflowPackage", "application.export", "catalog",
                                     "WorkflowPackage", revision,
                                     ("replaceWorkflowPackage", "WorkflowPackageReplacement")),
            },
        },
        "data": {
            "rules": {
                "validations": ("getRuleValidationResult", "business_rule.read", "data",
                                "DataValidationResult", None, None),
            },
        },
    }.get(catalog_name, {})
    for resource in api.resources:
        collection = "/api/v1/" + resource.name
        detail = collection + "/{id}"
        expected_paths.update((collection, detail))
        expected_paths.update(detail + "/" + command.name for command in resource.commands)
        preview_path = detail + "/preview-workflow-package"
        if catalog_name == "catalog" and resource.name == "applications":
            expected_paths.add(preview_path)
            entry = specification["paths"][preview_path]
            assert set(entry) == {"parameters", "post"}
            assert entry["parameters"] == [{"$ref": "#/components/parameters/Id"}]
            preview = entry["post"]
            assert preview["operationId"] == "previewWorkflowPackage"
            assert preview["x-permission"] == "application.read"
            assert preview["requestBody"]["content"]["application/json"]["schema"] == {
                "$ref": "urn:senly:lld:catalog:1.0.0#/$defs/WorkflowPackagePreviewInput",
            }
            assert preview["responses"]["200"]["content"]["application/json"]["schema"] == {
                "$ref": "urn:senly:lld:catalog:1.0.0#/$defs/WorkflowPackagePreview",
            }
        if catalog_name == "capabilities" and resource.name == "models":
            expected_paths.update(
                {
                    collection + "/export",
                    collection + "/export/{id}",
                    collection + "/export/{id}/content",
                }
            )
            assert {command.operation_id for command in resource.collection_commands} == {
                "exportModels"
            }
            assert {read.operation_id for read in resource.collection_reads} == {"readModelExport"}
            assert specification["paths"][collection + "/export/{id}/content"]["get"]["responses"][
                "200"
            ]["content"]["application/json"]["schema"] == {
                "$ref": "urn:senly:lld:model-export:1.0.0#/$defs/ModelDirectoryExportResult"
            }
        reads = expected_reads.get(resource.name, {})
        assert {read.name for read in resource.reads} == set(reads)
        for read in resource.reads:
            operation_id, permission, domain, output, version_query, replacement = reads[read.name]
            path = detail + "/" + read.name
            if read.name == "validations":
                path += "/{operation_id}"
            expected_paths.add(path)
            entry = specification["paths"][path]
            if read.name == "validations":
                assert entry["parameters"][-1] == {
                    "name": "operation_id", "in": "path", "required": True,
                    "schema": {"$ref": "urn:senly:lld:data:1.0.0#/$defs/DataId"},
                }
            else:
                assert read.item_parameter is None
            operation = entry["get"]
            assert operation["operationId"] == operation_id
            assert operation["x-permission"] == permission
            assert operation.get("parameters", []) == ([{
                "name": "revision", "in": "query", "required": False,
                "schema": {"$ref": version_query},
            }] if version_query else [])
            assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
                "$ref": f"urn:senly:lld:{domain}:1.0.0#/$defs/{output}",
            }
            if replacement is None:
                assert "put" not in entry
                continue
            replacement_id, request_schema = replacement
            writer = entry["put"]
            assert writer["operationId"] == replacement_id
            assert writer["x-permission"] == "application.update_draft"
            assert writer["requestBody"]["content"]["application/json"]["schema"] == {
                "$ref": f"urn:senly:lld:catalog:1.0.0#/$defs/{request_schema}",
            }
            assert {"$ref": "#/components/parameters/IfMatch"} in writer["parameters"]
            assert writer["responses"]["200"]["content"]["application/json"]["schema"] == {
                "$ref": "urn:senly:lld:catalog:1.0.0#/$defs/ApplicationWorkflowView",
            }
        assert resource.patch_permission_action == "update_draft"
        if resource.patch_schema is not None:
            assert specification["paths"][detail]["patch"]["x-permission"] == (
                resource.permission_prefix + ".update_draft"
            )
    assert set(specification["paths"]) == expected_paths


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("ScheduleDefinition", {"task_scope": "DEPARTMENT", "department_id": None}),
        ("ScheduleDefinition", {"task_scope": "DEPARTMENT", "service_delegation_ref": None}),
        ("ScheduleDefinition", {"execution_location": "DEVICE", "device_id": None}),
        ("ScheduleDefinition", {"execution_location": "CLOUD", "allow_cloud_continuation": False}),
        (
            "ScheduleDefinition",
            {"missed_policy": "CATCH_UP_WITHIN_WINDOW", "catch_up_window_seconds": None},
        ),
        (
            "ScheduleDefinition",
            {"missed_policy": "CATCH_UP_WITHIN_WINDOW", "catch_up_authorization_ref": None},
        ),
        ("ScheduleDefinition", {"overlap_policy": "WAIT", "maximum_pending_occurrences": 0}),
        ("ScheduleAttribution", {"owner_kind": "EMPLOYEE", "employee_owner_id": None}),
        ("ScheduleAttribution", {"owner_kind": "SERVICE", "service_owner_id": None}),
        ("ScheduleAttribution", {"owner_kind": "SERVICE", "department_id": None}),
        ("ScheduleAttribution", {"owner_kind": "SERVICE", "cost_center_id": None}),
        (
            "ScheduleActivationRecord",
            {"allow_cloud_continuation": True, "cloud_continuation_authorization_ref": None},
        ),
        ("ScheduleDataView", {"status": "Enabled", "active_configuration": None}),
        ("ScheduleDataView", {"status": "Paused", "paused_at": None}),
        ("ScheduleDataView", {"status": "Paused", "pause_reason_ref": None}),
        ("ScheduleOccurrence", {"disposition": "CREATED", "run_id": None}),
        ("ScheduleOccurrence", {"disposition": "CREATED", "run_version": None}),
        ("ScheduleOccurrence", {"disposition": "MISSED", "run_state": "Expired"}),
        ("ScheduleOccurrence", {"disposition": "MISSED", "decision_ref": None}),
        ("ScheduleOccurrence", {"disposition": "SKIPPED_OVERLAP", "evidence_refs": []}),
        ("MemoryDefinition", {"source_kind": "DOCUMENT", "source_ref": None}),
        ("MemoryDefinition", {"source_kind": "PROJECT", "source_ref": None}),
        ("MemorySharingRecord", {"visibility": "TEAM", "publication_ref": None}),
        ("MemoryDataView", {"status": "Active", "confirmation_ref": None}),
        ("MemoryDataView", {"status": "Active", "confirmed_revision": None}),
        (
            "MemoryDataView",
            {"sharing_state": "PENDING", "effective_sharing": {"visibility": "TEAM"}},
        ),
        (
            "MemoryDataView",
            {"sharing_state": "PUBLISHED", "effective_sharing": {"visibility": "PERSONAL"}},
        ),
        ("NotificationMessageView", {"presentation": "FULL", "content_ref": None}),
        ("NotificationMessageView", {"delivery_status": "Delivered", "receipt_ref": None}),
        ("NotificationMessageView", {"delivery_status": "Delivered", "delivered_at": None}),
        ("NotificationMessageView", {"delivery_status": "Sent", "sent_at": None}),
        ("NotificationMessageView", {"delivery_status": "Failed", "error": None}),
        ("NotificationMessageView", {"read_state": "READ", "read_receipt_ref": None}),
        ("NotificationMessageView", {"read_state": "READ", "read_by": None}),
        ("NotificationDeliveryReceipt", {"status": "Delivered", "source_receipt_ref": None}),
        ("NotificationDeliveryReceipt", {"status": "Delivered", "evidence_refs": []}),
        ("NotificationDeliveryReceipt", {"status": "Failed", "error": None}),
    ],
)
def test_ac_c02_personal_conditions_reject_unproven_execution_and_receipts(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    conditions = [clause for clause in schema["$defs"][name]["allOf"] if "if" in clause]
    assert conditions
    validator = cast(Validator, Draft202012Validator({"allOf": conditions}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)


@pytest.mark.parametrize(
    "reference",
    [
        "MemoryCreateInput/properties/consent_to_use",
        "MemoryPatchInput/properties/consent_to_use",
        "MemoryConsentInput/properties/consent_to_use",
        "ScheduleResumeInput/properties/authorize_future_triggers",
        "ScheduleResumeInput/properties/confirm_configuration",
        "NotificationSettingsDefinition/properties/hide_body_when_locked",
        "NotificationSettingsDefinition/properties/public_device_presence_only",
    ],
)
def test_ac_c02_personal_confirmation_and_privacy_fields_reject_false(reference: str) -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    with pytest.raises(ValueError, match="Schema"):
        registry.validate_reference(schema["$id"] + "#/$defs/" + reference, False)


@pytest.mark.parametrize("value", ["24:00", "12:60", "8:00", "08:00Z", "", None])
def test_ac_c02_personal_local_time_rejects_invalid_wall_clock_fields(value: JsonValue) -> None:
    schema = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    registry.validate("PersonalLocalTime", "08:00")
    registry.validate("PersonalLocalTime", "22:00")
    with pytest.raises(ValueError, match="PersonalLocalTime"):
        registry.validate("PersonalLocalTime", value)
