from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI
from senly.contracts.native_models import DeviceCommand, ExecutionLease
from senly.contracts.registry import SchemaRegistry

from .application import create_application
from .coordinator import Coordinator, LocalSession
from .protocol import NativeProtocol


@dataclass(frozen=True)
class OSObservation:
    os_session_id: str
    target_ref: UUID
    locked: bool = False


class OSObserver(Protocol):
    mode: str

    def read(self) -> OSObservation: ...


class CurrentExecutionAuthority(Protocol):
    mode: str
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    device_session_id: UUID

    def validate_session(self) -> None: ...

    def validate_command(self, command: DeviceCommand, lease: ExecutionLease) -> None: ...


@dataclass(frozen=True)
class BoundDeviceExecutor:
    application: FastAPI
    protocol: NativeProtocol


def create_bound_executor(
    database: Path,
    registry: SchemaRegistry,
    authority: CurrentExecutionAuthority,
    public_key: Ed25519PublicKey,
    observer: OSObserver,
    origins: frozenset[str],
    adapter: Callable[[Callable[[Callable[[], str]], str]], str],
) -> BoundDeviceExecutor:
    if authority.mode not in {"SIMULATED", "PRODUCTION"} or observer.mode != authority.mode:
        raise ValueError("本地观察与当前执行服务的环境模式不一致")
    authority.validate_session()

    def observe() -> LocalSession:
        current = observer.read()
        return LocalSession(
            environment_id=authority.environment_id,
            organization_id=authority.organization_id,
            principal_id=authority.principal_id,
            device_session_id=authority.device_session_id,
            os_session_id=current.os_session_id,
            target_ref=current.target_ref,
            status="Locked" if current.locked else "Authenticated",
        )

    coordinator = Coordinator(
        database,
        authorize=authority.validate_command,
        authorize_session=authority.validate_session,
    )
    coordinator.bind(observe(), observe)
    protocol = NativeProtocol(registry, coordinator, origins, public_key)
    return BoundDeviceExecutor(create_application(protocol, adapter), protocol)
