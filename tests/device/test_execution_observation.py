import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient
from senly.contracts.native_models import DeviceCommand, ExecutionLease
from senly_device.application import create_application
from senly_device.coordinator import Coordinator, LocalSession
from senly_device.protocol import NativeProtocol
from senly_device.simulation import SimulatedInputAdapter
from test_coordinator import scenario
from test_protocol import protocol_scenario


def test_stop_during_current_observation_prevents_the_next_input(tmp_path: Path) -> None:
    coordinator, session, lease, command = scenario(tmp_path)
    observing = Event()
    release_observation = Event()
    observations = 0

    def observe() -> LocalSession:
        nonlocal observations
        observations += 1
        if observations == 3:
            observing.set()
            assert release_observation.wait(5)
        return session

    coordinator.bind(session, observe)
    # 重新绑定后需要当前会话的新授权，保留原消息归属。
    lease = lease.model_copy(update={"issued_at": datetime.now(UTC)})
    adapter = SimulatedInputAdapter()
    with ThreadPoolExecutor(max_workers=2) as workers:
        executing = workers.submit(coordinator.execute, command, lease, adapter.execute)
        try:
            assert observing.wait(5)
            assert coordinator.lease_id == str(lease.lease_id)
            stopping = workers.submit(coordinator.stop, str(command.action_id))
            deadline = time.monotonic() + 5
            while coordinator.lease_id is not None and time.monotonic() < deadline:
                time.sleep(0.001)
            assert coordinator.lease_id is None
        finally:
            release_observation.set()
        with pytest.raises(PermissionError):
            executing.result(timeout=5)
        assert stopping.result(timeout=5)["stopped_capabilities"] == ["input"]
    assert adapter.input_count == 0


def test_local_stop_remains_available_when_current_authority_is_unreachable(tmp_path: Path) -> None:
    original, key, adapter, body, session = protocol_scenario(tmp_path)

    def unavailable() -> None:
        raise ConnectionError("SIMULATED当前身份服务无法连接")

    coordinator = Coordinator(tmp_path / "offline.sqlite", authorize_session=unavailable)
    coordinator.bind(session, lambda: session)
    protocol = NativeProtocol(
        original.registry, coordinator, frozenset({"senly://desktop"}), key.public_key()
    )
    command = json.loads(body)["command"]
    payload = {
        name: command[name]
        for name in ("protocol_version", "message_id", "device_session_id", "action_id", "deadline")
    }
    payload.update(method="stopInput", parameters={"reason": "SIMULATED独立本地停止"})
    with TestClient(create_application(protocol, adapter.execute)) as client:
        stopped = client.post(
            "/native", json=payload, headers={"X-Native-Origin": "senly://desktop"}
        )
        assert stopped.status_code == 200
        assert stopped.json()["status"] == "Succeeded"
        assert coordinator.lease_id is None
        with pytest.raises(ConnectionError, match="当前身份服务无法连接"):
            client.get(
                "/results/" + stopped.json()["result_ref"],
                headers={"X-Device-Session": str(session.device_session_id)},
            )
    assert adapter.input_count == 0


def test_current_authority_rejection_prevents_local_input(tmp_path: Path) -> None:
    _, session, lease, command = scenario(tmp_path)

    def authorize(_command: DeviceCommand, _lease: ExecutionLease) -> None:
        raise PermissionError("SIMULATED当前执行授权已经撤销")

    coordinator = Coordinator(tmp_path / "authorized.sqlite", authorize=authorize)
    coordinator.bind(session, lambda: session)
    lease = lease.model_copy(update={"issued_at": datetime.now(UTC)})
    adapter = SimulatedInputAdapter()
    with pytest.raises(PermissionError, match="当前执行授权已经撤销"):
        coordinator.execute(command, lease, adapter.execute)
    assert adapter.input_count == 0
