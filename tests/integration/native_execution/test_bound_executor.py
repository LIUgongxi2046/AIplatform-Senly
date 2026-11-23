import base64
import importlib
import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread
from typing import cast
from uuid import UUID, uuid4

import httpx2 as httpx
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from pydantic import SecretStr
from senly.contracts.models import CreateRunRequest
from senly.contracts.native_models import DeviceCommand, ExecutionLease
from senly.contracts.registry import SchemaRegistry
from senly.contracts.signing import parameter_digest
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityService
from senly.native_execution import PlatformExecutionAuthority
from senly.runtime.admission import SimulatedManifestProvider
from senly.runtime.results import RunScope
from senly.runtime.service import RunService
from senly_device.binding import BoundDeviceExecutor, OSObservation, create_bound_executor
from senly_device.server import create_listener
from senly_device.simulation import (
    SimulatedCommandSource,
    SimulatedInputAdapter,
    SimulatedOSObserver,
)

from tests.security.test_request_identity import IdentityEnvironment

type ScenarioFactory = Callable[
    [], tuple[RunService, SimulatedManifestProvider, TrustedExecutionContext, CreateRunRequest]
]


@dataclass
class BoundScenario:
    environment: IdentityEnvironment
    runs: RunService
    authority: PlatformExecutionAuthority
    executor: BoundDeviceExecutor
    adapter: SimulatedInputAdapter
    observer: SimulatedOSObserver
    commands: SimulatedCommandSource
    command: DeviceCommand
    lease: ExecutionLease


@pytest.fixture
def bound(environment: IdentityEnvironment, tmp_path: Path) -> Iterator[BoundScenario]:
    module = importlib.import_module("tests.acceptance.S008-FR12.test_run_service")
    scenario = cast(ScenarioFactory, module.scenario)
    runs, _, _, create_request = scenario()
    identity = IdentityService(environment.settings, environment.store, environment.http_client)
    actor = identity.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
    )
    organization_id = environment.identity.memberships[0].organization_id
    device_session_id, action_id, target_ref = uuid4(), uuid4(), uuid4()

    def grant(resource_id: UUID, action: str) -> None:
        now = datetime.now(UTC)
        record = environment.identity
        permission = ResourceGrant(
            environment_id=record.environment_id,
            organization_id=organization_id,
            resource_id=resource_id,
            action=action,
            purpose=create_request.purpose,
            grant_id=uuid4(),
            approval_ref=uuid4(),
            valid_from=now - timedelta(minutes=1),
            valid_until=now + timedelta(hours=1),
            revoked_at=None,
        )
        environment.identity = record.model_copy(
            update={
                "grants": (*record.grants, permission),
                "policy_version": str(int(record.policy_version) + 1),
            }
        )
        environment.store.put_identity(environment.identity)

    def context(resource_id: UUID, action: str) -> TrustedExecutionContext:
        return identity.authorize(
            actor,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization_id,
                resource_id=resource_id,
                action=action,
                purpose=create_request.purpose,
            ),
        )

    grant(create_request.application_id, "application.run")
    run = runs.create(
        context(create_request.application_id, "application.run"), create_request, str(uuid4())
    )
    grant(run.run_id, "run.read")
    grant(run.run_id, "run.cancel")
    grant(device_session_id, "desktop_session.read")
    grant(action_id, "desktop.execute")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    run = runs.activate(scope, int(run.version), authorized=True)
    job = runs.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert job is not None
    now = datetime.now(UTC)
    credential_ref, consumer_id = uuid4(), uuid4()
    key = Ed25519PrivateKey.generate()
    secrets = SimulatedSecretProvider(
        consumer_id,
        (
            SecretVersion(
                credential_ref=credential_ref,
                version_id=uuid4(),
                environment_id=run.environment_id,
                consumer_ids=frozenset({consumer_id}),
                purpose="native.command.sign",
                valid_from=now - timedelta(minutes=1),
                valid_until=now + timedelta(hours=1),
                revoked_at=None,
                value=SecretStr(base64.b64encode(key.private_bytes_raw()).decode("ascii")),
            ),
        ),
    )
    commands = SimulatedCommandSource()
    authority = PlatformExecutionAuthority(
        identity,
        actor,
        runs,
        commands,
        secrets,
        credential_ref,
        organization_id,
        device_session_id,
        create_request.purpose,
    )
    root = Path(__file__).resolve().parents[3]
    documents = [
        json.loads((root / "design/lld" / name).read_text())
        for name in (
            "native.schema.json",
            "shared.schema.json",
            "core.schema.json",
            "metering.schema.json",
        )
    ]
    registry = SchemaRegistry(documents[0], documents[1:])
    observer = SimulatedOSObserver(OSObservation("SIMULATED-C07-current-OS", target_ref))
    adapter = SimulatedInputAdapter()
    executor = create_bound_executor(
        tmp_path / "device.sqlite",
        registry,
        authority,
        authority.public_key,
        observer,
        frozenset({"senly://desktop"}),
        adapter.execute,
    )
    now = datetime.now(UTC)
    lease = ExecutionLease(
        lease_id=uuid4(),
        version="1",
        environment_id=run.environment_id,
        organization_id=organization_id,
        principal_id=authority.principal_id,
        device_session_id=device_session_id,
        os_session_id=observer.current.os_session_id,
        action_id=action_id,
        parameter_hash=parameter_digest({"operation": "SIMULATED"}),
        target_ref=target_ref,
        definition_version=uuid4(),
        fence="1",
        issued_at=now,
        expires_at=now + timedelta(minutes=1),
        revoked_at=None,
    )
    command = DeviceCommand(
        protocol_version="1.0.0",
        message_id=uuid4(),
        device_session_id=device_session_id,
        action_id=action_id,
        deadline=lease.expires_at,
        run_id=run.run_id,
        step_id=job.step_id,
        lease_id=lease.lease_id,
        definition_version=lease.definition_version,
        parameter_hash=lease.parameter_hash,
        parameters={"operation": "SIMULATED"},
    )
    commands.register(command, lease)
    try:
        yield BoundScenario(
            environment, runs, authority, executor, adapter, observer, commands, command, lease
        )
    finally:
        executor.protocol.coordinator.invalidate()
        runs.engine.dispose()


