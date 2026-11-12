import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts.models import MessageContent
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_ID = "urn:senly:lld:shared:1.0.0#/$defs/MessageContent"


def test_cumulative_body_reads_actual_document_through_bound_result() -> None:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    registry = SchemaRegistry(shared, dependencies=[core])
    sample = json.loads((ROOT / "design/lld/sample_dataset.json").read_text())[0]
    content: JsonValue = {
        "schema_version": "1.0.0",
        "environment_id": str(uuid5(NAMESPACE_URL, "SIMULATED/environment")),
        "organization_id": str(uuid5(NAMESPACE_URL, "SIMULATED/organization")),
        "run_id": str(uuid5(NAMESPACE_URL, "SIMULATED/run")),
        "message_id": str(uuid5(NAMESPACE_URL, "SIMULATED/message")),
        "message_version": "1",
        "text": sample["markdown_text"],
        "next_part_index": 0,
    }
    result_ref = (ROOT / "design/lld/sample_dataset.json").as_uri()
    result = registry.decode_result(
        {
            "result_ref": result_ref,
            "schema_id": SCHEMA_ID,
            "schema_version": "1.0.0",
            "content": content,
        },
        result_ref=result_ref,
        schema_id=SCHEMA_ID,
        schema_version="1.0.0",
    )
    body = MessageContent.model_validate(result.content)
    assert body.text == sample["markdown_text"]
    assert body.next_part_index == 0


@pytest.mark.parametrize("content", ["", "任意字符串", {"text": "缺少范围"}])
def test_cumulative_body_rejects_untyped_content(content: JsonValue) -> None:
    schema = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    with pytest.raises(ValueError, match="MessageContent"):
        SchemaRegistry(schema).validate("MessageContent", content)
