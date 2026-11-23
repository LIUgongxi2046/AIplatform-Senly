from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from senly.identity.models import TrustedExecutionContext


class SourceFailure(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        unknown: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.unknown = unknown


@dataclass(frozen=True)
class SourceIntent:
    request_number: str
    idempotency_key: str
    parameter_digest: str
    case_number: str
    approval_number: str
    sku: str
    product_name: str
    store_id: str
    store_name: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal
    approver_name: str


@dataclass(frozen=True)
class SourceSubmission:
    accepted: bool
    document_number: str | None
    state: str | None
    source_event_id: str | None
    received_at: datetime
    detail: str
    rejection_code: str | None
    source_system: str


@dataclass(frozen=True)
class SourceLookup:
    idempotency_key: str
    parameter_digest: str | None
    receipt: SourceSubmission | None
    detail: str


class SourceSystem(Protocol):
    """原系统写入与按原业务键查询；实现方负责自身的幂等与查单。"""

    def submit(
        self, context: TrustedExecutionContext, intent: SourceIntent
    ) -> SourceSubmission: ...

    def query(
        self, context: TrustedExecutionContext, idempotency_key: str
    ) -> SourceLookup: ...
