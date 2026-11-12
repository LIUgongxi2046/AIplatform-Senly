from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from senly.contracts.native_models import DeviceCommand, ExecutionLease
from senly_device import Coordinator
from senly_device.coordinator import LocalSession, parameter_digest
from senly_device.simulation import SimulatedInputAdapter


def scenario(tmp_path: Path):
    coordinator = Coordinator(tmp_path / "device.sqlite")
    session = LocalSession(uuid4(), uuid4(), uuid4(), uuid4(), "SIMULATED-OS-1", uuid4())
    coordinator.bind(session, lambda: session)
    now = datetime.now(UTC)
    lease = ExecutionLease(
        lease_id=uuid4(),
        version="1",
        environment_id=session.environment_id,
        organization_id=session.organization_id,
        principal_id=session.principal_id,
        device_session_id=session.device_session_id,
        os_session_id=session.os_session_id,
        action_id=uuid4(),
        parameter_hash=parameter_digest({"operation": "SIMULATED"}),
        target_ref=session.target_ref,
        definition_version=uuid4(),
        fence="1",
        issued_at=now,
        expires_at=now + timedelta(minutes=1),
        revoked_at=None,
    )
    command = DeviceCommand(
        protocol_version="1.0.0",
        message_id=uuid4(),
        device_session_id=session.device_session_id,
        action_id=lease.action_id,
        deadline=lease.expires_at,
        run_id=uuid4(),
        step_id=uuid4(),
        lease_id=lease.lease_id,
        definition_version=lease.definition_version,
        parameter_hash=lease.parameter_hash,
        parameters={"operation": "SIMULATED"},
    )
    return coordinator, session, lease, command


def test_local_stop_without_cloud(tmp_path: Path) -> None:
    coordinator = Coordinator(tmp_path / "device.sqlite")
    result = coordinator.stop("00000000-0000-4000-8000-000000000001")
    assert result["cloud_delivery_state"] == "Pending"
    assert result["stopped_capabilities"] == ["input"]


def test_execute_duplicate_and_restart(tmp_path: Path) -> None:
    coordinator, session, lease, command = scenario(tmp_path)
    adapter = SimulatedInputAdapter()
    result = coordinator.execute(command, lease, adapter.execute)
    assert result["status"] == "Succeeded"
    assert coordinator.execute(command, lease, adapter.execute) == result
    restarted = Coordinator(tmp_path / "device.sqlite")
    with pytest.raises(PermissionError):
        restarted.execute(command, lease, adapter.execute)
    restarted.bind(session, lambda: session)
    assert restarted.execute(command, lease, adapter.execute) == result
    assert adapter.input_count == 1
    assert restarted.read(str(command.action_id), result["ownership"]) == result


@pytest.mark.parametrize(
    "field",
    [
        "principal_id",
        "environment_id",
        "organization_id",
        "target_ref",
        "os_session_id",
        "revoked_at",
        "expires_at",
        "fence",
        "parameter_hash",
    ],
)
def test_reject_invalid_lease(tmp_path: Path, field: str) -> None:
    coordinator, _, lease, command = scenario(tmp_path)
    adapter = SimulatedInputAdapter()
    values = {
        "principal_id": uuid4(),
        "environment_id": uuid4(),
        "organization_id": uuid4(),
        "target_ref": uuid4(),
        "os_session_id": "another-session",
        "revoked_at": datetime.now(UTC),
        "expires_at": datetime.now(UTC) - timedelta(seconds=1),
        "fence": "1",
        "parameter_hash": "a" * 64,
    }
    if field == "fence":
        coordinator.execute(command, lease, adapter.execute)
        command = command.model_copy(update={"action_id": uuid4()})
        lease = lease.model_copy(update={"action_id": command.action_id})
    with pytest.raises(PermissionError):
        coordinator.execute(
            command, lease.model_copy(update={field: values[field]}), adapter.execute
        )


@pytest.mark.parametrize("field", ["principal_id", "os_session_id", "target_ref", "status"])
def test_change_stops_next_input(tmp_path: Path, field: str) -> None:
    coordinator, session, lease, command = scenario(tmp_path)
    current = [session]
    coordinator.bind(session, lambda: current[0])
    lease = lease.model_copy(update={"issued_at": datetime.now(UTC)})
    adapter = SimulatedInputAdapter()

    def execute(before_input: Callable[[Callable[[], str]], str]) -> str:
        before_input(adapter.apply)
        values = {
            "principal_id": uuid4(),
            "os_session_id": "SIMULATED-OS-2",
            "target_ref": uuid4(),
            "status": "Locked",
        }
        current[0] = replace(session, **{field: values[field]})
        return before_input(adapter.apply)

    with pytest.raises(PermissionError):
        coordinator.execute(command, lease, execute)
    assert adapter.input_count == 1


def test_stop_and_concurrent_action(tmp_path: Path) -> None:
    coordinator, _, lease, command = scenario(tmp_path)
    adapter = SimulatedInputAdapter()

    def execute(before_input: Callable[[Callable[[], str]], str]) -> str:
        before_input(adapter.apply)
        other_action = uuid4()
        with pytest.raises(PermissionError):
            coordinator.execute(
                command.model_copy(update={"action_id": other_action}),
                lease.model_copy(update={"action_id": other_action, "fence": "2"}),
                adapter.execute,
            )
        coordinator.stop(str(uuid4()))
        return before_input(adapter.apply)

    with pytest.raises(PermissionError):
        coordinator.execute(command, lease, execute)
    assert adapter.input_count == 1


def test_same_action_cannot_change_original_run(tmp_path: Path) -> None:
    coordinator, _, lease, command = scenario(tmp_path)
    adapter = SimulatedInputAdapter()
    coordinator.execute(command, lease, adapter.execute)
    with pytest.raises(PermissionError):
        coordinator.execute(command.model_copy(update={"run_id": uuid4()}), lease, adapter.execute)


def test_signature_authentication() -> None:
    key = Ed25519PrivateKey.generate()
    signed_body = b'{"environment_mode":"SIMULATED"}'
    signature = key.sign(signed_body)
    key.public_key().verify(signature, signed_body)
    with pytest.raises(InvalidSignature):
        key.public_key().verify(signature, signed_body + b" ")


def test_restart_requires_new_authorization_for_unused_action(tmp_path: Path) -> None:
    _, session, lease, command = scenario(tmp_path)
    restarted = Coordinator(tmp_path / "device.sqlite")
    restarted.bind(session, lambda: session)
    adapter = SimulatedInputAdapter()
    with pytest.raises(PermissionError):
        restarted.execute(command, lease, adapter.execute)
    assert adapter.input_count == 0


def test_failed_adapter_preserves_unknown_and_prevents_replay(tmp_path: Path) -> None:
    coordinator, _, lease, command = scenario(tmp_path)

    def failing(_before_input: Callable[[Callable[[], str]], str]) -> str:
        raise RuntimeError("SIMULATED adapter unavailable")

    with pytest.raises(RuntimeError):
        coordinator.execute(command, lease, failing)
    adapter = SimulatedInputAdapter()
    original = coordinator.execute(command, lease, adapter.execute)
    assert original["status"] == "Unknown"
    assert original["result_ref"] is None
    assert adapter.input_count == 0


def test_parameter_digest_uses_public_jcs_number_representation() -> None:
    assert parameter_digest({"count": 1}) == parameter_digest({"count": 1.0})


def test_parameter_digest_rejects_unsafe_integer() -> None:
    with pytest.raises(ValueError):
        parameter_digest({"count": 9007199254740992})
