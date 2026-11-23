import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from senly.contracts.capability_models import (
    ModelVerificationReviewedEvent,
    ModelVerificationReviewInput,
    ModelVerificationReviewView,
)
from senly.contracts.publication import ContractArtifact, ContractBundle, verify_publication

from tests.engineering.test_model_verification_assets import capability_registry

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("decision", ["CONFIRM", "RETURN", "DEFER"])
def test_model_verification_review_keeps_independent_human_decision(decision: str) -> None:
    registry = capability_registry()
    request: dict[str, Any] = {
        "verification_id": str(uuid4()),
        "decision": decision,
        "reason": "SIMULATED人员核查依据",
        "confirmed": decision == "CONFIRM",
        "expected_version": "7",
    }
    reference = "urn:senly:lld:capabilities:1.0.0#/$defs/ModelVerificationReviewInput"
    registry.validate_reference(reference, request)
    parsed = ModelVerificationReviewInput.model_validate(request)
    assert parsed.expected_version == "7"
    with pytest.raises(ValueError):
        registry.validate_reference(reference, {**request, "actor_id": str(uuid4())})
    with pytest.raises(ValueError):
        registry.validate_reference(reference, {**request, "reason": "  "})
    if decision == "CONFIRM":
        with pytest.raises(ValueError):
            registry.validate_reference(reference, {**request, "confirmed": False})
    view: dict[str, Any] = {
        "environment_id": str(uuid4()),
        "organization_id": str(uuid4()),
        "review_id": str(uuid4()),
        "model_id": str(uuid4()),
        "revision": "2",
        "run_id": str(uuid4()),
        "verification_id": request["verification_id"],
        "decision": decision,
        "reason": request["reason"],
        "confirmed": request["confirmed"],
        "actor_id": str(uuid4()),
        "created_at": datetime.now(UTC).isoformat(),
        "version": "8",
    }
    view_ref = "urn:senly:lld:capabilities:1.0.0#/$defs/ModelVerificationReviewView"
    registry.validate_reference(view_ref, view)
    result = ModelVerificationReviewView.model_validate(view)
    assert str(result.verification_id) == request["verification_id"]
    with pytest.raises(ValueError):
        registry.validate_reference(view_ref, {**view, "verification_state": "Passed"})
    event: dict[str, Any] = {
        "event_id": str(uuid4()),
        "environment_id": view["environment_id"],
        "organization_id": view["organization_id"],
        "aggregate_id": view["model_id"],
        "aggregate_version": view["version"],
        "event_type": "model.verification.reviewed",
        "schema_version": "1.0.0",
        "payload_ref": view["review_id"],
    }
    event_ref = "urn:senly:lld:capabilities:1.0.0#/$defs/ModelVerificationReviewedEvent"
    registry.validate_reference(event_ref, event)
    parsed_event = ModelVerificationReviewedEvent.model_validate(event)
    assert parsed_event.payload_ref == result.review_id
    with pytest.raises(ValueError):
        registry.validate_reference(event_ref, {**event, "event_type": "run.finished"})


def test_model_verification_review_publishes_typed_http_operations() -> None:
    path = ROOT / "services/platform/openapi/model-verification.openapi.json"
    document = json.loads(path.read_text())
    operations = document["paths"]["/api/v1/models/{id}/verifications/{verification_id}/review"]
    assert operations["post"]["operationId"] == "reviewModelVerification"
    assert operations["post"]["x-permission"] == "model.verification.review"
    assert operations["get"]["operationId"] == "getModelVerificationReview"
    assert operations["get"]["x-permission"] == "model.read"
    schemas = sorted(
        source
        for source in (ROOT / "design/lld").glob("*.schema.json")
        if source.name != "sample.schema.json"
    )
    artifacts = [
        ContractArtifact(
            artifact_id=source.stem,
            kind="JSON_SCHEMA",
            path=str(source.relative_to(ROOT)),
            sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        )
        for source in schemas
    ]
    artifacts.append(
        ContractArtifact(
            artifact_id="model-verification-http",
            kind="OPENAPI",
            path=str(path.relative_to(ROOT)),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    )
    verify_publication(
        ContractBundle(schema_version="1.0.0", artifacts=tuple(artifacts)),
        ROOT,
        {"reviewModelVerification", "getModelVerificationReview"},
        set(),
    )
