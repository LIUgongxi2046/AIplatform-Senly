import json
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from jsonschema.protocols import Validator
from pydantic import JsonValue, ValidationError
from senly.contracts import quality_models
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_evaluation_sample_accepts_content_and_rejects_trigger_authority() -> None:
    schema = json.loads((ROOT / "design/lld/quality.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared, core])
    source = str(uuid4())
    body = {
        "kind": "EVALUATION_SAMPLE_INPUT", "project_id": str(uuid4()),
        "source_ref": source, "source_version": "1", "license_ref": str(uuid4()),
        "retention_policy_id": str(uuid4()),
    }
    for sample in (
        {"text": "SIMULATED 评估样本", "resource_ids": [], "variables": {}},
        {"text": "", "resource_ids": [source], "variables": {}},
        {"text": "", "resource_ids": [], "variables": {"month": 11}},
    ):
        payload = {**body, "input": sample}
        registry.validate("EvaluationSampleInput", cast(JsonValue, payload))
        assert quality_models.EvaluationSampleInput.model_validate(payload).input.text == sample[
            "text"
        ]
        forged = {**body, "input": {**sample, "source_event_id": source}}
        with pytest.raises(ValueError, match="EvaluationSampleInput"):
            registry.validate("EvaluationSampleInput", cast(JsonValue, forged))
        with pytest.raises(ValidationError):
            quality_models.EvaluationSampleInput.model_validate(forged)


def test_ac_c02_quality_inputs_separate_requests_from_trusted_results() -> None:
    schema = json.loads((ROOT / "design/lld/quality.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    registry = SchemaRegistry(schema, dependencies=[shared, core])
    trusted = {
        "environment_id",
        "organization_id",
        "created_by",
        "annotated_by",
        "executed_by",
        "recorded_by",
        "decided_by",
        "received_by",
        "independence",
        "original_denominator",
        "all_required_passed",
        "evidence_complete",
    }
    for name in (
        "EvaluationStartInput",
        "EvaluationAnnotationInput",
        "AcceptanceCreateInput",
        "AcceptancePatchInput",
        "AcceptanceDefinition",
        "HandoverCreateInput",
        "HandoverPatchInput",
        "HandoverDefinition",
        "VerificationStartInput",
        "VerificationItemInput",
        "VerificationRecordInput",
        "VerificationReviewInput",
        "VerificationReceiveInput",
    ):
        definition = schema["$defs"][name]
        assert definition["additionalProperties"] is False
        assert not trusted & set(definition["properties"])
        with pytest.raises(ValueError, match=name):
            registry.validate(name, {})
    for name in ("manifest_id", "dataset_version", "evaluator_version"):
        assert schema["$defs"]["EvaluationStartInput"]["properties"][name] == {
            "$ref": core["$id"] + "#/$defs/StartEvaluationInput/properties/" + name
        }


def test_ac_c02_quality_models_preserve_fields_and_fixed_denominators() -> None:
    definitions = json.loads((ROOT / "design/lld/quality.schema.json").read_text())["$defs"]
    for name, definition in definitions.items():
        if "properties" not in definition:
            continue
        model = getattr(quality_models, name)
        inherited_fields: set[str] = set()
        inherited_required: set[str] = set()
        if name in {"EvaluationView", "AcceptanceView", "HandoverView"}:
            inherited_fields = set(definitions["QualityResourceMetadata"]["properties"])
            inherited_required = set(definitions["QualityResourceMetadata"]["required"])
        assert set(model.model_fields) == inherited_fields | set(definition["properties"])
        assert {
            name for name, field in model.model_fields.items() if field.is_required()
        } == inherited_required | set(definition["required"])
        if name != "QualityResourceMetadata":
            assert model.model_config.get("extra") == "forbid"
    assert {
        "original_denominator",
        "failed_count",
        "not_run_count",
        "blocked_count",
        "not_applicable_count",
        "pending_count",
        "evidence_complete",
    } <= set(definitions["VerificationSummary"]["required"])
    assert {
        "sample_id",
        "source_ref",
        "license_ref",
        "source_version",
        "input_ref",
        "expected_evidence_ids",
        "expected_business_rule",
        "actor_scope",
        "risk_class",
        "annotator_id",
        "reviewer_id",
        "evaluation_version",
    } <= set(definitions["GoldenTaskSample"]["required"])
    assert {"original_assertion_ref", "assertion_text"} <= set(
        definitions["VerificationItemInput"]["required"]
    )
    assert {"source_time_partition_ref", "leakage_check_ref", "threshold_basis_ref"} <= set(
        definitions["EvaluationDatasetDefinition"]["required"]
    )


def test_ac_c02_quality_routes_preserve_core_start_and_fixed_snapshot_read() -> None:
    document = json.loads((ROOT / "services/platform/openapi/quality.resources.json").read_text())
    api = ResourceApi.model_validate(document)
    specification = api.to_openapi()
    evaluations = api.resources[0]
    assert sum(len(resource.operation_ids()) for resource in api.resources) == 30
    assert evaluations.name == "evaluations"
    assert evaluations.create_schema is None
    assert evaluations.patch_schema is None
    assert "post" not in specification["paths"]["/api/v1/evaluations"]
    original = json.loads((ROOT / "services/platform/openapi/core.openapi.json").read_text())
    assert original["paths"]["/api/v1/evaluations"]["post"]["operationId"] == "startEvaluation"
    start = specification["paths"]["/api/v1/evaluations/{id}/start"]["post"]
    assert start["operationId"] == "startEvaluationInstance"
    assert "202" in start["responses"]
    snapshot = specification["paths"]["/api/v1/evaluations/{id}/snapshot"]["get"]
    assert snapshot["operationId"] == "getEvaluationSnapshot"
    assert snapshot["parameters"] == []
    comparison = specification["paths"]["/api/v1/evaluations/{id}/comparison"]["get"]
    baseline = next(item for item in comparison["parameters"] if item.get("name") == "baseline_id")
    assert baseline["required"] is True
    document["resources"][0]["commands"][0]["operation_id"] = "startAcceptance"
    with pytest.raises(ValidationError, match="operation_id"):
        ResourceApi.model_validate(document)


def test_ac_c02_quality_version_authoring_uses_asset_revision_routes() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/catalog.resources.json").read_text()
    )
    revisions = next(resource for resource in api.resources if resource.name == "asset-revisions")
    parameters = {parameter.name: parameter for parameter in revisions.query_parameters}
    assert {"asset_id", "status", "kind", "project_id"} <= parameters.keys()
    assert parameters["kind"].schema_ref.endswith(
        "#/$defs/AssetRevisionCreateInput/properties/kind"
    )
    assert all(not parameter.required for parameter in parameters.values())
    schema = json.loads((ROOT / "design/lld/quality.schema.json").read_text())
    assert schema["$defs"]["QualityVersionContent"]["oneOf"] == [
        {"$ref": "#/$defs/" + name}
        for name in (
            "EvaluationDatasetDefinition",
            "EvaluatorDefinition",
            "EvaluationFeedbackRuleDefinition",
        )
    ]


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("EvaluatorDefinition", {"evaluator_kind": "RULE", "rule_version_ref": None}),
        ("EvaluatorDefinition", {"evaluator_kind": "CODE", "code_source_ref": None}),
        ("EvaluatorDefinition", {"evaluator_kind": "LLM_JUDGE", "model_configuration_ref": None}),
        ("EvaluatorDefinition", {"evaluator_kind": "LLM_JUDGE", "prompt_version": None}),
        ("EvaluationView", {"verdict": "Passed", "state": "Running"}),
        ("EvaluationView", {"verdict": "Passed", "result_snapshot_ref": None}),
        ("EvaluationView", {"verdict": "Passed", "summary": {"all_required_passed": False}}),
        ("EvaluationView", {"state": "Failed", "error": None}),
        ("EvaluationView", {"review_state": "Approved", "review_ref": None}),
        ("EvaluationView", {"receipt_state": "Received", "receipt_ref": None}),
        ("EvaluationSampleResult", {"state": "NOT_RUN", "score": 0}),
        ("EvaluationSampleResult", {"state": "PendingReview", "score": 0}),
        ("EvaluationSampleResult", {"state": "Blocked", "score": 0}),
        ("EvaluationSampleResult", {"state": "Passed", "actual_result_ref": None}),
        ("EvaluationSampleResult", {"state": "Failed", "reason_ref": None}),
        (
            "EvaluationSampleResult",
            {"state": "Passed", "evaluator_kind": "LLM_JUDGE", "call_ids": []},
        ),
        ("VerificationItemInput", {"requested_result": "Passed", "actual_result_ref": None}),
        ("VerificationItemInput", {"requested_result": "Failed", "evidence_refs": []}),
        ("VerificationItemInput", {"requested_result": "NOT_APPLICABLE", "notes": None}),
        ("VerificationItemResult", {"state": "Passed", "independence": "Assisted"}),
        ("VerificationItemResult", {"state": "Passed", "independence": "SharedAccount"}),
        ("VerificationItemResult", {"state": "Passed", "independence_evidence_ref": None}),
        ("VerificationReviewInput", {"decision": "CONDITIONAL", "usable_item_ids": []}),
        ("VerificationReviewInput", {"decision": "CONDITIONAL", "limitations": None}),
        ("VerificationDecision", {"decision": "CONDITIONAL", "remaining_conditions": []}),
        ("VerificationDecision", {"decision": "CONDITIONAL", "deadline_at": None}),
        ("AcceptanceView", {"state": "Passed", "full_scope_received": False}),
        ("AcceptanceView", {"state": "Passed", "summary": {"required_count": "0"}}),
        ("AcceptanceView", {"state": "Passed", "receipt_state": "Pending"}),
        ("AcceptanceView", {"state": "Conditional", "conditional_scope_ref": None}),
        ("AcceptanceView", {"state": "Conditional", "review_state": "Pending"}),
        ("AcceptanceView", {"state": "Conditional", "receipt_state": "Pending"}),
        ("HandoverDefinition", {"support_term": "FIXED_TERM", "support_ends_at": None}),
        ("HandoverView", {"state": "Received", "support_confirmation_ref": None}),
        ("HandoverView", {"state": "Received", "account_control_result_ref": None}),
        ("HandoverView", {"state": "Received", "credential_control_result_ref": None}),
        ("HandoverView", {"state": "Received", "supplier_access_result_ref": None}),
        (
            "EvaluationComparisonItem",
            {"comparison_state": "Comparable", "same_dataset_version": False},
        ),
        (
            "EvaluationComparisonItem",
            {"comparison_state": "Comparable", "same_evaluator_version": False},
        ),
        (
            "EvaluationComparisonItem",
            {"comparison_state": "ConfigurationDifference", "score_delta": 0},
        ),
    ],
)
def test_ac_c02_quality_conditions_require_evidence_and_independent_receipt(
    name: str, payload: dict[str, JsonValue]
) -> None:
    schema = json.loads((ROOT / "design/lld/quality.schema.json").read_text())
    conditions = [clause for clause in schema["$defs"][name]["allOf"] if "if" in clause]
    assert conditions
    validator = cast(Validator, Draft202012Validator({"allOf": conditions}))
    with pytest.raises(SchemaValidationError):
        validator.validate(payload)
