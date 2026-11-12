import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_knowledge_separates_snapshots_publication_and_deleted_metadata() -> None:
    schema = json.loads((ROOT / "design/lld/knowledge.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared])
    registry.require_definitions(
        {"KnowledgeDocumentView", "KnowledgeSubmissionView", "KnowledgePropagationResult"}
    )
    for prefix in ("KnowledgeDocument", "KnowledgeSubmission"):
        assert schema["$defs"][prefix + "View"]["oneOf"] == [
            {"$ref": "#/$defs/" + prefix + "DataView"},
            {"$ref": "#/$defs/" + prefix + "DeletedView"},
        ]
        deleted = schema["$defs"][prefix + "DeletedView"]
        assert deleted["additionalProperties"] is False
        assert deleted["properties"]["status"] == {"const": "Deleted"}
        assert not {
            "title",
            "definition",
            "original_object_ref",
            "parsed_content_ref",
            "snapshot_ref",
            "index_manifest_id",
            "checksum",
        } & set(deleted["properties"])
        assert {"tombstone_id", "policy_ref", "propagation_result_ref"} <= set(deleted["required"])
    assert "Deleted" not in schema["$defs"]["KnowledgeContentStatus"]["enum"]
    submission = schema["$defs"]["KnowledgeSubmissionDataView"]
    assert {
        "doc_id",
        "doc_version",
        "snapshot_version",
        "snapshot_ref",
        "submitted_by",
        "published_doc_id",
        "published_doc_version",
    } <= set(submission["required"])
    managed = {
        "environment_id",
        "organization_id",
        "created_by",
        "owner_id",
        "submitted_by",
        "submitted_at",
        "snapshot_ref",
        "checksum",
        "acl_version",
        "status",
        "review_state",
        "index_state",
        "active_doc_version",
    }
    for name in (
        "KnowledgeDocumentCreateInput",
        "KnowledgeDocumentPatchInput",
        "KnowledgeSubmissionCreateInput",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not managed & set(definition["properties"])
    with pytest.raises(ValueError, match="KnowledgeDocumentPatchInput"):
        registry.validate("KnowledgeDocumentPatchInput", {})


def test_ac_c02_knowledge_history_and_lifecycle_metadata() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/knowledge.resources.json").read_text()
    )
    for resource, parameter in zip(api.resources, ("doc_version", "snapshot_version"), strict=True):
        assert [query.name for query in resource.detail_query_parameters] == [parameter]
        commands = {command.name: command for command in resource.commands}
        assert commands["review"].success_status == 200
        for name in ("submit", "publish", "revoke", "delete"):
            assert commands[name].success_status == 202
        if resource.name == "knowledge-submissions":
            assert resource.patch_schema is None
    document = next(resource for resource in api.resources if resource.name == "knowledge")
    assert {parameter.name for parameter in document.query_parameters} == {
        "owner_id",
        "department_id",
        "category",
        "search",
        "scope",
        "status",
    }


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("KnowledgeDocumentDataView", {"status": "Published", "definition": {"scope": "PERSONAL"}}),
        ("KnowledgeDocumentDataView", {"status": "Published", "parse_state": "Unknown"}),
        ("KnowledgeDocumentDataView", {"status": "Published", "index_state": "Building"}),
        ("KnowledgeDocumentDataView", {"status": "Published", "review_state": "PendingReview"}),
        ("KnowledgeDocumentDataView", {"status": "Published", "review_ref": None}),
        ("KnowledgeDocumentDataView", {"status": "Published", "active_doc_version": None}),
        ("KnowledgeSubmissionDataView", {"status": "Published", "published_doc_id": None}),
        ("KnowledgeSubmissionDataView", {"status": "Submitted", "submitted_at": None}),
        ("KnowledgePropagationResult", {"status": "Complete", "receipts": []}),
        ("KnowledgePropagationResult", {"status": "Complete", "receipts": [{"status": "Pending"}]}),
        ("KnowledgePropagationResult", {"status": "Failed", "error": None}),
        (
            "KnowledgePropagationResult",
            {"status": "Complete", "kind": "DELETION", "receipts": [{"status": "Restricted"}]},
        ),
        ("KnowledgeConsumerReceipt", {"status": "Retained", "retention_decision_ref": None}),
        ("KnowledgeConsumerReceipt", {"status": "Deleted", "evidence_refs": []}),
        ("KnowledgeConsumerReceipt", {"status": "Unknown", "confirmed_at": False}),
    ],
)
def test_ac_c02_knowledge_conditions_reject_unproven_publication_and_cleanup(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/knowledge.schema.json").read_text())
    validator = cast(Validator, Draft202012Validator({"allOf": schema["$defs"][name]["allOf"]}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)
