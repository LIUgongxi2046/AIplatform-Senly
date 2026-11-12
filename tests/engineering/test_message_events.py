import json
from copy import deepcopy
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import JsonValue
from senly.contracts.models import StreamEvent
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def registry() -> SchemaRegistry:
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    core = json.loads((ROOT / "design/lld/core.schema.json").read_text())
    return SchemaRegistry(shared, dependencies=[core])


def message_event(
    status: str, event_type: str = "message.updated"
) -> tuple[dict[str, JsonValue], dict[str, JsonValue], dict[str, JsonValue]]:
    identifier = str(uuid5(NAMESPACE_URL, "SIMULATED/message-event"))
    source = json.loads((ROOT / "design/lld/sample_dataset.json").read_text())[0]
    message: dict[str, JsonValue] = {
        "schema_version": "1.0.0",
        "message_id": identifier,
        "status": status,
        "content_ref": "SIMULATED/message-content/version/2",
        "reference_ids": [],
        "verified": status == "Completed",
        "summary": source["section_title"] if status == "Completed" else None,
        "next_part_index": 1,
    }
    body: dict[str, JsonValue] = {
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "run_id": identifier,
        "message_id": identifier,
        "message_version": "2",
        "text": source["markdown_text"],
        "next_part_index": 1,
    }
    envelope: dict[str, JsonValue] = {
        "result_ref": "SIMULATED/message/version/2",
        "schema_id": "urn:senly:lld:shared:1.0.0#/$defs/MessageResult",
        "schema_version": "1.0.0",
        "content": message,
    }
    content: dict[str, JsonValue] = {
        "result_ref": message["content_ref"],
        "schema_id": "urn:senly:lld:shared:1.0.0#/$defs/MessageContent",
        "schema_version": "1.0.0",
        "content": body,
    }
    event: dict[str, JsonValue] = {
        "schema_version": "1.0.0",
        "event_id": identifier,
        "event_type": event_type,
        "environment_id": identifier,
        "organization_id": identifier,
        "run_id": identifier,
        "sequence": "3",
        "cursor": "SIMULATED/cursor",
        "aggregate_version": "4",
        "occurred_at": "2026-11-11T00:00:00Z",
        "data": {
            "kind": "resource_changed",
            "resource_type": "message",
            "object_id": identifier,
            "version": "2",
            "result_ref": envelope["result_ref"],
        },
    }
    return event, envelope, content


@pytest.mark.parametrize("status", ["Streaming", "Completed", "Interrupted"])
def test_message_updated_reads_immutable_message_and_cumulative_content(
    status: str, registry: SchemaRegistry
) -> None:
    event, payload, body = message_event(status)
    message, content = registry.decode_message_event_result(
        StreamEvent.model_validate(event), payload, content_payload=body
    )
    assert message.status.value == status
    assert message.verified is (status == "Completed")
    assert content.message_version == "2"
    assert content.next_part_index == message.next_part_index == 1
    assert content.text in (ROOT / "design/HLD.md").read_text()


@pytest.mark.parametrize("status", ["Streaming", "Interrupted"])
def test_unfinished_messages_reject_completed_event(status: str, registry: SchemaRegistry) -> None:
    event, payload, body = message_event(status, "message.completed")
    with pytest.raises(ValueError, match="状态不一致"):
        registry.decode_message_event_result(
            StreamEvent.model_validate(event), payload, content_payload=body
        )


def test_completed_message_event_reads_verified_result(registry: SchemaRegistry) -> None:
    event, payload, body = message_event("Completed", "message.completed")
    message, _content = registry.decode_message_event_result(
        StreamEvent.model_validate(event), payload, content_payload=body
    )
    assert message.verified is True


@pytest.mark.parametrize(
    "field",
    [
        "environment_id",
        "organization_id",
        "run_id",
        "message_id",
        "message_version",
        "next_part_index",
    ],
)
def test_message_update_rejects_unrelated_body(field: str, registry: SchemaRegistry) -> None:
    event, payload, body = message_event("Interrupted")
    content = body["content"]
    assert isinstance(content, dict)
    content[field] = {"message_version": "3", "next_part_index": 2}.get(
        field, str(uuid5(NAMESPACE_URL, "SIMULATED/other"))
    )
    with pytest.raises(ValueError, match="不一致"):
        registry.decode_message_event_result(
            StreamEvent.model_validate(event), payload, content_payload=body
        )


