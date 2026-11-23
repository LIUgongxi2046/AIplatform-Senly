from collections.abc import Callable
from uuid import UUID

from senly.contracts.native_models import DeviceCommand, ExecutionLease

from .binding import OSObservation


class SimulatedOSObserver:
    mode = "SIMULATED"

    def __init__(self, current: OSObservation) -> None:
        self.current = current

    def read(self) -> OSObservation:
        return self.current


class SimulatedCommandSource:
    mode = "SIMULATED"

    def __init__(self) -> None:
        self._commands: dict[UUID, tuple[DeviceCommand, ExecutionLease]] = {}
        self._revoked: set[UUID] = set()

    def register(self, command: DeviceCommand, lease: ExecutionLease) -> None:
        if command.action_id in self._commands:
            raise ValueError("原获准命令不可重新登记")
        self._commands[command.action_id] = (
            command.model_copy(deep=True),
            lease.model_copy(deep=True),
        )

    def read(self, action_id: UUID) -> tuple[DeviceCommand, ExecutionLease]:
        if action_id not in self._commands or action_id in self._revoked:
            raise PermissionError("原获准命令不存在或已经撤销")
        command, lease = self._commands[action_id]
        return command.model_copy(deep=True), lease.model_copy(deep=True)

    def revoke(self, action_id: UUID) -> None:
        if action_id not in self._commands:
            raise LookupError("原获准命令不存在")
        self._revoked.add(action_id)


class SimulatedInputAdapter:
    environment_mode = "SIMULATED"

    def __init__(self) -> None:
        self.input_count = 0

    def apply(self) -> str:
        self.input_count += 1
        return f"simulated:local-input:{self.input_count}"

    def execute(self, before_input: Callable[[Callable[[], str]], str]) -> str:
        return before_input(self.apply)
