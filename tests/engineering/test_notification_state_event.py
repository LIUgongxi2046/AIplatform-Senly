import json
from pathlib import Path

import pytest
from pydantic import JsonValue
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]


def test_notification_state_event_preserves_version_and_actual_delivery_state() -> None:
    personal = json.loads((ROOT / "design/lld/personal.schema.json").read_text())
    shared = json.loads((ROOT / "design/lld/shared.schema.json").read_text())
    registry = SchemaRegistry(personal, dependencies=[shared])
    registry.require_definitions(["NotificationStateEvent"])
    identifier = "00000000-0000-4000-8000-000000000001"
    event: dict[str, JsonValue] = {
        "schema_version": "1.0.0",
        "environment_id": identifier,
        "organization_id": identifier,
        "event_id": identifier,
        "notification_id": identifier,
        "attempt_id": identifier,
        "receiver_id": identifier,
        "channel": "WORKBENCH",
        "message_version": "2",
        "event_type": "notification.sent",
        "delivery_status": "Sent",
        "occurred_at": "2026-11-18T00:00:00Z",
        "audit_ref": identifier,
    }
    registry.validate("NotificationStateEvent", event)
    for event_type, status in (
        ("notification.send_unknown", "Unknown"),
        ("notification.delivered", "Delivered"),
    ):
        registry.validate(
            "NotificationStateEvent", {**event, "event_type": event_type, "delivery_status": status}
        )
    for event_type in ("notification.message.create", "notification.read"):
        registry.validate(
            "NotificationStateEvent",
            {**event, "attempt_id": None, "event_type": event_type, "delivery_status": "Deferred"},
        )
    for field, value in (
        ("attempt_id", None),
        ("message_version", "0"),
        ("delivery_status", "Delivered"),
        ("audit_ref", None),
        ("source_request_ref", identifier),
        ("content", "SIMULATED正文"),
    ):
        with pytest.raises(ValueError):
            registry.validate("NotificationStateEvent", {**event, field: value})
