import argparse
import getpass
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from senly.contracts.registry import SchemaRegistry

from .application import create_application
from .binding import OSObservation
from .coordinator import Coordinator, LocalSession
from .protocol import NativeProtocol
from .server import serve
from .simulation import (
    LocalCaptureAdapter,
    LocalDictationAdapter,
    SimulatedInputAdapter,
    SimulatedOSObserver,
)


def _load_registry(schema_dir: Path) -> SchemaRegistry:
    documents = [
        json.loads((schema_dir / name).read_text())
        for name in (
            "native.schema.json",
            "shared.schema.json",
            "core.schema.json",
            "metering.schema.json",
        )
    ]
    return SchemaRegistry(documents[0], documents[1:])


def main() -> None:
    parser = argparse.ArgumentParser(description="HeySenly 本地执行与上下文服务")
    parser.add_argument(
        "--socket",
        default=os.environ.get("SENLY_NATIVE_SOCKET", ".s/executor.sock"),
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("SENLY_NATIVE_DB", ".research_work/desktop/executor.sqlite3"),
    )
    parser.add_argument("--replace-socket", action="store_true")
    args = parser.parse_args()

    socket_path = Path(args.socket)
    if socket_path.is_absolute():
        rel_socket = Path(os.path.relpath(socket_path, Path.cwd()))
        if len(str(rel_socket).encode("utf-8")) < len(str(socket_path).encode("utf-8")):
            socket_path = rel_socket
    socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.replace_socket and socket_path.exists():
        socket_path.unlink()

    db_path = Path(args.db).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    root = Path(__file__).resolve().parents[3]
    registry = _load_registry(root / "design/lld")

    environment_id = UUID(os.environ.get("SENLY_ENVIRONMENT_ID", str(uuid4())))
    organization_id = UUID(os.environ.get("SENLY_ORGANIZATION_ID", str(uuid4())))
    principal_id = UUID(os.environ.get("SENLY_PRINCIPAL_ID", str(uuid4())))
    device_session_id = UUID(os.environ.get("SENLY_DEVICE_SESSION_ID", str(uuid4())))
    target_ref = UUID(os.environ.get("SENLY_TARGET_REF", str(uuid4())))
    os_session_id = os.environ.get(
        "SENLY_OS_SESSION_ID", f"darwin-console-{getpass.getuser()}"
    )

    origins_raw = os.environ.get("SENLY_NATIVE_ORIGINS", '["senly://desktop"]')
    origins = frozenset(json.loads(origins_raw))

    observer = SimulatedOSObserver(
        OSObservation(os_session_id=os_session_id, target_ref=target_ref, locked=False)
    )
    coordinator = Coordinator(db_path)

    def observe() -> LocalSession:
        current = observer.read()
        return LocalSession(
            environment_id=environment_id,
            organization_id=organization_id,
            principal_id=principal_id,
            device_session_id=device_session_id,
            os_session_id=current.os_session_id,
            target_ref=current.target_ref,
            status="Locked" if current.locked else "Authenticated",
        )

    coordinator.bind(observe(), observe)
    key = Ed25519PrivateKey.generate()
    protocol = NativeProtocol(registry, coordinator, origins, key.public_key())
    input_adapter = SimulatedInputAdapter()
    capture_adapter = LocalCaptureAdapter()
    dictation_adapter = LocalDictationAdapter()

    app = create_application(
        protocol,
        input_adapter.execute,
        capture_adapter=capture_adapter,
        dictation_adapter=dictation_adapter,
    )
    print(
        json.dumps(
            {
                "mode": "SIMULATED",
                "socket_path": str(socket_path),
                "device_session_id": str(device_session_id),
                "origins": sorted(origins),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    serve(app, socket_path)


if __name__ == "__main__":
    main()
