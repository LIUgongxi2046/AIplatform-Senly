import hashlib
import json
from pathlib import Path

import pytest
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def source_registry() -> SchemaRegistry:
    paths = [ROOT / f"design/lld/{name}.schema.json" for name in ("shared", "core", "sample")]
    return SchemaRegistry(
        json.loads(paths[1].read_text()),
        named_dependencies={path.as_uri(): json.loads(path.read_text()) for path in paths[::2]},
    )


def test_ac_c02_actual_document_result_uses_bound_schema_and_reference() -> None:
    source = ROOT / "design/lld/sample_dataset.json"
    schema_id = (ROOT / "design/lld/sample.schema.json").as_uri()
    version = json.loads(source.read_text())[0]["version"]
    envelope: JsonValue = {
        "result_ref": source.as_uri(),
        "schema_id": schema_id,
        "schema_version": version,
        "content": json.loads(source.read_text()),
    }
    result = source_registry().decode_result(
        envelope, result_ref=source.as_uri(), schema_id=schema_id, schema_version=version
    )
    assert result.content == json.loads(source.read_text())


@pytest.mark.parametrize("field", ["schema_id", "schema_version", "result_ref", "content"])
def test_ac_c02_result_cannot_replace_persisted_binding(field: str) -> None:
    source = ROOT / "design/lld/sample_dataset.json"
    schema_id = (ROOT / "design/lld/sample.schema.json").as_uri()
    version = json.loads(source.read_text())[0]["version"]
    envelope: dict[str, JsonValue] = {
        "result_ref": source.as_uri(),
        "schema_id": schema_id,
        "schema_version": version,
        "content": json.loads(source.read_text()),
    }
    changes: dict[str, JsonValue] = {
        "schema_id": (ROOT / "design/lld/core.schema.json").as_uri(),
        "schema_version": json.loads((ROOT / "package.json").read_text())["version"],
        "result_ref": (ROOT / "design/HLD.md").as_uri(),
        "content": {},
    }
    envelope[field] = changes[field]
    with pytest.raises(ValueError):
        source_registry().decode_result(
            envelope, result_ref=source.as_uri(), schema_id=schema_id, schema_version=version
        )


def test_ac_c02_wait_decision_must_match_current_parameter_hash() -> None:
    source = ROOT / "design/lld/core.schema.json"
    decision: JsonValue = {
        "decision": {"kind": "APPROVE"},
        "parameter_hash": hashlib.sha256(source.read_bytes()).hexdigest(),
        "expected_version": "1",
        "evidence_refs": [],
    }
    with pytest.raises(ValueError, match="参数版本"):
        source_registry().decode_wait_decision(
            decision,
            question_type="CONFIRM_ACTION",
            parameter_hash=hashlib.sha256(
                (ROOT / "design/lld/shared.schema.json").read_bytes()
            ).hexdigest(),
            expected_version="1",
        )


@pytest.mark.parametrize("question_type", ["NEED_INFO", "CLARIFICATION"])
def test_ac_c02_document_answer_uses_persisted_answer_schema(question_type: str) -> None:
    source = ROOT / "design/lld/sample_dataset.json"
    parameter_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    content: JsonValue = json.loads(source.read_text())
    decision: JsonValue = {
        "decision": {"kind": "ANSWER", "answer": content},
        "parameter_hash": parameter_hash,
        "expected_version": "1",
        "evidence_refs": [source.as_uri()],
    }
    registry = source_registry()
    request = registry.decode_wait_decision(
        decision,
        question_type=question_type,
        parameter_hash=parameter_hash,
        expected_version="1",
        answer_schema_ref=(ROOT / "design/lld/sample.schema.json").as_uri(),
    )
    assert request.decision.model_dump()["answer"] == content
    with pytest.raises(ValueError, match="回答Schema"):
        registry.decode_wait_decision(
            decision,
            question_type=question_type,
            parameter_hash=parameter_hash,
            expected_version="1",
        )
    with pytest.raises(ValueError, match="APPROVE或REJECT"):
        registry.decode_wait_decision(
            decision,
            question_type="CONFIRM_ACTION",
            parameter_hash=parameter_hash,
            expected_version="1",
        )


def test_ac_c02_run_request_requires_canonical_outer_schema() -> None:
    with pytest.raises(ValueError, match="CreateRunRequest"):
        source_registry().decode_run_request(
            {}, input_schema_ref=(ROOT / "design/lld/sample.schema.json").as_uri()
        )
