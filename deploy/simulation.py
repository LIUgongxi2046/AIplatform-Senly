import argparse
import hmac
import importlib
import json
import os
import secrets
from collections.abc import AsyncGenerator, Generator, Mapping
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import RLock
from typing import Annotated, Any, Literal, Protocol, cast
from uuid import UUID, uuid4

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from joserfc.jwk import RSAKey
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr
from senly.contracts.models import CreateRunRequest, StreamEvent
from senly.identity.application import create_application
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.messages import MessageWriter
from senly.runtime.results import RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy.engine import Connection
from starlette.testclient import TestClient
from starlette.types import Lifespan
from uvicorn.protocols.http.h11_impl import H11Protocol, RequestResponseCycle

from tests.security.test_request_identity import IdentityEnvironment, create_environment


class Scenario(Protocol):
    def __call__(self) -> tuple[RunService, Any, TrustedExecutionContext, CreateRunRequest]: ...


class SimulationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Literal["SIMULATED"]
    host: Literal["127.0.0.1"] = "127.0.0.1"
    port: int = Field(ge=1024, le=65535)
    web_origin: HttpUrl
    output: Path

    def prepare(self) -> Path:
        if self.web_origin.scheme != "https" or self.web_origin.host != "localhost":
            raise ValueError("SIMULATED浏览器入口需要明确的HTTPS localhost来源")
        root = Path(__file__).resolve().parents[1]
        output = self.output.resolve()
        if not output.is_relative_to(root / ".research_work"):
            raise ValueError("模拟数据目录必须位于项目专用中间结果目录")
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        output.chmod(0o700)
        private = output / "private"
        private.mkdir(mode=0o700)
        return private


class ControlInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal[
        "append",
        "new_run",
        "new_short_run",
        "revoke",
        "restore",
        "state",
        "switch_secondary",
        "switch_primary",
        "disconnect_streams",
        "wire_duplicate",
        "wire_gap",
        "step_running",
        "append_many",
    ]
    text: str | None = None
    count: Annotated[int, Field(strict=True, ge=1, le=300)] | None = None


class SimulatedStreamTransport(StreamStore):
    def __init__(self, source: StreamStore) -> None:
        super().__init__(source.engine, source.results, source.retention)
        self.faults: dict[UUID, Literal["wire_duplicate", "wire_gap"]] = {}
        self.lock = RLock()

    def events(self, connection: Connection, scope: RunScope, cursor: UUID) -> list[StreamEvent]:
        events = super().events(connection, scope, cursor)
        with self.lock:
            fault = self.faults.get(scope.run_id)
            if fault == "wire_gap" and len(events) < 2:
                return []
            if fault is not None and events:
                del self.faults[scope.run_id]
                if fault == "wire_duplicate":
                    return [events[0], events[0], *events[1:]]
                return events[1:]
        return events


def write_private(path: Path, value: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o600)


def create_certificate(private: Path) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Senly SIMULATED localhost")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    write_private(
        private / "localhost-key.pem",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    write_private(
        private / "localhost-cert.pem", certificate.public_bytes(serialization.Encoding.PEM)
    )


@contextmanager
def identity_environment(key: RSAKey, origin: str) -> Generator[IdentityEnvironment]:
    yield from create_environment(key, use_postgres=True, web_origin=origin)