@pytest.mark.parametrize("target", ["message", "body"])
@pytest.mark.parametrize("field", ["result_ref", "schema_id", "schema_version"])
def test_message_update_rejects_unbound_result(
    target: str, field: str, registry: SchemaRegistry
) -> None:
    event, payload, body = message_event("Interrupted")
    envelope = payload if target == "message" else body
    envelope[field] = {
        "schema_version": "2.0.0",
        "schema_id": "urn:senly:lld:shared:1.0.0#/$defs/UUID",
        "result_ref": "SIMULATED/unrelated",
    }[field]
    with pytest.raises(ValueError, match="不一致"):
        registry.decode_message_event_result(
            StreamEvent.model_validate(event), payload, content_payload=body
        )


@pytest.mark.parametrize("resource_type", ["step", "reference", "action", "usage", "audit"])
def test_message_updated_rejects_other_resource_types(
    resource_type: str, registry: SchemaRegistry
) -> None:
    event, _payload, _body = message_event("Interrupted")
    data = event["data"]
    assert isinstance(data, dict)
    data["resource_type"] = resource_type
    with pytest.raises(ValueError, match="StreamEvent"):
        registry.validate("StreamEvent", event)


@pytest.mark.parametrize("field,value", [("verified", True), ("summary", "SIMULATED")])
def test_interrupted_message_preserves_unverified_state(
    field: str, value: JsonValue, registry: SchemaRegistry
) -> None:
    _event, payload, _body = message_event("Interrupted")
    message = payload["content"]
    assert isinstance(message, dict)
    message[field] = value
    with pytest.raises(ValueError, match="MessageResult"):
        registry.validate("MessageResult", message)


def test_publication_registers_message_update(contract_bundle: ContractBundle) -> None:
    verify_publication(
        contract_bundle,
        ROOT,
        {"streamRun", "readResult"},
        set(),
        required_events={"message.updated", "message.completed"},
    )


def test_publication_rejects_unregistered_event(contract_bundle: ContractBundle) -> None:
    with pytest.raises(ValueError, match="未登记事件"):
        verify_publication(
            contract_bundle,
            ROOT,
            {"streamRun"},
            set(),
            required_events={"message.unregistered"},
        )


@pytest.mark.parametrize("definition", ["MessageResult", "MessageContent"])
def test_message_event_registration_requires_result_definitions(definition: str) -> None:
    shared = deepcopy(json.loads((ROOT / "design/lld/shared.schema.json").read_text()))
    del shared["$defs"][definition]
    with pytest.raises(ValueError, match="缺少Schema定义"):
        SchemaRegistry(shared).require_stream_events({"message.updated"})


def test_message_update_rejects_another_message_result(registry: SchemaRegistry) -> None:
    event, payload, body = message_event("Interrupted")
    message = payload["content"]
    assert isinstance(message, dict)
    message["message_id"] = str(uuid5(NAMESPACE_URL, "SIMULATED/other-message"))
    with pytest.raises(ValueError, match="事件对象不一致"):
        registry.decode_message_event_result(
            StreamEvent.model_validate(event), payload, content_payload=body
        )


def test_interruption_preserves_empty_cumulative_content(registry: SchemaRegistry) -> None:
    event, payload, body = message_event("Interrupted")
    message, content = payload["content"], body["content"]
    assert isinstance(message, dict) and isinstance(content, dict)
    message["next_part_index"] = content["next_part_index"] = 0
    content["text"] = ""
    original_payload, original_body = deepcopy(payload), deepcopy(body)
    notification = StreamEvent.model_validate(event)
    first = registry.decode_message_event_result(notification, payload, content_payload=body)
    second = registry.decode_message_event_result(notification, payload, content_payload=body)
    assert first == second
    assert first[0].verified is False
    assert first[1].text == ""
    assert payload == original_payload and body == original_body


def test_message_updated_rejects_delta_payload(registry: SchemaRegistry) -> None:
    event, _payload, _body = message_event("Interrupted")
    event["data"] = {
        "kind": "delta",
        "message_id": str(uuid5(NAMESPACE_URL, "SIMULATED/message-event")),
        "part_index": 1,
        "delta": "SIMULATED",
    }
    with pytest.raises(ValueError, match="StreamEvent"):
        registry.validate("StreamEvent", event)
