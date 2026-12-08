from collections.abc import Callable, Iterator
from contextlib import contextmanager
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.engine import Connection

from senly.identity.models import TrustedExecutionContext
from senly.plugins.installations import PluginInstallations, PluginRunPin
from senly.plugins.packages import set_plugin_scope


class InstalledPluginPin(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    installation: PluginRunPin
    position_ids: tuple[UUID, ...]


class PluginRuntimeGate:
    def __init__(
        self, installations: PluginInstallations,
        read_positions: Callable[[TrustedExecutionContext], frozenset[UUID]],
    ) -> None:
        self.installations = installations
        self.read_positions = read_positions

    def pin(
        self, context: TrustedExecutionContext, application_id: UUID, run_id: UUID,
    ) -> tuple[InstalledPluginPin, ...]:
        installations = self.installations.application_installations(context, application_id)
        if not installations:
            return ()
        positions = self.read_positions(context)
        return tuple(
            InstalledPluginPin(
                installation=self.installations.pin_run(context, key, run_id, positions),
                position_ids=tuple(sorted(positions)),
            )
            for key in installations
        )

    def check(self, context: TrustedExecutionContext, run_id: UUID, document: list[dict], *,
              connection: Connection | None = None) -> None:
        for item in document:
            pin = InstalledPluginPin.model_validate(item)
            self.installations.check_pin(
                context, pin.installation, run_id, frozenset(pin.position_ids),
                connection=connection,
            )

    @contextmanager
    def outbound(self, context: TrustedExecutionContext,
                 run_id: UUID, document: list[dict]) -> Iterator[None]:
        if not document:
            yield
            return
        with self.installations.hold_circuit(context) as gate:
            with gate.begin():
                set_plugin_scope(gate, context)
                self.check(context, run_id, document, connection=gate)
            yield
