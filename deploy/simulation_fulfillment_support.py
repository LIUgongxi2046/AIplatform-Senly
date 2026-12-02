from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event

from senly.fulfillment.source import SourceFailure, SourceIntent, SourceLookup, SourceSubmission
from senly.identity.models import TrustedExecutionContext


@dataclass(frozen=True)
class SimulatedDocument:
    document_number: str
    state: str
    source_event_id: str
    detail: str
    received_at: datetime
    parameter_digest: str

    def receipt(self) -> SourceSubmission:
        return SourceSubmission(
            accepted=True,
            document_number=self.document_number,
            state=self.state,
            source_event_id=self.source_event_id,
            received_at=self.received_at,
            detail=self.detail,
            rejection_code=None,
            source_system="SIMULATED-ERP",
        )


class SimulatedDocumentSource:
    """SIMULATED ERP：实现原业务键幂等、原结果查询与未知写入边界。"""

    def __init__(self) -> None:
        self.documents: dict[str, SimulatedDocument] = {}
        self.unknown: dict[str, SourceIntent] = {}
        self.fail_unknown = False
        self.resolve_unknown = False
        self.reject = False
        self.submit_calls = 0
        self.query_calls = 0
        self.submit_started = Event()
        self.release_submit = Event()
        self.release_submit.set()
        self.query_started = Event()
        self.release_query = Event()
        self.release_query.set()

    def submit(
        self, context: TrustedExecutionContext, intent: SourceIntent
    ) -> SourceSubmission:
        del context
        self.submit_calls += 1
        self.submit_started.set()
        if not self.release_submit.wait(timeout=75):
            raise SourceFailure(503, "SOURCE_TIMEOUT", "等待原系统回执超时", unknown=True)
        key = intent.idempotency_key
        if key in self.documents:
            document = self.documents[key]
            if document.parameter_digest != intent.parameter_digest:
                raise SourceFailure(409, "SOURCE_PARAMETER_CONFLICT", "原业务键已有不同参数")
            return document.receipt()
        if self.fail_unknown:
            self.unknown[key] = intent
            if self.resolve_unknown:
                suffix = intent.request_number.removeprefix("REQ-")
                self.documents[key] = SimulatedDocument(
                    document_number=f"DO-{suffix}",
                    state="PendingOutbound",
                    source_event_id=f"EVT-{suffix}",
                    detail="原系统已接收，等待出库",
                    received_at=datetime.now(UTC),
                    parameter_digest=intent.parameter_digest,
                )
            raise SourceFailure(503, "SOURCE_TIMEOUT", "原系统写入超时", unknown=True)
        if self.reject:
            return SourceSubmission(
                accepted=False,
                document_number=None,
                state=None,
                source_event_id=None,
                received_at=datetime.now(UTC),
                detail="当前可用库存不足，原系统拒绝接收",
                rejection_code="INVENTORY_INSUFFICIENT",
                source_system="SIMULATED-ERP",
            )
        suffix = intent.request_number.removeprefix("REQ-")
        document = SimulatedDocument(
            document_number=f"DO-{suffix}",
            state="PendingOutbound",
            source_event_id=f"EVT-{suffix}",
            detail="单据已创建，等待出库",
            received_at=datetime.now(UTC),
            parameter_digest=intent.parameter_digest,
        )
        self.documents[key] = document
        return document.receipt()

    def query(
        self, context: TrustedExecutionContext, idempotency_key: str
    ) -> SourceLookup:
        del context
        self.query_calls += 1
        self.query_started.set()
        if not self.release_query.wait(timeout=30):
            raise SourceFailure(503, "SOURCE_QUERY_TIMEOUT", "原请求查询超时")
        document = self.documents.get(idempotency_key)
        if document is None and self.resolve_unknown and idempotency_key in self.unknown:
            intent = self.unknown[idempotency_key]
            suffix = idempotency_key.rsplit("-", 1)[-1]
            document = SimulatedDocument(
                document_number=f"DO-QUERY-{suffix}",
                state="PendingOutbound",
                source_event_id=f"EVT-QUERY-{suffix}",
                detail="原请求查询返回已创建单据",
                received_at=datetime.now(UTC),
                parameter_digest=intent.parameter_digest,
            )
            document = self.documents.setdefault(idempotency_key, document)
        if document is None:
            return SourceLookup(
                idempotency_key=idempotency_key,
                parameter_digest=None,
                receipt=None,
                detail="原请求仍未返回确定回执",
            )
        return SourceLookup(
            idempotency_key=idempotency_key,
            parameter_digest=document.parameter_digest,
            receipt=document.receipt(),
            detail=document.detail,
        )
