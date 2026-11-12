import json
import socket
import time
from threading import Thread
from typing import cast
from uuid import UUID, uuid4

import httpx
import uvicorn
from fastapi import FastAPI
from httpx_sse import connect_sse
from senly.runtime.messages import MessageWriter
from senly.runtime.results import RunScope
from test_runtime_api import grant, runtime_client

from tests.security.test_request_identity import IdentityEnvironment


def test_authenticated_sse_delta_cancel_and_reconnect_reads_original_events(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-sse-create",
    }
    created = client.post(
        "/api/v1/runs", json=request.model_dump(mode="json", exclude_unset=True), headers=headers
    )
    assert created.status_code == 202
    run = created.json()
    run_id = UUID(run["run_id"])
    scope = RunScope(UUID(run["environment_id"]), UUID(run["organization_id"]), run_id)
    service.activate(scope, int(run["version"]), authorized=True)
    message_id = uuid4()
    grant(environment, run_id, "run.read")
    grant(environment, run_id, "run.cancel")
    grant(environment, message_id, "result.read")
    snapshot = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
    for pointer in snapshot["resources"]:
        grant(environment, UUID(pointer["object_id"]), "result.read")
    snapshot = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
    start_cursor = snapshot["run"]["cursor"]
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(cast(FastAPI, client.app), access_log=False, log_level="error")
    )
    thread = Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            transport=httpx.HTTPTransport(retries=0),
            timeout=10,
        ) as network:
            connected_at = time.monotonic()
            with connect_sse(
                network,
                "GET",
                f"/api/v1/runs/{run_id}/events",
                params={"cursor": start_cursor},
                headers=headers,
            ) as initial:
                assert initial.response.status_code == 200
                assert time.monotonic() - connected_at < 2
            unchanged = network.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
            assert unchanged["run"]["version"] == snapshot["run"]["version"]
            assert unchanged["run"]["snapshot_sequence"] == snapshot["run"]["snapshot_sequence"]
            MessageWriter(service.stream).append(
                scope, message_id, 0, "SIMULATED中文🌏", int(snapshot["run"]["version"])
            )
            with connect_sse(
                network,
                "GET",
                f"/api/v1/runs/{run_id}/events",
                params={"cursor": start_cursor},
                headers=headers,
            ) as source:
                assert source.response.status_code == 200
                received = next(source.iter_sse())
                event = json.loads(received.data)
                assert received.event == "message.delta"
                assert event["data"]["delta"] == "SIMULATED中文🌏"
                current = network.get(f"/api/v1/runs/{run_id}", headers=headers).json()
                assert event["aggregate_version"] == current["version"]
                cancelled = network.post(
                    f"/api/v1/runs/{run_id}/cancel",
                    json={
                        "reason": "SIMULATED接收增量后立即取消",
                        "expected_version": event["aggregate_version"],
                    },
                    headers={**headers, "Idempotency-Key": "SIMULATED-sse-cancel"},
                )
                assert cancelled.status_code == 200
                assert cancelled.json()["run"]["execution_state"] == "Cancelled"
            with connect_sse(
                network,
                "GET",
                f"/api/v1/runs/{run_id}/events",
                params={"cursor": event["cursor"]},
                headers={**headers, "Last-Event-ID": received.id},
            ) as resumed:
                assert resumed.response.status_code == 200
                remaining = [json.loads(item.data) for item in resumed.iter_sse()]
            assert remaining[-1]["event_type"] == "run.finished"
            assert all(item["event_type"] != "message.delta" for item in remaining)
            final = network.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
            message_pointer = next(
                item for item in final["resources"] if item["resource_type"] == "message"
            )
            message_response = network.get(
                f"/api/v1/results/{message_pointer['result_ref']}", headers=headers
            )
            assert message_response.status_code == 200
            result = message_response.json()["content"]
            assert result["status"] == "Interrupted"
            assert result["verified"] is False
            body_response = network.get(f"/api/v1/results/{result['content_ref']}", headers=headers)
            assert body_response.status_code == 200
            assert body_response.json()["content"]["text"] == "SIMULATED中文🌏"
            revoked = environment.identity.model_copy(
                update={
                    "grants": tuple(
                        item
                        for item in environment.identity.grants
                        if item.resource_id != message_id
                    ),
                    "policy_version": str(int(environment.identity.policy_version) + 1),
                }
            )
            environment.identity = revoked
            environment.store.put_identity(revoked)
            assert (
                network.get(
                    f"/api/v1/results/{message_pointer['result_ref']}", headers=headers
                ).status_code
                == 403
            )
            assert (
                network.get(f"/api/v1/results/{result['content_ref']}", headers=headers).status_code
                == 403
            )
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        client.close()
        service.engine.dispose()
    assert not thread.is_alive()
