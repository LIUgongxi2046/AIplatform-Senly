import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from markdown_it import MarkdownIt
from pydantic import JsonValue
from referencing.exceptions import Unresolvable
from senly.contracts.opportunity_models import ReadinessCheckKind
from senly.contracts.publication import ContractArtifact, ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]
CASE_OPERATIONS = {
    verb + resource
    for resource in ("Case", "WorkItem", "Handoff")
    for verb in ("get", "create", "assign", "accept", "return", "complete", "reopen")
} | {"listCases", "listWorkItems", "listHandoffs"}
PLANNING_OPERATIONS = {
    verb + resource
    for resource in ("Opportunity", "UseCase", "Readiness")
    for verb in ("get", "create", "update", "review", "approve", "exit")
} | {"listOpportunities", "listUseCases", "listReadinessRecords"}
ASSET_OPERATIONS = {
    verb + resource
    for resource in ("Skill", "ContextProfile", "Artifact")
    for verb in ("get", "create", "publish", "export", "deliver", "receive")
} | {
    "listSkills",
    "listContextProfiles",
    "listArtifacts",
    "updateSkill",
    "updateContextProfile",
    "listAssetDeliveries",
    "getAssetDelivery",
    "receiveAssetDelivery",
}
CATALOG_OPERATIONS = {
    verb + resource
    for resource in ("Project", "Application", "AssetRevision")
    for verb in ("get", "create", "submit", "review", "publish", "disable")
} | {
    "listProjects",
    "listApplications",
    "listAssetRevisions",
    "updateProject",
    "updateApplication",
    "listAssetContents",
    "getAssetContent",
    "createAssetContent",
    "validateAssetRevision",
    "getAssetRevisionContent",
}
KNOWLEDGE_OPERATIONS = {
    verb + resource
    for resource in ("KnowledgeDocument", "KnowledgeSubmission")
    for verb in ("get", "create", "submit", "review", "publish", "revoke", "delete")
} | {"listKnowledgeDocuments", "listKnowledgeSubmissions", "updateKnowledgeDocument"}
CAPABILITY_OPERATIONS = {
    verb + resource
    for resource in ("Tool", "AccessGrant", "Model", "ModelAccess")
    for verb in ("get", "create", "verify", "enable", "disable", "request", "approve", "revoke")
} | {
    "listTools",
    "listAccessGrants",
    "listModels",
    "exportModels",
    "listModelAccessRecords",
    "updateTool",
    "updateModel",
}
DATA_OPERATIONS = {
    verb + resource
    for resource in ("SourceConnection", "DataProduct", "Object", "Rule")
    for verb in ("get", "create", "update", "sync", "validate", "publish", "disable")
} | {"listSourceConnections", "listDataProducts", "listObjects", "listRules"}
PERSONAL_OPERATIONS = {
    verb + resource
    for resource in ("Schedule", "Memory", "Notification")
    for verb in ("get", "create", "update", "pause", "resume", "delete", "acknowledge")
} | {
    "listSchedules",
    "listMemories",
    "listNotifications",
    "listScheduleOccurrences",
    "listMemoryRevisions",
    "listNotificationReceipts",
}
QUALITY_OPERATIONS = {
    verb + resource
    for resource in ("Evaluation", "Acceptance", "Handover")
    for verb in ("get", "review", "record", "receive")
} | {
    "listEvaluations",
    "listAcceptances",
    "listHandovers",
    "startEvaluationInstance",
    "startAcceptance",
    "startHandover",
    "createAcceptance",
    "updateAcceptance",
    "createHandover",
    "updateHandover",
    "listEvaluationSamples",
    "getEvaluationSnapshot",
    "listEvaluationAnnotations",
    "compareEvaluation",
    "listAcceptanceItems",
    "listAcceptanceDecisions",
    "listHandoverItems",
    "listHandoverReceipts",
}


def test_ac_c02_case_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, CASE_OPERATIONS, set())


def test_ac_c02_planning_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, PLANNING_OPERATIONS, set())


def test_ac_c02_asset_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, ASSET_OPERATIONS, set())


def test_ac_c02_catalog_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, CATALOG_OPERATIONS, set())


def test_ac_c02_missing_catalog_schema_rejects_asset_publication(
    contract_bundle: ContractBundle,
) -> None:
    bundle = ContractBundle(
        schema_version="1.0.0",
        artifacts=tuple(
            artifact for artifact in contract_bundle.artifacts if artifact.artifact_id != "catalog"
        ),
    )
    with pytest.raises(Unresolvable):
        verify_publication(bundle, ROOT, CATALOG_OPERATIONS, set())