def test_trusted_employee_and_original_run_enter_the_native_http_service(
    bound: BoundScenario,
) -> None:
    signed = bound.authority.sign(bound.command.action_id)
    headers = {"X-Command-Signature": signed.signature.hex()}
    with TestClient(bound.executor.application) as client:
        result = client.post("/execute", content=signed.body, headers=headers)
        assert result.status_code == 200
        assert result.json()["status"] == "Succeeded"
        assert client.post("/execute", content=signed.body, headers=headers).json() == result.json()
    assert bound.adapter.input_count == 1


def test_bound_service_and_desktop_consume_current_identity_through_unix_socket(
    bound: BoundScenario,
    tmp_path: Path,
) -> None:
    directory = Path(".s")
    directory.mkdir(mode=0o700, exist_ok=True)
    socket_path = directory / ("bound-" + uuid4().hex + ".sock")
    listener = create_listener(socket_path)
    server = uvicorn.Server(
        uvicorn.Config(bound.executor.application, access_log=False, log_level="error")
    )
    thread = Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        assert socket_path.stat().st_mode & 0o777 == 0o600
        signed = bound.authority.sign(bound.command.action_id)
        transport = httpx.HTTPTransport(uds=str(socket_path), retries=0)
        with httpx.Client(transport=transport, base_url="http://localhost", timeout=10) as client:
            response = client.post(
                "/execute",
                content=signed.body,
                headers={"X-Command-Signature": signed.signature.hex()},
            )
            response.raise_for_status()
            assert response.json()["status"] == "Succeeded"
            repeated = client.post(
                "/execute",
                content=signed.body,
                headers={"X-Command-Signature": signed.signature.hex()},
            )
            repeated.raise_for_status()
            assert repeated.json() == response.json()
        payload = bound.command.model_dump(
            mode="json", include={"protocol_version", "device_session_id", "action_id", "deadline"}
        )
        payload.update(message_id=str(uuid4()), method="getSessionStatus", parameters={})
        script = (
            "import {localExecutor} from './apps/desktop/dist/executor.js';"
            "let body=''; for await(const chunk of process.stdin) body+=chunk;"
            "console.log(JSON.stringify(await localExecutor(process.argv[1])"
            ".request(JSON.parse(body))));"
        )
        desktop = subprocess.run(
            ["node", "--input-type=module", "-e", script, str(socket_path)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        receipt = json.loads(desktop.stdout)
        assert receipt["message_id"] == payload["message_id"]
        stored = bound.executor.protocol.coordinator.read_result(
            receipt["result_ref"], str(bound.command.device_session_id)
        )
        assert stored["principal_id"] == str(bound.authority.principal_id)
        assert bound.adapter.input_count == 1
        payload_file = tmp_path / "native-request.json"
        payload_file.write_text(json.dumps(payload), encoding="utf-8")
        payload_file.chmod(0o600)
        environment = dict(os.environ)
        environment.pop("ELECTRON_RUN_AS_NODE", None)
        electron = subprocess.run(
            [
                "node_modules/.bin/electron",
                "tests/device/electron-runtime.mjs",
                str(socket_path.resolve()),
                str(Path("tests/device/renderer.html").resolve()),
                str(payload_file),
            ],
            env=environment,
            capture_output=True,
            text=True,
            timeout=45,
        )
        (tmp_path / "electron-result.json").write_text(electron.stdout, encoding="utf-8")
        (tmp_path / "electron-runtime.log").write_text(electron.stderr, encoding="utf-8")
        assert electron.returncode == 0, electron.stdout + electron.stderr
        receipt = json.loads(electron.stdout)
        assert receipt["electron_version"] == "45.2.3"
        assert receipt["renderer_isolated"] is True
        assert receipt["current_session_received"] is True
        assert receipt["visible"] is False
        assert bound.executor.protocol.coordinator.session is None
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        socket_path.unlink()
    assert not thread.is_alive()
    assert bound.executor.protocol.coordinator.session is None


def test_current_revocation_rejects_an_already_signed_command(bound: BoundScenario) -> None:
    signed = bound.authority.sign(bound.command.action_id)
    record = bound.environment.identity
    updated = record.model_copy(
        update={"enabled": False, "policy_version": str(int(record.policy_version) + 1)}
    )
    bound.environment.store.put_identity(updated)
    with pytest.raises(IdentityFailure, match="已经停用"):
        bound.executor.protocol.execute(signed.body, signed.signature, bound.adapter.execute)
    assert bound.adapter.input_count == 0
    restored = updated.model_copy(
        update={"enabled": True, "policy_version": str(int(updated.policy_version) + 1)}
    )
    bound.environment.store.put_identity(restored)
    with pytest.raises(PermissionError):
        bound.executor.protocol.execute(signed.body, signed.signature, bound.adapter.execute)
    assert bound.adapter.input_count == 0


def test_terminal_run_rejects_an_original_signed_command(bound: BoundScenario) -> None:
    signed = bound.authority.sign(bound.command.action_id)
    access = AccessRequest(
        environment_id=bound.lease.environment_id,
        organization_id=bound.lease.organization_id,
        resource_id=bound.command.run_id,
        action="run.cancel",
        purpose=bound.authority.purpose,
    )
    context = bound.authority.identity.authorize(bound.authority.actor, access)
    read_context = bound.authority.identity.authorize(
        bound.authority.actor, access.model_copy(update={"action": "run.read"})
    )
    snapshot = bound.runs.get(read_context, bound.command.run_id)
    cancelled, _ = bound.runs.cancel(
        context,
        bound.command.run_id,
        int(snapshot.run.version),
        "SIMULATED停止当前原生任务",
        str(uuid4()),
    )
    assert cancelled.execution_state.value == "Cancelled"
    with pytest.raises(PermissionError, match="Run没有新增"):
        bound.executor.protocol.execute(signed.body, signed.signature, bound.adapter.execute)
    assert bound.adapter.input_count == 0


@pytest.mark.parametrize("change", ["locked", "os_session", "target"])
def test_current_os_observation_rejects_changed_local_scope(
    bound: BoundScenario,
    change: str,
) -> None:
    signed = bound.authority.sign(bound.command.action_id)
    observations = {
        "locked": replace(bound.observer.current, locked=True),
        "os_session": replace(bound.observer.current, os_session_id="SIMULATED-next-OS"),
        "target": replace(bound.observer.current, target_ref=uuid4()),
    }
    bound.observer.current = observations[change]
    with pytest.raises(PermissionError):
        bound.executor.protocol.execute(signed.body, signed.signature, bound.adapter.execute)
    assert bound.adapter.input_count == 0


def test_revoked_original_approval_rejects_the_signed_command(bound: BoundScenario) -> None:
    signed = bound.authority.sign(bound.command.action_id)
    bound.commands.revoke(bound.command.action_id)
    with pytest.raises(PermissionError, match="原获准命令"):
        bound.executor.protocol.execute(signed.body, signed.signature, bound.adapter.execute)
    assert bound.adapter.input_count == 0


def test_another_authorized_purpose_cannot_change_the_original_run_purpose(
    bound: BoundScenario,
) -> None:
    purpose = "SIMULATED-other-native-purpose"
    record = bound.environment.identity
    updated = record.model_copy(
        update={
            "policy_version": str(int(record.policy_version) + 1),
            "grants": tuple(
                grant.model_copy(update={"purpose": purpose, "grant_id": uuid4()})
                for grant in record.grants
            ),
        }
    )
    bound.environment.store.put_identity(updated)
    authority = PlatformExecutionAuthority(
        identity=bound.authority.identity,
        actor=bound.authority.actor,
        runs=bound.runs,
        commands=bound.commands,
        secrets=bound.authority.secrets,
        credential_ref=bound.authority.credential_ref,
        organization_id=bound.lease.organization_id,
        device_session_id=bound.lease.device_session_id,
        purpose=purpose,
    )
    with pytest.raises(PermissionError, match="原Run用途"):
        authority.sign(bound.command.action_id)
    assert bound.adapter.input_count == 0
