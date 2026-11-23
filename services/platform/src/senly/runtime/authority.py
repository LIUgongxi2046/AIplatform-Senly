from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from fastapi import Request
from sqlalchemy.engine import Connection

from senly.contracts.core_models import ControlledResult
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext

type DirectDecision = Callable[[Request, UUID, str], TrustedExecutionContext | IdentityFailure]


@dataclass(frozen=True)
class RuntimeSourceAccess:
    context: TrustedExecutionContext
    revalidate: Callable[[Connection], None]


@dataclass(frozen=True)
class RuntimeSourceResult:
    access: RuntimeSourceAccess
    result: ControlledResult


class RuntimeSourceAuthority(Protocol):
    def authorize(
        self,
        request: Request,
        run_id: UUID,
        action: str,
        *,
        scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceAccess | None: ...

    def result_access(
        self,
        request: Request,
        connection: Connection,
        result_ref: UUID,
        *,
        scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceResult | None: ...

    def list_runs(self, request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]: ...
