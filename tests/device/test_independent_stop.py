import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient
from senly_device.application import create_application
from test_protocol import protocol_scenario


def test_stop_is_independent_of_busy_adapter_and_cloud(tmp_path: Path) -> None:
    protocol, key, adapter, body, _ = protocol_scenario(tmp_path)
    entered = Event()
    resume = Event()

    def busy(before_input: Callable[[Callable[[], str]], str]) -> str:
        before_input(adapter.apply)
        entered.set()
        assert resume.wait(5)
        return before_input(adapter.apply)

    command = json.loads(body)["command"]
    payload = {
        field: command[field]
        for field in [
            "protocol_version",
            "message_id",
            "device_session_id",
            "action_id",
            "deadline",
        ]
    }
    payload.update(method="stopInput", parameters={"reason": "SIMULATED offline stop"})
    with TestClient(create_application(protocol, busy)) as client, ThreadPoolExecutor() as pool:
        execution = pool.submit(
            client.post,
            "/execute",
            content=body,
            headers={"X-Command-Signature": key.sign(body).hex()},
        )
        assert entered.wait(5)
        stopped = client.post(
            "/native", json=payload, headers={"X-Native-Origin": "senly://desktop"}
        )
        assert stopped.status_code == 200
        resume.set()
        with pytest.raises(PermissionError):
            execution.result(timeout=5)
    assert adapter.input_count == 1