def test_ac_c02_knowledge_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, KNOWLEDGE_OPERATIONS, set())


def test_ac_c02_capability_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, CAPABILITY_OPERATIONS, set())


def test_ac_c02_data_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, DATA_OPERATIONS, set())


def test_ac_c02_personal_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, PERSONAL_OPERATIONS, set())


def test_ac_c02_quality_resource_operations_have_pinned_schemas(
    contract_bundle: ContractBundle,
) -> None:
    verify_publication(contract_bundle, ROOT, QUALITY_OPERATIONS | {"startEvaluation"}, set())


@pytest.mark.parametrize(
    ("catalog_name", "source_prefix", "expected_commands"),
    [
        ("cases", "cases、", {"assign", "accept", "return", "complete", "reopen"}),
        ("opportunities", "opportunities、", {"review", "approve", "exit"}),
        (
            "assets",
            "skills、",
            {
                "skills": {"publish", "export", "deliver", "receive"},
                "context-profiles": {"publish", "export", "deliver", "receive"},
                "artifacts": {"publish", "export", "deliver", "receive"},
                "asset-deliveries": {"receive"},
            },
        ),
        (
            "catalog",
            "projects",
            {
                "projects": {"submit", "review", "publish", "disable"},
                "applications": {"submit", "review", "publish", "disable", "copy-workflow-package"},
                "asset-revisions": {"validate", "submit", "review", "publish", "disable"},
                "asset-contents": set[str](),
            },
        ),
        ("knowledge", "knowledge、", {"submit", "review", "publish", "revoke", "delete"}),
        (
            "capabilities",
            "tools、",
            {"verify", "enable", "disable", "request", "approve", "revoke"},
        ),
        ("data", "source-connections、", {"sync", "validate", "publish", "disable"}),
        (
            "personal",
            "schedules、",
            {
                "schedules": {"pause", "resume", "delete", "acknowledge"},
                "memories": {"pause", "resume", "delete", "acknowledge"},
                "notifications": {"pause", "resume", "delete", "acknowledge", "delivery-receipts"},
            },
        ),
        ("quality", "evaluations、", {"start", "review", "record", "receive"}),
    ],
)
def test_ac_c02_resource_family_matches_current_backend_directory(
    catalog_name: str,
    source_prefix: str,
    expected_commands: set[str] | dict[str, set[str]],
) -> None:
    tokens = MarkdownIt().enable("table").parse((ROOT / "design/LLD-BACK.md").read_text())
    table: list[list[str]] = []
    row: list[str] | None = None
    source_row: list[str] | None = None
    resource_rows: list[list[str]] = []
    for token in tokens:
        if token.type == "table_open":
            table = []
        elif token.type == "tr_open":
            row = []
        elif token.type == "inline" and row is not None:
            row.append(token.content)
        elif token.type == "tr_close" and row is not None:
            table.append(row)
            row = None
        elif token.type == "table_close" and table[0][0] == "资源":
            resource_rows = table[1:]
            source_row = next(values for values in table[1:] if values[0].startswith(source_prefix))
    assert source_row is not None
    api = ResourceApi.model_validate_json(
        (ROOT / f"services/platform/openapi/{catalog_name}.resources.json").read_text()
    )
    if isinstance(expected_commands, dict):
        assert {resource.name for resource in api.resources} == set(expected_commands)
        for resource in api.resources:
            documented = next(row for row in resource_rows if resource.name in row[0].split("、"))
            declared = documented[1].split("；")[0]
            commands = set[str]() if declared == "NONE" else set(declared.split("/"))
            assert commands == expected_commands[resource.name]
            assert {command.name for command in resource.commands} == commands
    else:
        assert {resource.name for resource in api.resources} == set(source_row[0].split("、"))
        commands = set(source_row[1].split("；")[0].split("/"))
        assert commands == expected_commands
        for resource in api.resources:
            assert {command.name for command in resource.commands} == commands


