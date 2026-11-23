import json
from pathlib import Path

import pytest
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_delivery_job_preserves_scope_and_omits_session_credentials() -> None:
    personal = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(personal, dependencies=[shared])
    registry.require_definitions(["NotificationDeliveryInput", "NotificationDeliveryResult"])
    identifier = "00000000-0000-4000-8000-000000000001"
    delivery: dict[str, JsonValue] = {
        "notification_id": identifier,
        "attempt_id": identifier,
        "channel": "WORKBENCH",
    }
    registry.validate("NotificationDeliveryInput", delivery)
    for field in ("session_digest", "recipient_session_ref", "source_request_ref", "receiver_id"):
        with pytest.raises(ValueError):
            registry.validate("NotificationDeliveryInput", {**delivery, field: identifier})
    result: dict[str, JsonValue] = {
        **delivery,
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "run_id": identifier,
        "step_id": identifier,
        "job_id": identifier,
        "receiver_id": identifier,
        "status": "Unknown",
        "sent_at": None,
        "error": None,
    }
    registry.validate("NotificationDeliveryResult", result)
    with pytest.raises(ValueError):
        registry.validate("NotificationDeliveryResult", {**result, "status": "Sent"})
    with pytest.raises(ValueError):
        registry.validate("NotificationDeliveryResult", {**result, "status": "Delivered"})
    sent = {**result, "status": "Sent", "sent_at": "2026-11-18T00:00:00Z"}
    registry.validate("NotificationDeliveryResult", sent)


def test_workbench_delivery_preserves_attempt_and_independent_receipt() -> None:
    personal = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(personal, dependencies=[shared])
    registry.require_definitions(
        [
            "NotificationDeliveryEvent",
            "NotificationDeliveryAcknowledgeInput",
            "NotificationDeliveryAttemptView",
        ]
    )
    identifier = "00000000-0000-4000-8000-000000000001"
    event: dict[str, JsonValue] = {
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "notification_id": identifier,
        "receiver_id": identifier,
        "attempt_id": identifier,
        "channel": "WORKBENCH",
        "displayed_revision": "1",
        "source_request_ref": identifier,
    }
    registry.validate("NotificationDeliveryEvent", event)
    confirmation: dict[str, JsonValue] = {
        "attempt_id": identifier,
        "displayed_revision": "1",
        "source_request_ref": identifier,
    }
    registry.validate("NotificationDeliveryAcknowledgeInput", confirmation)
    for field in ("session_digest", "content", "read_state", "receiver_id", "received_at"):
        with pytest.raises(ValueError):
            registry.validate(
                "NotificationDeliveryAcknowledgeInput", {**confirmation, field: identifier}
            )
    with pytest.raises(ValueError):
        registry.validate("NotificationDeliveryEvent", {**event, "session_digest": "a" * 64})
    attempt: dict[str, JsonValue] = {
        name: value
        for name, value in event.items()
        if name not in {"schema_version", "displayed_revision"}
    }
    attempt.update(
        {
            "status": "Sending",
            "started_at": "2026-11-18T00:00:00Z",
            "finished_at": None,
            "error": None,
        }
    )
    registry.validate("NotificationDeliveryAttemptView", attempt)
    registry.validate(
        "NotificationDeliveryAttemptView",
        {**attempt, "status": "Unknown", "source_request_ref": None},
    )
    registry.validate(
        "NotificationDeliveryAttemptView",
        {**attempt, "status": "Sent", "source_request_ref": None},
    )


def test_notification_delivery_api_preserves_append_and_stream_semantics() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/personal.resources.json").read_text()
    )
    paths = api.to_openapi()["paths"]
    stream = paths["/api/v1/notifications/stream"]["get"]
    media = stream["responses"]["200"]["content"]["text/event-stream"]
    assert media["x-event-schema"]["$ref"].endswith("#/$defs/NotificationDeliveryEvent")
    assert media["x-event-name"] == "notification.delivery"
    assert "requestBody" not in stream
    scope_parameters = {
        parameter["name"]: parameter["schema"]["$ref"]
        for parameter in stream["parameters"]
        if parameter["in"] == "query"
    }
    assert scope_parameters == {
        "scope_id": "urn:senly:lld:personal:1.0.0#/$defs/PersonalId",
        "scope_version": "urn:senly:lld:personal:1.0.0#/$defs/PersonalVersion",
    }
    confirmation = paths["/api/v1/notifications/{id}/delivery-receipts"]["post"]
    headers = {parameter["$ref"] for parameter in confirmation["parameters"]}
    assert "#/components/parameters/IdempotencyKey" in headers
    assert "#/components/parameters/IfMatch" not in headers
    assert confirmation["x-required-readback"] == "listNotificationReceipts"
    assert confirmation["responses"]["201"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("#/$defs/NotificationDeliveryReceipt")
    assert "headers" not in confirmation["responses"]["201"]
    attempt_path = paths["/api/v1/notifications/{id}/delivery-attempts/{attempt_id}"]
    assert attempt_path["parameters"][1]["name"] == "attempt_id"
    assert attempt_path["parameters"][1]["required"] is True
    assert attempt_path["get"]["x-permission"] == "notification.read_receipts"
    assert attempt_path["get"]["parameters"] == []


@pytest.mark.parametrize("operation", ["missingReceipt", "acknowledgeNotificationDelivery"])
def test_delivery_receipt_readback_requires_registered_read(operation: str) -> None:
    catalog = json.loads((ROOT / "services/platform/openapi/personal.resources.json").read_text())
    notifications = next(
        resource for resource in catalog["resources"] if resource["name"] == "notifications"
    )
    confirmation = next(
        command for command in notifications["commands"] if command["name"] == "delivery-receipts"
    )
    confirmation["readback_operation_id"] = operation
    with pytest.raises(ValueError, match="回读operation_id"):
        ResourceApi.model_validate(catalog)
