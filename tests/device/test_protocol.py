import json
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from senly.contracts.registry import SchemaRegistry
from senly_device.application import create_application
from senly_device.protocol import NativeProtocol
from senly_device.simulation import SimulatedInputAdapter
from test_coordinator import scenario


def protocol_scenario(tmp_path: Path):
    coordinator, session, lease, command = scenario(tmp_path)
    root = Path(__file__).parents[2]
    documents = [
        json.loads((root / "design/lld" / name).read_text())
        for name in [
            "native.schema.json",
            "shared.schema.json",
            "core.schema.json",
            "metering.schema.json",
        ]
    ]
    registry = SchemaRegistry(documents[0], documents[1:])
    key = Ed25519PrivateKey.generate()
    protocol = NativeProtocol(
        registry, coordinator, frozenset({"senly://desktop"}), key.public_key()
    )
    adapter = SimulatedInputAdapter()
    body = json.dumps(
        {"command": command.model_dump(mode="json"), "lease": lease.model_dump(mode="json")}
    ).encode()
    return protocol, key, adapter, body, session


def test_signed_command_enters_actual_coordinator(tmp_path: Path) -> None:
    protocol, key, adapter, body, _ = protocol_scenario(tmp_path)
    result = protocol.execute(body, key.sign(body), adapter.execute)
    assert result["status"] == "Succeeded"
    assert protocol.execute(body, key.sign(body), adapter.execute) == result
    assert adapter.input_count == 1
    with pytest.raises(InvalidSignature):
        protocol.execute(body + b" ", key.sign(body), adapter.execute)


@pytest.mark.parametrize(
    "change", ["origin", "version", "method", "session", "deadline", "parameters", "extra"]
)
def test_native_message_rejection(tmp_path: Path, change: str) -> None:
    protocol, _, _, body, session = protocol_scenario(tmp_path)
    command = json.loads(body)["command"]
    payload = {
        key: command[key]
        for key in ["protocol_version", "message_id", "device_session_id", "action_id", "deadline"]
    }
    payload.update(method="getSessionStatus", parameters={})
    origin = "senly://desktop"
    if change == "origin":
        origin = "https://untrusted.invalid"
    elif change == "version":
        payload["protocol_version"] = "0.0.1"
    elif change == "method":
        payload["method"] = "shell"
    elif change == "session":
        payload["device_session_id"] = str(uuid4())
    elif change == "deadline":
        payload["deadline"] = "2020-01-01T00:00:00Z"
    elif change == "parameters":
        payload["parameters"] = {"reason": "invalid for status"}
    else:
        payload["principal_id"] = str(session.principal_id)
    with pytest.raises((ValueError, PermissionError)):
        protocol.request(payload, origin)


def test_native_http_entry_and_result_reread(tmp_path: Path) -> None:
    protocol, _, adapter, body, session = protocol_scenario(tmp_path)
    command = json.loads(body)["command"]
    payload = {
        key: command[key]
        for key in ["protocol_version", "message_id", "device_session_id", "action_id", "deadline"]
    }
    payload.update(method="getSessionStatus", parameters={})
    with TestClient(create_application(protocol, adapter.execute)) as client:
        response = client.post(
            "/native", json=payload, headers={"X-Native-Origin": "senly://desktop"}
        )
        assert response.status_code == 200
        result = client.get(
            "/results/" + response.json()["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()
        assert result["principal_id"] == str(session.principal_id)
        payload.update(method="stopInput", parameters={"reason": "SIMULATED independent stop"})
        stopped = client.post(
            "/native", json=payload, headers={"X-Native-Origin": "senly://desktop"}
        )
        assert stopped.status_code == 200
        stopped_result = client.get(
            "/results/" + stopped.json()["result_ref"],
            headers={"X-Device-Session": str(session.device_session_id)},
        ).json()
        assert stopped_result["cloud_delivery_state"] == "Pending"
        assert stopped_result["stopped_capabilities"] == ["input"]
        assert client.post("/invalidate").json() == {"invalidated": True}
    assert adapter.input_count == 0


def test_event_subscription_replays_persistent_stop(tmp_path: Path) -> None:
    protocol, _, adapter, body, session = protocol_scenario(tmp_path)
    subscription = protocol.coordinator.subscribe(None)
    command = json.loads(body)["command"]
    payload = {
        key: command[key]
        for key in ["protocol_version", "message_id", "device_session_id", "action_id", "deadline"]
    }
    payload.update(method="stopInput", parameters={"reason": "SIMULATED event"})
    with TestClient(create_application(protocol, adapter.execute)) as client:
        response = client.post(
            "/native", json=payload, headers={"X-Native-Origin": "senly://desktop"}
        )
        assert response.status_code == 200
        events = client.get("/events/" + subscription["subscription_id"]).json()
        assert events[0]["event_type"] == "input.stopped"
        assert events[0]["device_session_id"] == str(session.device_session_id)
        assert events[0]["deadline"] == payload["deadline"]
        resumed = protocol.coordinator.subscribe(events[0]["cursor"])
        assert protocol.coordinator.events(resumed["subscription_id"]) == []
        assert protocol.coordinator.events(subscription["subscription_id"]) == events