@pytest.mark.parametrize(
    "catalog_name",
    [
        "cases",
        "opportunities",
        "assets",
        "catalog",
        "knowledge",
        "capabilities",
        "data",
        "personal",
        "quality",
    ],
)
def test_ac_c02_resource_writes_require_identity_version_and_readback(catalog_name: str) -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / f"services/platform/openapi/{catalog_name}.resources.json").read_text()
    )
    specification = api.to_openapi()
    assert specification["components"]["parameters"]["IfMatch"]["required"] is True
    for resource in api.resources:
        collection = "/api/v1/" + resource.name
        detail = collection + "/{id}"
        read = specification["paths"][collection]["get"]
        assert "requestBody" not in read
        assert read["x-permission"] == resource.permission_prefix + ".read"
        pagination = {parameter["$ref"] for parameter in read["parameters"] if "$ref" in parameter}
        assert pagination == {"#/components/parameters/Cursor", "#/components/parameters/Limit"}
        if resource.create_schema is not None:
            creation = specification["paths"][collection]["post"]
            assert creation["x-permission"] == resource.permission_prefix + ".create"
            assert creation["x-required-readback"] == "get" + resource.singular
            assert creation["requestBody"]["content"]["application/json"]["schema"] == {
                "$ref": resource.create_schema
            }
            headers = {parameter["$ref"] for parameter in creation["parameters"]}
            assert "#/components/parameters/IdempotencyKey" in headers
            assert "#/components/parameters/IfMatch" not in headers
        if resource.patch_schema is not None:
            patch = specification["paths"][detail]["patch"]
            assert patch["x-permission"] == (
                resource.permission_prefix + "." + resource.patch_permission_action
            )
            assert patch["x-required-readback"] == "get" + resource.singular
            assert patch["requestBody"]["content"]["application/json"]["schema"] == {
                "$ref": resource.patch_schema
            }
            headers = {parameter["$ref"] for parameter in patch["parameters"]}
            assert "#/components/parameters/IdempotencyKey" in headers
            assert "#/components/parameters/IfMatch" in headers
        for command in resource.commands:
            operation = specification["paths"][detail + "/" + command.name]["post"]
            assert operation["x-permission"] == command.permission
            assert operation["x-required-readback"] == (
                "get" + resource.singular
                if command.readback_operation_id is None
                else command.readback_operation_id
            )
            headers = {parameter["$ref"] for parameter in operation["parameters"]}
            expected_headers = {
                "#/components/parameters/IdempotencyKey",
                "#/components/parameters/CsrfToken",
                "#/components/parameters/Origin",
            }
            if command.versioned:
                expected_headers.add("#/components/parameters/IfMatch")
            assert headers == expected_headers
            assert operation["requestBody"]["content"]["application/json"]["schema"] == {
                "$ref": command.input_schema
            }


def test_ac_c02_resource_inputs_exclude_trusted_identity_fields() -> None:
    case_schema = json.loads((ROOT / "design/lld/cases.schema.json").read_text())
    for name in ("CaseCreateInput", "WorkItemCreateInput", "HandoffCreateInput"):
        definition = case_schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not {"environment_id", "organization_id", "created_by", "sender_id"} & set(
            definition["properties"]
        )