def run(settings: SimulationSettings) -> None:
    private = settings.prepare()
    create_certificate(private)
    web_origin = str(settings.web_origin).rstrip("/")
    module = importlib.import_module("tests.acceptance.S008-FR12.test_run_service")
    scenario = cast(Scenario, module.scenario)
    signing_key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    with identity_environment(signing_key, web_origin) as environment:
        environment.settings = environment.settings.model_copy(
            update={"session_lifetime_seconds": 3600}
        )
        service, _, _, create_request = scenario()
        transport = SimulatedStreamTransport(service.stream)
        service.stream = transport
        app = create_application(
            environment.settings,
            environment.store,
            environment.http_client,
            environment.secret_provider,
        )
        identity = cast(IdentityService, app.state.identity_service)
        (membership,) = environment.identity.memberships
        organization_id = membership.organization_id
        environment_id = environment.identity.environment_id
        control_secret = SecretStr(secrets.token_urlsafe(32))
        current_run: dict[str, UUID] = {}

        def grant(resource_id: UUID, action: str) -> None:
            record = environment.identity
            current = datetime.now(UTC)
            resource_grant = ResourceGrant(
                environment_id=environment_id,
                organization_id=organization_id,
                resource_id=resource_id,
                action=action,
                purpose=create_request.purpose,
                grant_id=uuid4(),
                approval_ref=uuid4(),
                valid_from=current - timedelta(minutes=1),
                valid_until=current + timedelta(hours=1),
                revoked_at=None,
            )
            updated = record.model_copy(
                update={
                    "grants": (*record.grants, resource_grant),
                    "policy_version": str(int(record.policy_version) + 1),
                }
            )
            environment.store.put_identity(updated)
            environment.identity = updated

        def authorize(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
            scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
            credentials = (
                HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
            )
            return identity.authorize(
                identity.authenticate(request, credentials),
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=resource_id,
                    action=action,
                    purpose=create_request.purpose,
                ),
            )

        def listing(request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
            current = identity.read_current(identity.authenticate(request, None))
            current_time = datetime.now(UTC)
            run_ids = [
                item.resource_id
                for item in current.grants
                if (
                    item.organization_id == organization_id
                    and item.environment_id == environment_id
                    and item.action == "run.read"
                    and item.purpose == create_request.purpose
                    and item.revoked_at is None
                    and item.valid_from <= current_time < item.valid_until
                )
            ]
            if not run_ids:
                return None, []
            return authorize(request, run_ids[0], "run.read"), run_ids

        install_runtime(
            app,
            service,
            authorize,
            CursorCodec(SecretStr(secrets.token_urlsafe(48)), 3600),
            listing,
        )
        grant(create_request.application_id, "application.run")
        browser = identity.create_browser_session(
            environment.identity.issuer,
            environment.identity.subject,
            datetime.now(UTC),
            None,
        )
        active_browser = {"current": browser}
        secondary = environment.identity.model_copy(
            update={
                "subject": str(uuid4()),
                "principal": environment.identity.principal.model_copy(
                    update={
                        "principal_id": uuid4(),
                        "display_name": "模拟第二员工",
                    }
                ),
                "grants": tuple(
                    item.model_copy(update={"grant_id": uuid4()})
                    for item in environment.identity.grants
                    if item.action == "knowledge.read"
                ),
                "memberships": tuple(
                    item.model_copy(update={"membership_id": uuid4()})
                    for item in environment.identity.memberships
                ),
            }
        )
        environment.store.put_identity(secondary)

        def save_browser() -> None:
            current = active_browser["current"]
            content = {
                "control_secret": control_secret.get_secret_value(),
                "cookies": [
                    {
                        "name": "senly_session",
                        "value": current.session_cookie.get_secret_value(),
                        "url": web_origin,
                        "secure": True,
                        "httpOnly": True,
                        "sameSite": "Lax",
                    },
                    {
                        "name": "senly_csrf",
                        "value": current.csrf_cookie.get_secret_value(),
                        "url": web_origin,
                        "secure": True,
                        "httpOnly": False,
                        "sameSite": "Lax",
                    },
                ],
            }
            write_private(
                private / "browser-session.json", (json.dumps(content, indent=2) + "\n").encode()
            )

        def create_run() -> dict[str, str]:
            client = TestClient(app, base_url=web_origin)
            try:
                current = active_browser["current"]
                client.cookies.set("senly_session", current.session_cookie.get_secret_value())
                response = client.post(
                    "/api/v1/runs",
                    json=create_request.model_dump(mode="json", exclude_unset=True),
                    headers={
                        "Idempotency-Key": str(uuid4()),
                        "Origin": web_origin,
                        "X-CSRF-Token": current.csrf_cookie.get_secret_value(),
                    },
                )
            finally:
                client.close()
            if response.status_code != 202:
                raise RuntimeError("SIMULATED正常创建Run未通过，状态码" + str(response.status_code))
            run_id = UUID(response.json()["run_id"])
            grant(run_id, "run.read")
            grant(run_id, "run.cancel")
            scope = RunScope(environment_id, organization_id, run_id)
            with service.engine.begin() as connection:
                snapshot = service.stream.snapshot(connection, scope)
            current = service.activate(scope, int(snapshot.run.version), authorized=True)
            for pointer in snapshot.resources:
                grant(pointer.object_id, "result.read")
            message_id = uuid4()
            grant(message_id, "result.read")
            MessageWriter(service.stream).append(
                scope, message_id, 0, "SIMULATED同源累计正文", int(current.version)
            )
            current_run.update(run_id=run_id, message_id=message_id)
            metadata = {
                "dataset_version": "SIMULATED-joint-20261111-v2",
                "created_at": datetime.now(UTC).isoformat(),
                "environment_mode": "SIMULATED",
                "web_origin": web_origin,
                "backend_origin": f"http://{settings.host}:{settings.port}",
                "run_id": str(run_id),
                "message_id": str(message_id),
                "environment_id": str(environment_id),
                "organization_id": str(organization_id),
                "principal_id": str(environment.identity.principal.principal_id),
                "secondary_principal_id": str(secondary.principal.principal_id),
                "purpose": create_request.purpose,
            }
            (settings.output / "joint-state.json").write_text(json.dumps(metadata, indent=2) + "\n")
            return metadata

        def append_message(value: str) -> None:
            scope = RunScope(environment_id, organization_id, current_run["run_id"])
            message_id = current_run["message_id"]
            with service.engine.begin() as connection:
                snapshot = service.stream.snapshot(connection, scope)
                pointer = next(item for item in snapshot.resources if item.object_id == message_id)
                message = service.results.read(connection, scope, UUID(pointer.result_ref))
            next_part_index = message.content["next_part_index"]
            if not isinstance(next_part_index, int) or isinstance(next_part_index, bool):
                raise TypeError("消息增量位置格式无效")
            MessageWriter(service.stream).append(
                scope, message_id, next_part_index, value, int(snapshot.run.version)
            )

        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=settings.host,
                port=settings.port,
                http="h11",
                ws="none",
                access_log=False,
                log_level="error",
            )
        )

        @app.post("/__simulation/control")
        async def control(
            body: ControlInput, x_simulation_control: Annotated[str, Header()]
        ) -> dict[str, str]:
            if not hmac.compare_digest(x_simulation_control, control_secret.get_secret_value()):
                raise HTTPException(403, "SIMULATED控制权限无效")
            if body.operation in {"revoke", "restore"}:
                record = environment.identity
                updated = record.model_copy(
                    update={
                        "enabled": body.operation == "restore",
                        "policy_version": str(int(record.policy_version) + 1),
                    }
                )
                environment.store.put_identity(updated)
                environment.identity = updated
            elif body.operation == "new_run":
                return create_run()
            elif body.operation == "new_short_run":
                retention = service.stream.retention
                service.stream.retention = timedelta(seconds=5)
                try:
                    return {**create_run(), "cursor_retention_seconds": "5"}
                finally:
                    service.stream.retention = retention
            elif body.operation in {"switch_secondary", "switch_primary"}:
                target = secondary if body.operation == "switch_secondary" else environment.identity
                active_browser["current"] = identity.create_browser_session(
                    target.issuer,
                    target.subject,
                    datetime.now(UTC),
                    active_browser["current"].session_cookie.get_secret_value(),
                )
                save_browser()
                return {"principal_id": str(target.principal.principal_id)}
            elif body.operation == "disconnect_streams":
                count = 0
                for connection in tuple(server.server_state.connections):
                    if not isinstance(connection, H11Protocol):
                        continue
                    scope = cast(dict[str, Any] | None, getattr(connection, "scope", None))
                    cycle = cast(RequestResponseCycle | None, getattr(connection, "cycle", None))
                    if (
                        scope is not None
                        and cycle is not None
                        and not cycle.response_complete
                        and scope["path"].startswith("/api/v1/runs/")
                        and scope["path"].endswith("/events")
                    ):
                        connection.transport.abort()
                        count += 1
                return {"disconnected_streams": str(count)}
            elif body.operation in {"wire_duplicate", "wire_gap"}:
                with transport.lock:
                    transport.faults[current_run["run_id"]] = cast(
                        Literal["wire_duplicate", "wire_gap"], body.operation
                    )
                return {"armed": body.operation, "run_id": str(current_run["run_id"])}
            elif body.operation == "step_running":
                scope = RunScope(environment_id, organization_id, current_run["run_id"])
                lease = service.claim_step(scope, "runtime-compute", uuid4(), 300)
                if lease is None:
                    raise HTTPException(409, "当前Run没有可领取的步骤")
                return {"step_id": str(lease.step_id), "run_id": str(lease.run_id)}
            elif body.operation == "append_many":
                if not body.text or body.count is None:
                    raise HTTPException(422, "批量增量需要明确正文及次数")
                for _ in range(body.count):
                    append_message(body.text)
            elif body.operation == "append":
                if not body.text:
                    raise HTTPException(422, "SIMULATED增量正文不能为空")
                append_message(body.text)
            return {name: str(value) for name, value in current_run.items()}

        def cleanup() -> None:
            service.engine.dispose()
            (private / "browser-session.json").unlink(missing_ok=True)

        original_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application: FastAPI) -> AsyncGenerator[Mapping[str, Any] | None]:
            try:
                async with original_lifespan(application) as state:
                    yield state
            finally:
                cleanup()

        app.router.lifespan_context = cast(Lifespan[FastAPI], lifespan)
        try:
            create_run()
            save_browser()
            server.run()
        finally:
            cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="运行ENV01的SIMULATED身份与Run组合服务")
    parser.add_argument("--mode", required=True, choices=("SIMULATED",))
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--web-origin", required=True)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    run(SimulationSettings.model_validate(vars(arguments)))


if __name__ == "__main__":
    main()
