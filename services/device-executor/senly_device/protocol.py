import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from senly.contracts.native_models import DeviceCommand, ExecutionLease, Method, NativeRequest
from senly.contracts.registry import SchemaRegistry

from .coordinator import Coordinator


class NativeProtocol:
    def __init__(
        self,
        registry: SchemaRegistry,
        coordinator: Coordinator,
        origins: frozenset[str],
        authority: Ed25519PublicKey,
    ) -> None:
        if not origins or any("*" in origin for origin in origins):
            raise ValueError("原生来源必须使用准确白名单")
        self.registry = registry
        self.coordinator = coordinator
        self.origins = origins
        self.authority = authority

    def request(self, payload: Any, origin: str) -> NativeRequest:
        if origin not in self.origins:
            raise PermissionError("原生消息来源未获准")
        message = self.registry.decode("NativeRequest", payload, NativeRequest)
        if message.deadline <= datetime.now(UTC):
            raise PermissionError("原生消息已经过期")
        session = self.coordinator.current_session(
            authorize=message.method
            not in {Method.stopInput, Method.stopCapture, Method.stopSpeech}
        )
        if message.device_session_id != session.device_session_id:
            raise PermissionError("原生消息与当前设备会话不一致")
        return message

    def execute(
        self,
        body: bytes,
        signature: bytes,
        adapter: Callable[[Callable[[Callable[[], str]], str]], str],
    ) -> dict[str, Any]:
        self.authority.verify(signature, body)
        payload = json.loads(body)
        if set(payload) != {"command", "lease"}:
            raise ValueError("执行消息字段无效")
        command = self.registry.decode("DeviceCommand", payload["command"], DeviceCommand)
        lease = self.registry.decode("ExecutionLease", payload["lease"], ExecutionLease)
        return self.coordinator.execute(command, lease, adapter)
