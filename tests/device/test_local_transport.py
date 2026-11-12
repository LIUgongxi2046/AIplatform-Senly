import json
import os
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread
from uuid import uuid4

import uvicorn
from senly_device.application import create_application
from senly_device.server import create_listener
from test_protocol import protocol_scenario


def test_native_host_and_desktop_transport_use_local_service(tmp_path: Path) -> None:
    protocol, _, adapter, body, session = protocol_scenario(tmp_path)
    socket_directory = Path(".s")
    socket_directory.mkdir(mode=0o700, exist_ok=True)
    socket_path = socket_directory / ("native-test-" + uuid4().hex + ".sock")
    listener = create_listener(socket_path)
    server = uvicorn.Server(
        uvicorn.Config(
            create_application(protocol, adapter.execute), access_log=False, log_level="error"
        )
    )
    thread = Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        assert socket_path.stat().st_mode & 0o777 == 0o600
        command = json.loads(body)["command"]
        payload = {
            key: command[key]
            for key in [
                "protocol_version",
                "message_id",
                "device_session_id",
                "action_id",
                "deadline",
            ]
        }
        payload.update(method="getSessionStatus", parameters={})
        encoded = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys,nativemessaging; nativemessaging.send_message_raw(sys.stdin.read())",
            ],
            input=json.dumps(payload).encode(),
            capture_output=True,
            check=True,
        ).stdout
        environment = dict(os.environ)
        environment["PYTHONPATH"] = os.pathsep.join(
            [
                str(Path("services/device-executor").resolve()),
                str(Path("services/platform/src").resolve()),
            ]
        )
        environment["SENLY_NATIVE_SOCKET"] = str(socket_path)
        environment["SENLY_NATIVE_ORIGINS"] = json.dumps(["senly://desktop"])
        response = subprocess.run(
            [sys.executable, "-m", "senly_device.native_host", "senly://desktop"],
            input=encoded,
            capture_output=True,
            env=environment,
            check=True,
        )
        decoded = subprocess.run(
            [
                sys.executable,
                "-c",
                "import json,nativemessaging; print(json.dumps(nativemessaging.get_message()))",
            ],
            input=response.stdout,
            capture_output=True,
            check=True,
        )
        receipt = json.loads(decoded.stdout)
        assert receipt["message_id"] == payload["message_id"]
        assert receipt["deadline"] == payload["deadline"]
        assert protocol.coordinator.read_result(
            receipt["result_ref"], str(session.device_session_id)
        )["principal_id"] == str(session.principal_id)
        script = (
            "import {localExecutor} from './apps/desktop/src/executor.ts';"
            "let data=''; for await (const chunk of process.stdin) data+=chunk;"
            "const response=await localExecutor(process.argv[1]).request(JSON.parse(data));"
            "console.log(JSON.stringify(response));"
        )
        desktop = subprocess.run(
            [
                "node",
                "--experimental-strip-types",
                "--input-type=module",
                "-e",
                script,
                str(socket_path),
            ],
            input=json.dumps(payload).encode(),
            capture_output=True,
            check=True,
        )
        assert json.loads(desktop.stdout)["message_id"] == payload["message_id"]
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
        socket_path.unlink()
    assert not thread.is_alive()
    assert protocol.coordinator.session is None
    assert adapter.input_count == 0