def test_ac_c02_planning_schema_separates_inputs_and_verified_results() -> None:
    schema = json.loads((ROOT / "design/lld/opportunities.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    managed = {
        "environment_id",
        "organization_id",
        "created_by",
        "weighted_score",
        "score_state",
        "status",
        "decision",
        "decision_ref",
        "effective",
        "checked_at",
    }
    for name in (
        "OpportunityCreateInput",
        "OpportunityPatchInput",
        "UseCaseCreateInput",
        "UseCasePatchInput",
        "ReadinessCreateInput",
        "ReadinessPatchInput",
        "ReadinessCheckInput",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    for name in ("OpportunityPatchInput", "UseCasePatchInput", "ReadinessPatchInput"):
        with pytest.raises(ValueError, match=name):
            registry.validate(name, {})
    assert len(schema["$defs"]["ReadinessCheckKind"]["enum"]) == 9
    checks = schema["$defs"]["ReadinessView"]["properties"]["checks"]
    assert checks["minItems"] == checks["maxItems"] == 9
    constraints = [
        clause["then"]["properties"]["checks"]
        for clause in schema["$defs"]["ReadinessView"]["allOf"]
        if clause["if"] == {"required": ["checks"]}
    ]
    assert {item["contains"]["properties"]["kind"]["const"] for item in constraints} == {
        kind.value for kind in ReadinessCheckKind
    }
    assert all(item["minContains"] == item["maxContains"] == 1 for item in constraints)


@pytest.mark.parametrize("kind", list(ReadinessCheckKind))
def test_ac_c02_readiness_input_rejects_duplicate_check_kinds(kind: ReadinessCheckKind) -> None:
    schema = json.loads((ROOT / "design/lld/opportunities.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    check: dict[str, JsonValue] = {
        "kind": kind.value,
        "evidence_refs": [],
        "owner_id": None,
    }
    with pytest.raises(ValueError, match="ReadinessCheckInputs"):
        registry.validate("ReadinessCheckInputs", [check, check])


def test_ac_c02_missing_case_schema_rejects_resource_publication(
    contract_bundle: ContractBundle,
) -> None:
    bundle = ContractBundle(
        schema_version="1.0.0",
        artifacts=tuple(
            artifact for artifact in contract_bundle.artifacts if artifact.artifact_id != "cases"
        ),
    )
    with pytest.raises(Unresolvable):
        verify_publication(bundle, ROOT, CASE_OPERATIONS, set())


def test_ac_c02_case_creation_preserves_registered_tool_fields() -> None:
    schema = json.loads((ROOT / "design/lld/cases.schema.json").read_text())
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    definition = schema["$defs"]["CaseCreateInput"]
    original = tools["$defs"]["CreateCaseInput"]
    assert set(definition["required"]) == set(original["required"])
    for name in original["properties"]:
        assert definition["properties"][name] == {
            "$ref": tools["$id"] + "#/$defs/CreateCaseInput/properties/" + name
        }


def test_ac_c02_asset_delivery_preserves_registered_tool_schema() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/assets.resources.json").read_text()
    )
    schema = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    artifact = next(resource for resource in api.resources if resource.name == "artifacts")
    delivery = next(command for command in artifact.commands if command.name == "deliver")
    assert delivery.input_schema == tools["$id"] + "#/$defs/DeliverArtifactInput"
    assert delivery.output_schema == tools["$id"] + "#/$defs/DeliverArtifactResult"
    fields = schema["$defs"]["AssetDeliverInput"]["properties"]
    for name in tools["$defs"]["DeliverArtifactInput"]["properties"]:
        assert fields[name] == {
            "$ref": tools["$id"] + "#/$defs/DeliverArtifactInput/properties/" + name
        }
    assert artifact.patch_schema is None
    for resource in api.resources:
        commands = {command.name: command for command in resource.commands}
        if resource.name in {"skills", "context-profiles", "artifacts"}:
            assert commands["export"].success_status == 202
            assert commands["deliver"].success_status == 202
        assert commands["receive"].success_status == 200


def test_ac_c02_asset_inputs_exclude_generated_review_and_receipt_fields() -> None:
    schema = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    tools = json.loads((ROOT / "design/lld/tools.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared, core, tools])
    managed = {
        "environment_id",
        "organization_id",
        "created_by",
        "status",
        "checksum",
        "validation_state",
        "review_state",
        "received_at",
        "received_by",
        "result_state",
    }
    for name in (
        "SkillCreateInput",
        "ContextProfileCreateInput",
        "ArtifactCreateInput",
        "AssetReceiveInput",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    for name in ("SkillPatchInput", "ContextProfilePatchInput"):
        with pytest.raises(ValueError, match=name):
            registry.validate(name, {})


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("ArtifactView", {"status": "Published", "validation_state": "Unknown"}),
        ("ArtifactView", {"status": "Published", "review_state": "Draft"}),
        ("AssetExportResult", {"status": "Ready", "object_ref": None}),
        ("AssetExportResult", {"status": "Failed", "error": None}),
        ("AssetDeliveryReceipt", {"status": "Received", "result_state": "Unknown"}),
        (
            "AssetDeliveryReceipt",
            {"status": "Received", "result_state": "Known", "received_by": None},
        ),
        (
            "AssetDeliveryReceipt",
            {"status": "Received", "result_state": "Known", "evidence_refs": []},
        ),
        (
            "AssetDeliveryReceipt",
            {"status": "Delivered", "result_state": "Known", "source_receipt_ref": None},
        ),
        (
            "AssetDeliveryReceipt",
            {
                "status": "Rejected",
                "result_state": "Known",
                "decision_ref": None,
                "evidence_refs": [],
                "error": None,
            },
        ),
    ],
)
def test_ac_c02_asset_result_conditions_reject_invalid_field_combinations(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/assets.schema.json").read_text())
    validator = cast(Validator, Draft202012Validator({"allOf": schema["$defs"][name]["allOf"]}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)


def test_ac_c02_generated_openapi_digest_is_checked(contract_bundle: ContractBundle) -> None:
    artifacts = tuple(
        ContractArtifact.model_validate(
            {**artifact.model_dump(), "generated_sha256": contract_bundle.artifacts[0].sha256}
        )
        if artifact.kind == "RESOURCE_API"
        else artifact
        for artifact in contract_bundle.artifacts
    )
    altered = ContractBundle(schema_version="1.0.0", artifacts=artifacts)
    with pytest.raises(ValueError, match="生成接口内容摘要不一致"):
        verify_publication(altered, ROOT, CASE_OPERATIONS, set())
    with pytest.raises(ValueError, match="生成接口兼容证据"):
        verify_publication(contract_bundle, ROOT, CASE_OPERATIONS, set(), previous=altered)
