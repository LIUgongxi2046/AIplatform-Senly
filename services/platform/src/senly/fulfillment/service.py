from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.runtime_models import Kind as WaitKind
from senly.contracts.runtime_models import WaitResult
from senly.contracts.signing import parameter_digest
from senly.contracts.tool_models import Status1
from senly.fulfillment import store
from senly.fulfillment.authority import (
    AuthoritySnapshot,
    RunStateReader,
    SubmissionAuthority,
)
from senly.fulfillment.models import (
    ACCEPTANCE_LABELS,
    DIFFERENCE_LABELS,
    DIFFERENCE_STATUS_LABELS,
    DOCUMENT_LABELS,
    FULFILLMENT_LABELS,
    SUBMISSION_LABELS,
    AcceptanceCreateInput,
    AcceptanceDecision,
    AcceptanceRecordView,
    BusinessAcceptanceView,
    BusinessObjectPage,
    CheckView,
    DifferenceCreateInput,
    DifferenceKind,
    DifferenceStatus,
    DifferenceView,
    DocumentState,
    DuplicateCheckView,
    ExecutionEventView,
    ExecutionRecordView,
    FulfillmentCreateInput,
    FulfillmentEventView,
    FulfillmentPage,
    FulfillmentStatus,
    FulfillmentView,
    PartialCompletionPage,
    ReceiptCheckView,
    ReceiptCreateInput,
    ReceiptEvidenceView,
    RecoveryRecordInput,
    RecoveryRecordView,
    SourceDocumentView,
    SourceEventInput,
    SubmissionCreateInput,
    SubmissionQueryInput,
    SubmissionState,
    SubmissionView,
)
from senly.fulfillment.source import (
    SourceFailure,
    SourceIntent,
    SourceSubmission,
    SourceSystem,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.integration.action_intents import record_source_outcome, record_source_receipt

type PrincipalName = Callable[[UUID], str | None]


class FulfillmentFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class _Filters:
    status: str | None
    query: str | None


def _digest(document: dict[str, Any]) -> str:
    return parameter_digest(document)


def _utc(value: Any) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("时间字段类型无效")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _uuid(value: Any) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


def _document_state(value: str | None) -> DocumentState:
    if value is None:
        raise FulfillmentFailure(502, "SOURCE_STATE_INVALID", "原系统未返回单据状态")
    try:
        return DocumentState(value)
    except ValueError as error:
        raise FulfillmentFailure(
            502, "SOURCE_STATE_INVALID", f"原系统返回未登记的单据状态：{value}"
        ) from error


def _quality_label(value: str) -> str:
    return {
        "Passed": "已确认",
        "Pending": "待确认",
        "Failed": "存在异常",
    }.get(value, value)


class Fulfillment:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        authority: SubmissionAuthority,
        source: SourceSystem,
        run_states: RunStateReader | None = None,
        principal_name: PrincipalName | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.authority = authority
        self.source = source
        self.run_states = run_states
        self.principal_name = principal_name

    @contextmanager
    def _transaction(self, context: TrustedExecutionContext) -> Generator[Connection]:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id),
                },
            )
            yield connection

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise FulfillmentFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise FulfillmentFailure(403, "FULFILLMENT_SCOPE_DENIED", "当前请求超出授权动作")

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: Sequence[str],
        outcome: Outcome = Outcome.Succeeded,
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=resource_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
        *,
        resource_id: UUID | None = None,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest or (
            resource_id is not None and _uuid(row["resource_id"]) != resource_id
        ):
            raise FulfillmentFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: UUID,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                command_id=str(store.new_id()),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=str(resource_id),
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    @staticmethod
    def _lock_command_key(
        connection: Connection, context: TrustedExecutionContext, operation: str, key: str
    ) -> None:
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            {
                "key": (
                    f"fulfillment:{operation}:{context.environment_id}:"
                    f"{context.organization_id}:{key}"
                )
            },
        )

    def _name_for(self, principal_id: UUID, fallback: str | None = None) -> str:
        if self.principal_name is not None:
            name = self.principal_name(principal_id)
            if name is not None and name.strip():
                return name
        if fallback is not None and fallback.strip():
            return fallback
        raise FulfillmentFailure(
            422, "PRINCIPAL_NAME_UNAVAILABLE", "当前范围无法确认人员姓名"
        )

    def _business_key(self, snapshot: AuthoritySnapshot) -> str:
        return f"FULFILL-{snapshot.case_number}-{snapshot.approval_number}"[:128]

    def _request_number(self, snapshot: AuthoritySnapshot) -> str:
        suffix = snapshot.approval_number
        if suffix.startswith("APP-"):
            suffix = suffix[4:]
        return f"REQ-{suffix}"[:40]

    def _parameter_digest(self, snapshot: AuthoritySnapshot) -> str:
        return _digest(
            {
                "case_number": snapshot.case_number,
                "approval_id": str(snapshot.approval_id),
                "approval_parameter_digest": snapshot.approval_parameter_digest,
                "quantity": store.decimal_text(snapshot.quantity),
                "unit": snapshot.unit,
                "store_id": snapshot.store_id,
                "sku": snapshot.sku,
                "source_version": snapshot.stock_source_version,
            }
        )

    def _request_row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        request_id: UUID,
        *,
        for_update: bool = False,
    ) -> RowMapping:
        statement = select(store.source_request).where(
            store.source_request.c.environment_id == str(context.environment_id),
            store.source_request.c.organization_id == str(context.organization_id),
            store.source_request.c.request_id == str(request_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise FulfillmentFailure(404, "SUBMISSION_UNAVAILABLE", "当前范围没有对应业务请求")
        return row

    def _document_row(
        self, connection: Connection, context: TrustedExecutionContext, request_id: str
    ) -> RowMapping | None:
        return (
            connection.execute(
                select(store.source_document).where(
                    store.source_document.c.environment_id == str(context.environment_id),
                    store.source_document.c.organization_id == str(context.organization_id),
                    store.source_document.c.request_id == request_id,
                )
            )
            .mappings()
            .one_or_none()
        )

    def _receipt_row(
        self, connection: Connection, context: TrustedExecutionContext, request_id: str
    ) -> RowMapping | None:
        return (
            connection.execute(
                select(store.receipt_evidence).where(
                    store.receipt_evidence.c.environment_id == str(context.environment_id),
                    store.receipt_evidence.c.organization_id == str(context.organization_id),
                    store.receipt_evidence.c.request_id == request_id,
                )
            )
            .mappings()
            .one_or_none()
        )

    def _event_rows(
        self, connection: Connection, context: TrustedExecutionContext, request_id: str
    ) -> list[RowMapping]:
        return list(
            connection.execute(
                select(store.execution_event)
                .where(
                    store.execution_event.c.environment_id == str(context.environment_id),
                    store.execution_event.c.organization_id == str(context.organization_id),
                    store.execution_event.c.request_id == request_id,
                )
                .order_by(store.execution_event.c.sequence)
            )
            .mappings()
        )

    def _next_sequence(
        self, connection: Connection, context: TrustedExecutionContext, request_id: str
    ) -> int:
        current = connection.execute(
            select(func.max(store.execution_event.c.sequence)).where(
                store.execution_event.c.environment_id == str(context.environment_id),
                store.execution_event.c.organization_id == str(context.organization_id),
                store.execution_event.c.request_id == request_id,
            )
        ).scalar_one_or_none()
        return int(current or 0) + 1

    def _append_event(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        request_id: str,
        kind: str,
        title: str,
        detail: str,
        state_label: str,
        occurred_at: datetime,
        actor_id: UUID,
        applied: bool,
        source_event_id: str | None = None,
        source_version: str | None = None,
        evidence_ref: str | None = None,
    ) -> None:
        connection.execute(
            store.execution_event.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                event_id=str(store.new_id()),
                request_id=request_id,
                sequence=self._next_sequence(connection, context, request_id),
                kind=kind,
                title=title,
                detail=detail,
                state_label=state_label,
                occurred_at=occurred_at,
                actor_id=str(actor_id),
                source_event_id=source_event_id,
                source_version=source_version,
                applied=applied,
                evidence_ref=evidence_ref,
            )
        )

    def _document_view(
        self, row: RowMapping, request_row: RowMapping
    ) -> SourceDocumentView:
        state = _document_state(str(row["state"]))
        return SourceDocumentView(
            document_id=str(row["document_id"]),
            document_number=str(row["document_number"]),
            source_system=str(row["source_system"]),
            source_event_id=str(row["source_event_id"]),
            source_version=str(row["source_version"]),
            state=state,
            state_label=DOCUMENT_LABELS[state],
            quantity=store.decimal_text(Decimal(str(request_row["quantity"]))),
            unit=str(request_row["unit"]),
            issued_at=_utc(row["issued_at"]),
        )

    def _receipt_view(self, row: RowMapping) -> ReceiptEvidenceView:
        checks = [
            ReceiptCheckView(
                name=str(item["name"]),
                passed=bool(item["passed"]),
                detail=str(item["detail"]),
            )
            for item in row["checks"]
        ]
        integrity = str(row["integrity_state"])
        return ReceiptEvidenceView(
            evidence_id=str(row["evidence_id"]),
            request_id=str(row["request_id"]),
            document_id=None if row["document_id"] is None else str(row["document_id"]),
            source_event_id=str(row["source_event_id"]),
            request_number=str(row["request_number"]),
            input_summary=str(row["input_summary"]),
            output_summary=str(row["output_summary"]),
            result_at=_utc(row["result_at"]),
            checks=checks,
            passed_count=int(row["passed_count"]),
            total_count=int(row["total_count"]),
            integrity_state=integrity,
            integrity_label="完整" if integrity == "Complete" else "存在缺口",
            evidence_ref=str(row["evidence_ref"]),
        )

    def _checks_from_row(self, row: RowMapping) -> list[CheckView]:
        return [
            CheckView(
                name=str(item["name"]),
                detail=str(item["detail"]),
                passed=bool(item["passed"]),
            )
            for item in row["checks"]
        ]

    def _submission_view(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        *,
        duplicate: bool = False,
    ) -> SubmissionView:
        request_id = str(row["request_id"])
        document_row = self._document_row(connection, context, request_id)
        receipt_row = self._receipt_row(connection, context, request_id)
        state = SubmissionState(str(row["state"]))
        return SubmissionView(
            environment_id=str(row["environment_id"]),
            organization_id=str(row["organization_id"]),
            request_id=request_id,
            request_number=str(row["request_number"]),
            version=str(row["version"]),
            created_at=_utc(row["created_at"]),
            created_by=str(row["created_by"]),
            updated_at=_utc(row["updated_at"]),
            state=state,
            state_label=SUBMISSION_LABELS[state],
            case_id=str(row["case_id"]),
            case_number=str(row["case_number"]),
            approval_id=str(row["approval_id"]),
            approval_number=str(row["approval_number"]),
            approval_status=str(row["approval_status"]),
            approval_status_label=(
                "已批准"
                if str(row["approval_status"]) == "Approved"
                else str(row["approval_status"])
            ),
            approval_parameter_digest=str(row["approval_parameter_digest"]),
            approval_valid_until=_utc(row["approval_valid_until"]),
            approval_decided_at=_utc(row["approval_decided_at"]),
            approver_id=str(row["approver_id"]),
            approver_name=str(row["approver_name"]),
            sku=str(row["sku"]),
            product_name=str(row["product_name"]),
            store_id=str(row["store_id"]),
            store_name=str(row["store_name"]),
            quantity=store.decimal_text(Decimal(str(row["quantity"]))),
            unit=str(row["unit"]),
            unit_price=store.decimal_text(Decimal(str(row["unit_price"]))),
            amount=store.decimal_text(Decimal(str(row["amount"]))),
            current_stock=store.decimal_text(Decimal(str(row["current_stock"]))),
            current_stock_unit=str(row["stock_unit"]),
            stock_source_version=str(row["source_version"]),
            idempotency_key=str(row["idempotency_key"]),
            parameter_digest=str(row["parameter_digest"]),
            attempt_count=int(row["attempt_count"]),
            run_ref=None if row["run_ref"] is None else str(row["run_ref"]),
            submitted_at=None if row["submitted_at"] is None else _utc(row["submitted_at"]),
            last_error_code=(
                None if row["last_error_code"] is None else str(row["last_error_code"])
            ),
            last_error_message=(
                None if row["last_error_message"] is None else str(row["last_error_message"])
            ),
            checks=self._checks_from_row(row),
            can_submit=(
                state in {SubmissionState.PREPARED, SubmissionState.SUBMITTING}
                and all(check.passed for check in self._checks_from_row(row))
            ),
            duplicate=duplicate,
            document=(
                None if document_row is None else self._document_view(document_row, row)
            ),
            latest_receipt=None if receipt_row is None else self._receipt_view(receipt_row),
        )

    def _preflight_view(
        self,
        context: TrustedExecutionContext,
        snapshot: AuthoritySnapshot,
    ) -> SubmissionView:
        state = SubmissionState.PREPARED
        checks = [
            CheckView(name=check.name, detail=check.detail, passed=check.passed)
            for check in snapshot.checks
        ]
        return SubmissionView(
            environment_id=str(context.environment_id),
            organization_id=str(context.organization_id),
            request_id=None,
            request_number=self._request_number(snapshot),
            version="0",
            created_at=None,
            created_by=None,
            updated_at=None,
            state=state,
            state_label=SUBMISSION_LABELS[state],
            case_id=str(snapshot.case_id),
            case_number=snapshot.case_number,
            approval_id=str(snapshot.approval_id),
            approval_number=snapshot.approval_number,
            approval_status=snapshot.approval_status,
            approval_status_label=(
                "已批准" if snapshot.approval_status == "Approved" else snapshot.approval_status
            ),
            approval_parameter_digest=snapshot.approval_parameter_digest,
            approval_valid_until=snapshot.approval_valid_until,
            approval_decided_at=snapshot.approval_decided_at,
            approver_id=str(snapshot.approver_id),
            approver_name=snapshot.approver_name,
            sku=snapshot.sku,
            product_name=snapshot.product_name,
            store_id=snapshot.store_id,
            store_name=snapshot.store_name,
            quantity=store.decimal_text(snapshot.quantity),
            unit=snapshot.unit,
            unit_price=store.decimal_text(snapshot.unit_price),
            amount=store.decimal_text(snapshot.amount),
            current_stock=store.decimal_text(snapshot.current_stock),
            current_stock_unit=snapshot.stock_unit,
            stock_source_version=snapshot.stock_source_version,
            idempotency_key=self._business_key(snapshot),
            parameter_digest=self._parameter_digest(snapshot),
            attempt_count=0,
            run_ref=None,
            submitted_at=None,
            last_error_code=None,
            last_error_message=None,
            checks=checks,
            can_submit=snapshot.can_submit,
            duplicate=False,
            document=None,
            latest_receipt=None,
        )

    def preflight(self, context: TrustedExecutionContext, case_number: str) -> SubmissionView:
        self._require_action(context, "fulfillment.submission.read")
        with self._transaction(context) as connection:
            snapshot = self.authority.read(connection, context, case_number)
            existing = (
                connection.execute(
                    select(store.source_request).where(
                        store.source_request.c.environment_id == str(context.environment_id),
                        store.source_request.c.organization_id
                        == str(context.organization_id),
                        store.source_request.c.idempotency_key
                        == self._business_key(snapshot),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                return self._submission_view(connection, context, existing)
            return self._preflight_view(context, snapshot)

    def create_submission(
        self,
        context: TrustedExecutionContext,
        body: SubmissionCreateInput,
        key: str,
        run_ref: str | None,
        *,
        before_dispatch: Callable[[Connection, SubmissionView], None] | None = None,
    ) -> SubmissionView:
        self._require_action(context, "fulfillment.submission.submit")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            self._lock_command_key(connection, context, "submit", key)
            replay = self._replay(
                connection, context, "submitBusinessDocument", key, request_digest
            )
            if replay is not None:
                view = SubmissionView.model_validate(replay)
                if view.request_id is None:
                    raise ValueError("原提交命令缺少业务请求编号")
                row = self._request_row(
                    connection, context, _uuid(view.request_id), for_update=True
                )
                return self._submission_view(connection, context, row, duplicate=view.duplicate)
            snapshot = self.authority.read(
                connection, context, body.case_number, for_update=True
            )
            if str(snapshot.approval_id) != body.approval_id:
                raise FulfillmentFailure(409, "APPROVAL_CHANGED", "原审批与当前对象不一致")
            if snapshot.approval_parameter_digest != body.approval_parameter_digest:
                raise FulfillmentFailure(409, "APPROVAL_PARAMETER_CHANGED", "审批参数已经变化")
            if not body.verified:
                raise FulfillmentFailure(422, "VERIFICATION_REQUIRED", "需要先核对当前对象与授权")
            if not snapshot.can_submit:
                failed = [check.name for check in snapshot.checks if not check.passed]
                raise FulfillmentFailure(
                    409,
                    "SUBMISSION_CHECK_FAILED",
                    "提交前核验未通过：" + "、".join(failed),
                )
            business_key = self._business_key(snapshot)
            existing = (
                connection.execute(
                    select(store.source_request)
                    .where(
                        store.source_request.c.environment_id == str(context.environment_id),
                        store.source_request.c.organization_id
                        == str(context.organization_id),
                        store.source_request.c.idempotency_key == business_key,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            now = datetime.now(UTC)
            if existing is not None:
                state = SubmissionState(str(existing["state"]))
                if state is not SubmissionState.PREPARED:
                    view = self._submission_view(
                        connection, context, existing, duplicate=True
                    )
                    self._remember(
                        connection,
                        context,
                        operation="submitBusinessDocument",
                        key=key,
                        digest=request_digest,
                        resource_id=_uuid(existing["request_id"]),
                        version=int(existing["version"]),
                        response=view.model_dump(mode="json"),
                    )
                    return view
                request_id = _uuid(existing["request_id"])
                connection.execute(
                    store.source_request.update()
                    .where(
                        store.source_request.c.environment_id
                        == str(context.environment_id),
                        store.source_request.c.organization_id
                        == str(context.organization_id),
                        store.source_request.c.request_id == str(request_id),
                    )
                    .values(
                        state=SubmissionState.SUBMITTING.value,
                        attempt_count=int(existing["attempt_count"]) + 1,
                        updated_at=now,
                        version=int(existing["version"]) + 1,
                    )
                )
            else:
                request_id = store.new_id()
                connection.execute(
                    store.source_request.insert().values(
                        environment_id=str(context.environment_id),
                        organization_id=str(context.organization_id),
                        request_id=str(request_id),
                        version=1,
                        created_at=now,
                        created_by=str(context.initiator_id),
                        updated_at=now,
                        request_number=self._request_number(snapshot),
                        case_id=str(snapshot.case_id),
                        case_number=snapshot.case_number,
                        approval_id=str(snapshot.approval_id),
                        approval_number=snapshot.approval_number,
                        approval_parameter_digest=snapshot.approval_parameter_digest,
                        idempotency_key=business_key,
                        parameter_digest=self._parameter_digest(snapshot),
                        sku=snapshot.sku,
                        product_name=snapshot.product_name,
                        store_id=snapshot.store_id,
                        store_name=snapshot.store_name,
                        quantity=snapshot.quantity,
                        unit=snapshot.unit,
                        unit_price=snapshot.unit_price,
                        amount=snapshot.amount,
                        approver_id=str(snapshot.approver_id),
                        approver_name=snapshot.approver_name,
                        approval_valid_until=snapshot.approval_valid_until,
                        approval_decided_at=snapshot.approval_decided_at,
                        state=SubmissionState.SUBMITTING.value,
                        attempt_count=1,
                        run_ref=run_ref,
                        submitted_at=None,
                        last_error_code=None,
                        last_error_message=None,
                        source_version=snapshot.stock_source_version,
                        approval_status=snapshot.approval_status,
                        current_stock=snapshot.current_stock,
                        stock_unit=snapshot.stock_unit,
                        stock_as_of=snapshot.stock_as_of,
                        checks=[check.model_dump(mode="json") for check in snapshot.checks],
                    )
                )
                self._audit(
                    connection,
                    context,
                    resource_id=request_id,
                    event_type="submitBusinessDocument",
                    object_ref=f"fulfillment_request/{request_id}",
                    object_version=1,
                    evidence=[snapshot.approval_number, snapshot.approval_parameter_digest],
                )
            self._append_event(
                connection,
                context,
                request_id=str(request_id),
                kind="request.submitting",
                title="提交请求已登记",
                detail=(
                    f"审批 {snapshot.approval_number} · 参数摘要 "
                    f"{self._parameter_digest(snapshot)[:12]}"
                ),
                state_label=SUBMISSION_LABELS[SubmissionState.SUBMITTING],
                occurred_at=now,
                actor_id=context.executor_id,
                applied=True,
                evidence_ref=snapshot.approval_number,
            )
            row = self._request_row(connection, context, request_id)
            dispatching = self._submission_view(connection, context, row)
            if before_dispatch is not None:
                before_dispatch(connection, dispatching)
            self._remember(
                connection,
                context,
                operation="submitBusinessDocument",
                key=key,
                digest=request_digest,
                resource_id=request_id,
                version=int(row["version"]),
                response=dispatching.model_dump(mode="json"),
            )
        return self._send(
            context,
            request_id=request_id,
            snapshot=snapshot,
            key=key,
            request_digest=request_digest,
        )

    def _send(
        self,
        context: TrustedExecutionContext,
        *,
        request_id: UUID,
        snapshot: AuthoritySnapshot,
        key: str,
        request_digest: str,
    ) -> SubmissionView:
        request_number = self._request_number(snapshot)
        business_key = self._business_key(snapshot)
        intent = SourceIntent(
            request_number=request_number,
            idempotency_key=business_key,
            parameter_digest=self._parameter_digest(snapshot),
            case_number=snapshot.case_number,
            approval_number=snapshot.approval_number,
            sku=snapshot.sku,
            product_name=snapshot.product_name,
            store_id=snapshot.store_id,
            store_name=snapshot.store_name,
            quantity=snapshot.quantity,
            unit=snapshot.unit,
            unit_price=snapshot.unit_price,
            amount=snapshot.amount,
            approver_name=snapshot.approver_name,
        )
        try:
            submission = self.source.submit(context, intent)
        except SourceFailure as error:
            return self._finish_source_failure(
                context,
                request_id=request_id,
                key=key,
                request_digest=request_digest,
                error=error,
            )
        if submission.accepted and not self._complete_source_receipt(submission):
            return self._finish_source_failure(
                context,
                request_id=request_id,
                key=key,
                request_digest=request_digest,
                error=SourceFailure(
                    502,
                    "SOURCE_RECEIPT_INCOMPLETE",
                    "原系统返回的单据回执字段不完整",
                    unknown=True,
                ),
            )
        with self._transaction(context) as connection:
            row = self._request_row(connection, context, request_id, for_update=True)
            now = datetime.now(UTC)
            if SubmissionState(str(row["state"])) is SubmissionState.ACCEPTED:
                return self._finish_submission_command(
                    connection, context, row, key, request_digest
                )
            if not submission.accepted:
                state = SubmissionState.REJECTED
                connection.execute(
                    store.source_request.update()
                    .where(
                        store.source_request.c.environment_id
                        == str(context.environment_id),
                        store.source_request.c.organization_id
                        == str(context.organization_id),
                        store.source_request.c.request_id == str(request_id),
                    )
                    .values(
                        state=state.value,
                        updated_at=now,
                        version=int(row["version"]) + 1,
                        last_error_code=submission.rejection_code or "SOURCE_REJECTED",
                        last_error_message=submission.detail,
                    )
                )
                record_source_outcome(
                    connection,
                    context.environment_id,
                    context.organization_id,
                    request_id,
                    Status1.Rejected,
                )
                self._append_event(
                    connection,
                    context,
                    request_id=str(request_id),
                    kind="request.rejected",
                    title="原系统拒绝接收",
                    detail=submission.detail,
                    state_label=SUBMISSION_LABELS[state],
                    occurred_at=submission.received_at,
                    actor_id=context.executor_id,
                    applied=True,
                )
                self._audit(
                    connection,
                    context,
                    resource_id=request_id,
                    event_type="businessDocumentRejected",
                    object_ref=f"fulfillment_request/{request_id}",
                    object_version=int(row["version"]) + 1,
                    evidence=[submission.detail],
                    outcome=Outcome.Rejected,
                )
                updated = self._request_row(connection, context, request_id)
                return self._finish_submission_command(
                    connection, context, updated, key, request_digest
                )
            self._accept_source_receipt(connection, context, row, submission)
            updated = self._request_row(connection, context, request_id)
            return self._finish_submission_command(
                connection, context, updated, key, request_digest
            )

    def _finish_submission_command(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        key: str,
        digest: str,
    ) -> SubmissionView:
        view = self._submission_view(connection, context, row)
        completed = connection.execute(
            store.command.update()
            .where(
                store.command.c.environment_id == str(context.environment_id),
                store.command.c.organization_id == str(context.organization_id),
                store.command.c.operation == "submitBusinessDocument",
                store.command.c.idempotency_key == key,
                store.command.c.parameter_hash == digest,
                store.command.c.resource_id == str(row["request_id"]),
                store.command.c.response["state"].astext == SubmissionState.SUBMITTING.value,
            )
            .values(result_version=int(row["version"]), response=view.model_dump(mode="json"))
            .returning(store.command.c.command_id)
        ).scalar_one_or_none()
        if completed is None:
            raise FulfillmentFailure(
                409, "SUBMISSION_COMMAND_CHANGED", "原提交请求与当前回执不一致"
            )
        return view

    @staticmethod
    def _complete_source_receipt(receipt: SourceSubmission) -> bool:
        return (
            receipt.accepted
            and bool(receipt.document_number and receipt.document_number.strip())
            and bool(receipt.source_event_id and receipt.source_event_id.strip())
            and bool(receipt.source_system.strip())
            and receipt.state in DocumentState
            and receipt.received_at.utcoffset() is not None
        )

    def _accept_source_receipt(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        receipt: SourceSubmission,
        *,
        query_reason: str | None = None,
    ) -> None:
        document_number = receipt.document_number
        source_event_id = receipt.source_event_id
        if not document_number or not source_event_id or not self._complete_source_receipt(receipt):
            raise FulfillmentFailure(502, "SOURCE_RECEIPT_INCOMPLETE", "原单据回执字段不完整")
        document_state = _document_state(receipt.state)
        request_id = str(row["request_id"])
        environment_id = str(context.environment_id)
        organization_id = str(context.organization_id)
        version = int(row["version"]) + 1
        now = datetime.now(UTC)
        connection.execute(
            store.source_request.update()
            .where(
                store.source_request.c.environment_id == environment_id,
                store.source_request.c.organization_id == organization_id,
                store.source_request.c.request_id == request_id,
            )
            .values(
                state=SubmissionState.ACCEPTED.value,
                submitted_at=receipt.received_at,
                updated_at=now,
                version=version,
                last_error_code=None,
                last_error_message=None,
            )
        )
        document_id = store.new_id()
        connection.execute(
            store.source_document.insert().values(
                environment_id=environment_id,
                organization_id=organization_id,
                document_id=str(document_id),
                version=1,
                created_at=now,
                created_by=str(context.executor_id),
                updated_at=now,
                request_id=request_id,
                document_number=document_number,
                source_system=receipt.source_system,
                source_event_id=source_event_id,
                source_version=source_event_id,
                state=document_state.value,
                issued_at=receipt.received_at,
                payload={"detail": receipt.detail, "document_number": document_number},
            )
        )
        self._append_event(
            connection,
            context,
            request_id=request_id,
            kind="request.accepted" if query_reason is None else "request.queried",
            title="原系统接收" if query_reason is None else "原请求查询已确认",
            detail=f"{document_number} · {receipt.detail}",
            state_label=DOCUMENT_LABELS[document_state],
            occurred_at=receipt.received_at,
            actor_id=context.executor_id,
            applied=True,
            source_event_id=source_event_id,
            source_version=source_event_id,
            evidence_ref=document_number,
        )
        request_after = self._request_row(connection, context, _uuid(request_id))
        checks = self._receipt_checks(
            request_after, document_number=document_number, source_event_id=source_event_id
        )
        passed = sum(check.passed for check in checks)
        evidence_id = store.new_id()
        connection.execute(
            store.receipt_evidence.insert().values(
                environment_id=environment_id,
                organization_id=organization_id,
                evidence_id=str(evidence_id),
                request_id=request_id,
                document_id=str(document_id),
                source_event_id=source_event_id,
                request_number=str(row["request_number"]),
                input_summary=(
                    f"{row['product_name']} · {store.decimal_text(Decimal(str(row['quantity'])))} "
                    f"{row['unit']} · {row['store_name']}"
                ),
                output_summary=(
                    f"单据 {document_number} 已创建，当前状态{DOCUMENT_LABELS[document_state]}"
                ),
                result_at=receipt.received_at,
                checks=[check.model_dump(mode="json") for check in checks],
                passed_count=passed,
                total_count=len(checks),
                integrity_state=(
                    IntegrityState.Complete.value
                    if passed == len(checks)
                    else IntegrityState.Gap.value
                ),
                evidence_ref=source_event_id,
            )
        )
        record_source_receipt(
            connection,
            context.environment_id,
            context.organization_id,
            _uuid(request_id),
            source_event_id=source_event_id,
            source_version=source_event_id,
            source_state=document_state.value,
            received_at=receipt.received_at,
            payload_ref=evidence_id,
        )
        record_source_outcome(
            connection,
            context.environment_id,
            context.organization_id,
            _uuid(request_id),
            Status1.Verified if passed == len(checks) else Status1.Accepted,
        )
        self._audit(
            connection,
            context,
            resource_id=document_id if query_reason is None else _uuid(request_id),
            event_type="businessDocumentAccepted"
            if query_reason is None
            else "queryBusinessDocument",
            object_ref=(
                f"source_document/{document_id}"
                if query_reason is None
                else f"fulfillment_request/{request_id}"
            ),
            object_version=1 if query_reason is None else version,
            evidence=[document_number, source_event_id]
            if query_reason is None
            else [document_number, source_event_id, query_reason],
            outcome=Outcome.Accepted,
        )

    def _finish_source_failure(
        self,
        context: TrustedExecutionContext,
        *,
        request_id: UUID,
        key: str,
        request_digest: str,
        error: SourceFailure,
    ) -> SubmissionView:
        with self._transaction(context) as connection:
            row = self._request_row(connection, context, request_id, for_update=True)
            if SubmissionState(str(row["state"])) not in {
                SubmissionState.SUBMITTING,
                SubmissionState.UNKNOWN,
            }:
                return self._finish_submission_command(
                    connection, context, row, key, request_digest
                )
            state = (
                SubmissionState.UNKNOWN if error.unknown else SubmissionState.FAILED
            )
            now = datetime.now(UTC)
            connection.execute(
                store.source_request.update()
                .where(
                    store.source_request.c.environment_id == str(context.environment_id),
                    store.source_request.c.organization_id
                    == str(context.organization_id),
                    store.source_request.c.request_id == str(request_id),
                )
                .values(
                    state=state.value,
                    updated_at=now,
                    version=int(row["version"]) + 1,
                    last_error_code=error.code,
                    last_error_message=error.message,
                )
            )
            record_source_outcome(
                connection,
                context.environment_id,
                context.organization_id,
                request_id,
                Status1.Unknown if error.unknown else Status1.NotExecuted,
            )
            self._append_event(
                connection,
                context,
                request_id=str(request_id),
                kind=("request.unknown" if error.unknown else "request.failed"),
                title=("写入结果未知" if error.unknown else "提交失败"),
                detail=error.message,
                state_label=SUBMISSION_LABELS[state],
                occurred_at=now,
                actor_id=context.executor_id,
                applied=True,
            )
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type=(
                    "businessDocumentUnknown" if error.unknown else "businessDocumentFailed"
                ),
                object_ref=f"fulfillment_request/{request_id}",
                object_version=int(row["version"]) + 1,
                evidence=[error.code, error.message],
                outcome=Outcome.Unknown if error.unknown else Outcome.Failed,
            )
            updated = self._request_row(connection, context, request_id)
            return self._finish_submission_command(
                connection, context, updated, key, request_digest
            )

    def _receipt_checks(
        self,
        row: RowMapping,
        *,
        document_number: str | None,
        source_event_id: str | None,
    ) -> list[ReceiptCheckView]:
        return [
            ReceiptCheckView(
                name="原请求编号",
                passed=bool(row["request_number"]),
                detail=str(row["request_number"]),
            ),
            ReceiptCheckView(
                name="参数摘要",
                passed=bool(row["parameter_digest"]),
                detail=str(row["parameter_digest"]),
            ),
            ReceiptCheckView(
                name="审批编号",
                passed=bool(row["approval_number"]),
                detail=str(row["approval_number"]),
            ),
            ReceiptCheckView(
                name="源单据编号",
                passed=bool(document_number),
                detail=document_number or "源系统未返回",
            ),
            ReceiptCheckView(
                name="业务状态",
                passed=SubmissionState(str(row["state"])) is SubmissionState.ACCEPTED,
                detail=SUBMISSION_LABELS[SubmissionState(str(row["state"]))],
            ),
            ReceiptCheckView(
                name="来源事件",
                passed=bool(source_event_id),
                detail=source_event_id or "源系统未返回事件编号",
            ),
            ReceiptCheckView(
                name="提交时间",
                passed=row["submitted_at"] is not None,
                detail=(
                    "尚未记录"
                    if row["submitted_at"] is None
                    else _utc(row["submitted_at"]).isoformat()
                ),
            ),
        ]

    def get_submission(
        self, context: TrustedExecutionContext, request_id: UUID
    ) -> SubmissionView:
        self._require_action(context, "fulfillment.submission.read")
        with self._transaction(context) as connection:
            row = self._request_row(connection, context, request_id)
            return self._submission_view(connection, context, row)

    def query_submission(
        self,
        context: TrustedExecutionContext,
        request_id: UUID,
        body: SubmissionQueryInput,
        key: str,
        *,
        original_wait: WaitResult | None = None,
    ) -> SubmissionView:
        self._require_action(context, "fulfillment.submission.query")
        operation = "queryBusinessDocument"
        request_digest = _digest(body.model_dump(mode="json"))
        queryable = {SubmissionState.SUBMITTING, SubmissionState.UNKNOWN}
        with self._transaction(context) as connection:
            self._lock_command_key(connection, context, "query", key)
            replay = self._replay(
                connection, context, operation, key, request_digest, resource_id=request_id
            )
            row = self._request_row(connection, context, request_id, for_update=True)
            if original_wait is not None:
                self._verify_original_wait(context, row, original_wait)
            current = self._submission_view(connection, context, row)
            if replay is not None:
                return current
            reserved_version = int(row["version"])
            self._remember(
                connection,
                context,
                operation=operation,
                key=key,
                digest=request_digest,
                resource_id=request_id,
                version=reserved_version,
                response=current.model_dump(mode="json"),
            )
            if current.state not in queryable:
                return current
            business_key = str(row["idempotency_key"])
            original_digest = str(row["parameter_digest"])

        lookup = self.source.query(context, business_key)
        if lookup.idempotency_key != business_key or (
            lookup.receipt is not None and lookup.parameter_digest != original_digest
        ):
            raise FulfillmentFailure(502, "SOURCE_RECEIPT_MISMATCH", "来源回执与原请求不一致")

        with self._transaction(context) as connection:
            row = self._request_row(connection, context, request_id, for_update=True)
            if original_wait is not None:
                self._verify_original_wait(context, row, original_wait)
            if (row["idempotency_key"], row["parameter_digest"]) != (business_key, original_digest):
                raise FulfillmentFailure(409, "SOURCE_REQUEST_CHANGED", "原业务请求已变化")
            if SubmissionState(str(row["state"])) not in queryable:
                updated = row
            elif lookup.receipt is not None:
                self._accept_source_receipt(
                    connection, context, row, lookup.receipt, query_reason=body.reason
                )
                updated = self._request_row(connection, context, request_id)
            else:
                now = datetime.now(UTC)
                connection.execute(
                    store.source_request.update()
                    .where(
                        store.source_request.c.environment_id
                        == str(context.environment_id),
                        store.source_request.c.organization_id
                        == str(context.organization_id),
                        store.source_request.c.request_id == str(request_id),
                    )
                    .values(
                        state=SubmissionState.UNKNOWN.value,
                        updated_at=now,
                        version=int(row["version"]) + 1,
                        last_error_code="SOURCE_NOT_FOUND",
                        last_error_message=lookup.detail,
                    )
                )
                self._append_event(
                    connection,
                    context,
                    request_id=str(request_id),
                    kind="request.queried",
                    title="原请求仍无确定回执",
                    detail=lookup.detail,
                    state_label=SUBMISSION_LABELS[SubmissionState.UNKNOWN],
                    occurred_at=now,
                    actor_id=context.executor_id,
                    applied=True,
                )
                self._audit(
                    connection,
                    context,
                    resource_id=request_id,
                    event_type="queryBusinessDocument",
                    object_ref=f"fulfillment_request/{request_id}",
                    object_version=int(row["version"]) + 1,
                    evidence=[body.reason, lookup.detail],
                    outcome=Outcome.Unknown,
                )
                updated = self._request_row(connection, context, request_id)
            view = self._submission_view(connection, context, updated)
            saved = connection.execute(
                store.command.update()
                .where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                    store.command.c.resource_id == str(request_id),
                    store.command.c.parameter_hash == request_digest,
                    store.command.c.result_version == reserved_version,
                )
                .values(
                    result_version=int(updated["version"]), response=view.model_dump(mode="json")
                )
                .returning(store.command.c.command_id)
            ).scalar_one_or_none()
            if saved is None:
                raise FulfillmentFailure(409, "SOURCE_QUERY_CHANGED", "原查询登记与当前回执不一致")
            return view

    @staticmethod
    def _verify_original_wait(
        context: TrustedExecutionContext, row: RowMapping, wait: WaitResult
    ) -> None:
        version = wait.object_version
        if (
            wait.kind is not WaitKind.UNKNOWN_WRITE
            or wait.source_ref != f"fulfillment_request/{wait.object_id}"
            or (wait.environment_id, wait.organization_id)
            != (context.environment_id, context.organization_id)
            or context.resource_id not in {wait.organization_id, wait.object_id}
            or (row["request_id"], row["run_ref"], row["parameter_digest"])
            != (str(wait.object_id), str(wait.run_id), wait.parameter_hash)
            or row["attempt_count"] < 1
            or not (version.isascii() and version.isdecimal() and len(version) <= 19)
            or not 1 <= int(version) <= int(row["version"])
        ):
            raise FulfillmentFailure(
                403, "ORIGINAL_WRITE_SCOPE_DENIED", "原请求与当前运行等待不一致"
            )

    def verify_unknown_wait(self, context: TrustedExecutionContext, wait: WaitResult) -> bool:
        self._require_action(context, "fulfillment.submission.submit")
        with self._transaction(context) as connection:
            row = self._request_row(connection, context, wait.object_id)
            self._verify_original_wait(context, row, wait)
            return (
                row["state"] == SubmissionState.UNKNOWN.value
                and str(row["version"]) == wait.object_version
            )

    def _event_views(self, rows: list[RowMapping]) -> list[ExecutionEventView]:
        return [
            ExecutionEventView(
                event_id=str(row["event_id"]),
                sequence=str(row["sequence"]),
                kind=str(row["kind"]),
                title=str(row["title"]),
                detail=str(row["detail"]),
                state_label=str(row["state_label"]),
                occurred_at=_utc(row["occurred_at"]),
                actor_id=str(row["actor_id"]),
                source_event_id=(
                    None if row["source_event_id"] is None else str(row["source_event_id"])
                ),
                source_version=(
                    None if row["source_version"] is None else str(row["source_version"])
                ),
                applied=bool(row["applied"]),
                evidence_ref=(
                    None if row["evidence_ref"] is None else str(row["evidence_ref"])
                ),
            )
            for row in rows
        ]

    def execution(
        self, context: TrustedExecutionContext, request_id: UUID
    ) -> ExecutionRecordView:
        self._require_action(context, "fulfillment.submission.read")
        with self._transaction(context) as connection:
            row = self._request_row(connection, context, request_id)
            events = self._event_rows(connection, context, str(request_id))
            receipt_row = self._receipt_row(connection, context, str(request_id))
            return ExecutionRecordView(
                request=self._submission_view(connection, context, row),
                events=self._event_views(events),
                receipt=None if receipt_row is None else self._receipt_view(receipt_row),
            )

    def evidence(
        self, context: TrustedExecutionContext, request_id: UUID
    ) -> ReceiptEvidenceView:
        self._require_action(context, "fulfillment.submission.read")
        with self._transaction(context) as connection:
            self._request_row(connection, context, request_id)
            receipt_row = self._receipt_row(connection, context, str(request_id))
            if receipt_row is None:
                raise FulfillmentFailure(
                    404, "RECEIPT_UNAVAILABLE", "当前请求尚无业务回执证据"
                )
            return self._receipt_view(receipt_row)

    def _object_filters(
        self, status: str | None, query: str | None
    ) -> list[Any]:
        clauses: list[Any] = []
        if status is not None:
            clauses.append(store.source_request.c.state == status)
        if query:
            needle = f"%{query.strip()}%"
            clauses.append(
                store.source_request.c.request_number.ilike(needle)
                | store.source_request.c.case_number.ilike(needle)
                | store.source_request.c.product_name.ilike(needle)
                | store.source_request.c.store_name.ilike(needle)
            )
        return clauses

    def list_business_objects(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> BusinessObjectPage:
        self._require_action(context, "fulfillment.duplicate.read")
        offset = 0 if cursor is None else int(cursor)
        with self._transaction(context) as connection:
            clauses = self._object_filters(status, query)
            base = (
                select(store.source_request)
                .where(
                    store.source_request.c.environment_id == str(context.environment_id),
                    store.source_request.c.organization_id
                    == str(context.organization_id),
                    *clauses,
                )
                .order_by(
                    store.source_request.c.updated_at.desc(),
                    store.source_request.c.request_id,
                )
            )
            total = int(
                connection.execute(
                    select(func.count()).select_from(base.subquery())
                ).scalar_one()
            )
            rows = list(
                connection.execute(base.offset(offset).limit(limit)).mappings()
            )
            items = [
                self._submission_view(connection, context, row) for row in rows
            ]
            next_cursor = str(offset + limit) if offset + limit < total else None
            return BusinessObjectPage(
                items=items,
                next_cursor=next_cursor,
                total=total,
                as_of=datetime.now(UTC),
            )

    def _recovery_views(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        subject_type: str,
        subject_id: str,
    ) -> list[RecoveryRecordView]:
        rows = connection.execute(
            select(store.recovery_record)
            .where(
                store.recovery_record.c.environment_id == str(context.environment_id),
                store.recovery_record.c.organization_id == str(context.organization_id),
                store.recovery_record.c.subject_type == subject_type,
                store.recovery_record.c.subject_id == subject_id,
            )
            .order_by(store.recovery_record.c.created_at)
        ).mappings()
        return [
            RecoveryRecordView(
                record_id=str(row["record_id"]),
                subject_type=str(row["subject_type"]),
                subject_id=str(row["subject_id"]),
                reason=str(row["reason"]),
                result=str(row["result"]),
                actor_id=str(row["actor_id"]),
                actor_name=str(row["actor_name"]),
                created_at=_utc(row["created_at"]),
            )
            for row in rows
        ]

    def _duplicate_view(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> DuplicateCheckView:
        request_id = str(row["request_id"])
        request_view = self._submission_view(connection, context, row)
        document_row = self._document_row(connection, context, request_id)
        documents = (
            [] if document_row is None else [self._document_view(document_row, row)]
        )
        events = self._event_rows(connection, context, request_id)
        same_key = int(
            connection.execute(
                select(func.count())
                .select_from(store.source_request)
                .where(
                    store.source_request.c.environment_id == str(context.environment_id),
                    store.source_request.c.organization_id
                    == str(context.organization_id),
                    store.source_request.c.idempotency_key == str(row["idempotency_key"]),
                )
            ).scalar_one()
        )
        records = self._recovery_views(
            connection, context, "duplicate_check", request_id
        )
        return DuplicateCheckView(
            request=request_view,
            documents=documents,
            events=self._event_views(events),
            same_key_count=same_key,
            write_attempts=int(row["attempt_count"]),
            duplicate=same_key > 1 or len(documents) > 1,
            records=records,
        )

    def duplicate_check(
        self, context: TrustedExecutionContext, request_id: UUID
    ) -> DuplicateCheckView:
        self._require_action(context, "fulfillment.duplicate.read")
        with self._transaction(context) as connection:
            row = self._request_row(connection, context, request_id)
            return self._duplicate_view(connection, context, row)

    def record_duplicate_check(
        self,
        context: TrustedExecutionContext,
        request_id: UUID,
        body: RecoveryRecordInput,
        key: str,
    ) -> DuplicateCheckView:
        self._require_action(context, "fulfillment.duplicate.check")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "recordDuplicateRequestCheck", key, request_digest
            )
            if replay is not None:
                return DuplicateCheckView.model_validate(replay)
            row = self._request_row(connection, context, request_id, for_update=True)
            if not body.verified:
                raise FulfillmentFailure(422, "VERIFICATION_REQUIRED", "需要先核对原请求与幂等键")
            result = (
                f"已定位原请求 {row['request_number']}，提交次数 {row['attempt_count']}，"
                "未创建重复请求"
            )
            connection.execute(
                store.recovery_record.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    record_id=str(store.new_id()),
                    subject_type="duplicate_check",
                    subject_id=str(request_id),
                    reason=body.reason,
                    result=result,
                    actor_id=str(context.executor_id),
                    actor_name=self._name_for(context.executor_id),
                    created_at=datetime.now(UTC),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=request_id,
                event_type="recordDuplicateRequestCheck",
                object_ref=f"fulfillment_request/{request_id}",
                object_version=int(row["version"]),
                evidence=[str(row["idempotency_key"]), body.reason],
            )
            view = self._duplicate_view(connection, context, row)
            self._remember(
                connection,
                context,
                operation="recordDuplicateRequestCheck",
                key=key,
                digest=request_digest,
                resource_id=request_id,
                version=int(row["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def business_acceptance(
        self, context: TrustedExecutionContext, run_ref: str
    ) -> BusinessAcceptanceView:
        self._require_action(context, "fulfillment.acceptance.read")
        with self._transaction(context) as connection:
            return self._acceptance_view(connection, context, run_ref)

    def _acceptance_view(
        self, connection: Connection, context: TrustedExecutionContext, run_ref: str
    ) -> BusinessAcceptanceView:
        request_row = (
            connection.execute(
                select(store.source_request)
                .where(
                    store.source_request.c.environment_id == str(context.environment_id),
                    store.source_request.c.organization_id
                    == str(context.organization_id),
                    store.source_request.c.run_ref == run_ref,
                )
                .order_by(store.source_request.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        acceptance_row = (
            connection.execute(
                select(store.business_acceptance)
                .where(
                    store.business_acceptance.c.environment_id
                    == str(context.environment_id),
                    store.business_acceptance.c.organization_id
                    == str(context.organization_id),
                    store.business_acceptance.c.run_ref == run_ref,
                )
                .order_by(store.business_acceptance.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        run_state = (
            None
            if self.run_states is None
            else self.run_states.read(connection, context, run_ref)
        )
        request_view = (
            None
            if request_row is None
            else self._submission_view(connection, context, request_row)
        )
        acceptance = (
            None
            if acceptance_row is None
            else AcceptanceRecordView(
                acceptance_id=str(acceptance_row["acceptance_id"]),
                run_ref=str(acceptance_row["run_ref"]),
                request_id=(
                    None
                    if acceptance_row["request_id"] is None
                    else str(acceptance_row["request_id"])
                ),
                decision=AcceptanceDecision(str(acceptance_row["decision"])),
                decision_label=ACCEPTANCE_LABELS[
                    AcceptanceDecision(str(acceptance_row["decision"]))
                ],
                reason=str(acceptance_row["reason"]),
                evidence=[str(item) for item in acceptance_row["evidence"]],
                confirmed_by=str(acceptance_row["confirmed_by"]),
                confirmed_name=str(acceptance_row["confirmed_name"]),
                created_at=_utc(acceptance_row["created_at"]),
            )
        )
        evidence_refs: list[str] = []
        if request_row is not None:
            evidence_refs.append(str(request_row["approval_number"]))
            document_row = self._document_row(
                connection, context, str(request_row["request_id"])
            )
            if document_row is not None:
                evidence_refs.append(str(document_row["document_number"]))
            receipt_row = self._receipt_row(
                connection, context, str(request_row["request_id"])
            )
            if receipt_row is not None:
                evidence_refs.append(str(receipt_row["evidence_ref"]))
        missing = [
            name
            for name, value in (
                ("计量状态", None),
                ("审计状态", None),
            )
            if value is None
        ]
        return BusinessAcceptanceView(
            run_ref=run_ref,
            execution_state=(
                None if run_state is None else run_state.execution_state
            ),
            execution_label=(
                "尚未取得" if run_state is None else run_state.execution_state
            ),
            business_state=(
                None if acceptance is None else acceptance.decision.value
            ),
            business_label=(
                "尚未确认"
                if acceptance is None
                else ACCEPTANCE_LABELS[acceptance.decision]
            ),
            metering_state=None,
            metering_label="尚未取得",
            audit_state=None,
            audit_label="尚未取得",
            not_available_reason=(
                "计量与审计状态由调用费用与审计入口提供，本页仅登记业务接收"
                if missing
                else None
            ),
            request=request_view,
            acceptance=acceptance,
            evidence_refs=evidence_refs,
            can_confirm=(
                request_view is not None
                and request_view.state is SubmissionState.ACCEPTED
                and (acceptance is None or acceptance.decision is not AcceptanceDecision.ACCEPTED)
            ),
        )

    def confirm_acceptance(
        self,
        context: TrustedExecutionContext,
        body: AcceptanceCreateInput,
        key: str,
    ) -> BusinessAcceptanceView:
        self._require_action(context, "fulfillment.acceptance.confirm")
        request_digest = _digest(body.model_dump(mode="json"))
        request_id = _uuid(body.request_id)
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "confirmBusinessAcceptance", key, request_digest
            )
            if replay is not None:
                return BusinessAcceptanceView.model_validate(replay)
            row = self._request_row(connection, context, request_id, for_update=True)
            if not body.verified:
                raise FulfillmentFailure(422, "VERIFICATION_REQUIRED", "需要先核对原系统与接收记录")
            if SubmissionState(str(row["state"])) is not SubmissionState.ACCEPTED:
                raise FulfillmentFailure(
                    409, "BUSINESS_RESULT_NOT_ACCEPTED", "原系统尚未确认业务单据"
                )
            existing = (
                connection.execute(
                    select(store.business_acceptance).where(
                        store.business_acceptance.c.environment_id
                        == str(context.environment_id),
                        store.business_acceptance.c.organization_id
                        == str(context.organization_id),
                        store.business_acceptance.c.run_ref == body.run_ref,
                        store.business_acceptance.c.request_id == str(request_id),
                        store.business_acceptance.c.decision == body.decision.value,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is None:
                connection.execute(
                    store.business_acceptance.insert().values(
                        environment_id=str(context.environment_id),
                        organization_id=str(context.organization_id),
                        acceptance_id=str(store.new_id()),
                        run_ref=body.run_ref,
                        request_id=str(request_id),
                        decision=body.decision.value,
                        reason=body.reason,
                        evidence=[
                            str(row["approval_number"]),
                            str(row["request_number"]),
                        ],
                        confirmed_by=str(context.executor_id),
                        confirmed_name=self._name_for(context.executor_id),
                        created_at=datetime.now(UTC),
                    )
                )
                self._audit(
                    connection,
                    context,
                    resource_id=request_id,
                    event_type="confirmBusinessAcceptance",
                    object_ref=f"fulfillment_request/{request_id}",
                    object_version=int(row["version"]),
                    evidence=[body.run_ref, body.reason],
                )
            view = self._acceptance_view(connection, context, body.run_ref)
            self._remember(
                connection,
                context,
                operation="confirmBusinessAcceptance",
                key=key,
                digest=request_digest,
                resource_id=request_id,
                version=int(row["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def _fulfillment_row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        fulfillment_id: UUID,
        *,
        for_update: bool = False,
    ) -> RowMapping:
        statement = select(store.fulfillment_record).where(
            store.fulfillment_record.c.environment_id == str(context.environment_id),
            store.fulfillment_record.c.organization_id == str(context.organization_id),
            store.fulfillment_record.c.fulfillment_id == str(fulfillment_id),
        )
        if for_update:
            statement = statement.with_for_update()
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            raise FulfillmentFailure(404, "FULFILLMENT_UNAVAILABLE", "当前范围没有对应履约单")
        return row

    def _difference_rows(
        self, connection: Connection, context: TrustedExecutionContext, fulfillment_id: str
    ) -> list[RowMapping]:
        return list(
            connection.execute(
                select(store.difference_record)
                .where(
                    store.difference_record.c.environment_id
                    == str(context.environment_id),
                    store.difference_record.c.organization_id
                    == str(context.organization_id),
                    store.difference_record.c.fulfillment_id == fulfillment_id,
                )
                .order_by(store.difference_record.c.created_at)
            ).mappings()
        )

    def _fulfillment_event_rows(
        self, connection: Connection, context: TrustedExecutionContext, fulfillment_id: str
    ) -> list[RowMapping]:
        return list(
            connection.execute(
                select(store.fulfillment_event)
                .where(
                    store.fulfillment_event.c.environment_id
                    == str(context.environment_id),
                    store.fulfillment_event.c.organization_id
                    == str(context.organization_id),
                    store.fulfillment_event.c.fulfillment_id == fulfillment_id,
                )
                .order_by(
                    store.fulfillment_event.c.recorded_at.asc().nulls_first(),
                    store.fulfillment_event.c.source_version,
                    store.fulfillment_event.c.occurred_at,
                    store.fulfillment_event.c.event_id,
                )
            ).mappings()
        )

    def _difference_view(self, row: RowMapping) -> DifferenceView:
        kind = DifferenceKind(str(row["kind"]))
        status = DifferenceStatus(str(row["status"]))
        return DifferenceView(
            difference_id=str(row["difference_id"]),
            difference_number=str(row["difference_number"]),
            kind=kind,
            kind_label=DIFFERENCE_LABELS[kind],
            quantity=store.decimal_text(Decimal(str(row["quantity"]))),
            unit=str(row["unit"]),
            reason=str(row["reason"]),
            status=status,
            status_label=DIFFERENCE_STATUS_LABELS[status],
            responsible_id=str(row["responsible_id"]),
            responsible_name=str(row["responsible_name"]),
            created_at=_utc(row["created_at"]),
            resolved_at=(
                None if row["resolved_at"] is None else _utc(row["resolved_at"])
            ),
            source_flow=str(row["source_flow"]),
        )

    def _fulfillment_event_view(self, row: RowMapping) -> FulfillmentEventView:
        kind = str(row["kind"])
        label = {
            "registered": "登记履约",
            "shipped": "发运",
            "received": "签收",
            "completed": "完成确认",
            "cancelled": "原系统取消",
        }.get(kind, kind)
        return FulfillmentEventView(
            event_id=str(row["event_id"]),
            source_event_id=str(row["source_event_id"]),
            source_version=str(row["source_version"]),
            kind=kind,
            kind_label=label,
            shipped_quantity=(
                None
                if row["shipped_quantity"] is None
                else store.decimal_text(Decimal(str(row["shipped_quantity"])))
            ),
            received_quantity=(
                None
                if row["received_quantity"] is None
                else store.decimal_text(Decimal(str(row["received_quantity"])))
            ),
            occurred_at=_utc(row["occurred_at"]),
            detail=str(row["detail"]),
            applied=bool(row["applied"]),
            ignore_reason=(
                None if row["ignore_reason"] is None else str(row["ignore_reason"])
            ),
        )

    def _fulfillment_view(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> FulfillmentView:
        differences = self._difference_rows(
            connection, context, str(row["fulfillment_id"])
        )
        status = FulfillmentStatus(str(row["status"]))
        open_differences = [
            difference
            for difference in differences
            if DifferenceStatus(str(difference["status"]))
            in {DifferenceStatus.PENDING, DifferenceStatus.IN_REVIEW}
        ]
        return FulfillmentView(
            environment_id=str(row["environment_id"]),
            organization_id=str(row["organization_id"]),
            fulfillment_id=str(row["fulfillment_id"]),
            version=str(row["version"]),
            fulfillment_number=str(row["fulfillment_number"]),
            request_id=None if row["request_id"] is None else str(row["request_id"]),
            document_id=None if row["document_id"] is None else str(row["document_id"]),
            document_number=str(row["document_number"]),
            case_id=None if row["case_id"] is None else str(row["case_id"]),
            case_number=None if row["case_number"] is None else str(row["case_number"]),
            sku=str(row["sku"]),
            product_name=str(row["product_name"]),
            store_id=str(row["store_id"]),
            store_name=str(row["store_name"]),
            warehouse=str(row["warehouse"]),
            unit=str(row["unit"]),
            ordered_quantity=store.decimal_text(Decimal(str(row["ordered_quantity"]))),
            shipped_quantity=store.decimal_text(Decimal(str(row["shipped_quantity"]))),
            received_quantity=store.decimal_text(Decimal(str(row["received_quantity"]))),
            status=status,
            status_label=FULFILLMENT_LABELS[status],
            quality_state=str(row["quality_state"]),
            quality_label=_quality_label(str(row["quality_state"])),
            quality_note=None if row["quality_note"] is None else str(row["quality_note"]),
            expected_arrival=(
                None if row["expected_arrival"] is None else _utc(row["expected_arrival"])
            ),
            source_version=str(row["source_version"]),
            source_system=str(row["source_system"]),
            responsible_id=str(row["responsible_id"]),
            responsible_name=str(row["responsible_name"]),
            cancel_requested=bool(row["cancel_requested"]),
            open_difference_count=len(open_differences),
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
            last_event_at=_utc(row["last_event_at"]),
            differences=[self._difference_view(item) for item in differences],
            events=[
                self._fulfillment_event_view(item)
                for item in self._fulfillment_event_rows(
                    connection, context, str(row["fulfillment_id"])
                )
            ],
            can_receive=(
                status
                not in {FulfillmentStatus.COMPLETED, FulfillmentStatus.CANCELLED}
                and Decimal(str(row["received_quantity"]))
                < Decimal(str(row["ordered_quantity"]))
            ),
            can_apply_difference=status
            not in {FulfillmentStatus.COMPLETED, FulfillmentStatus.CANCELLED},
        )

    def create_fulfillment(
        self,
        context: TrustedExecutionContext,
        body: FulfillmentCreateInput,
        key: str,
    ) -> FulfillmentView:
        self._require_action(context, "fulfillment.record.create")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "registerFulfillment", key, request_digest
            )
            if replay is not None:
                return FulfillmentView.model_validate(replay)
            document_row = (
                connection.execute(
                    select(store.source_document).where(
                        store.source_document.c.environment_id
                        == str(context.environment_id),
                        store.source_document.c.organization_id
                        == str(context.organization_id),
                        store.source_document.c.document_number == body.document_number,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if document_row is None:
                raise FulfillmentFailure(
                    404, "SOURCE_DOCUMENT_UNAVAILABLE", "当前范围没有对应原系统单据"
                )
            request_row = self._request_row(
                connection, context, _uuid(document_row["request_id"])
            )
            existing = (
                connection.execute(
                    select(store.fulfillment_record).where(
                        store.fulfillment_record.c.environment_id
                        == str(context.environment_id),
                        store.fulfillment_record.c.organization_id
                        == str(context.organization_id),
                        store.fulfillment_record.c.document_id
                        == str(document_row["document_id"]),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                view = self._fulfillment_view(connection, context, existing)
                self._remember(
                    connection,
                    context,
                    operation="registerFulfillment",
                    key=key,
                    digest=request_digest,
                    resource_id=_uuid(existing["fulfillment_id"]),
                    version=int(existing["version"]),
                    response=view.model_dump(mode="json"),
                )
                return view
            now = datetime.now(UTC)
            document_state = _document_state(str(document_row["state"]))
            status = {
                DocumentState.PENDING_OUTBOUND: FulfillmentStatus.PENDING,
                DocumentState.SHIPPED: FulfillmentStatus.SHIPPED,
                DocumentState.PARTIALLY_RECEIVED: FulfillmentStatus.PARTIALLY_RECEIVED,
                DocumentState.RECEIVED: FulfillmentStatus.RECEIVED,
                DocumentState.COMPLETED: FulfillmentStatus.COMPLETED,
                DocumentState.CANCELLED: FulfillmentStatus.CANCELLED,
            }[document_state]
            fulfillment_id = store.new_id()
            connection.execute(
                store.fulfillment_record.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    fulfillment_id=str(fulfillment_id),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    fulfillment_number=body.document_number,
                    request_id=str(request_row["request_id"]),
                    document_id=str(document_row["document_id"]),
                    document_number=body.document_number,
                    case_id=str(request_row["case_id"]),
                    case_number=str(request_row["case_number"]),
                    sku=str(request_row["sku"]),
                    product_name=str(request_row["product_name"]),
                    store_id=str(request_row["store_id"]),
                    store_name=str(request_row["store_name"]),
                    warehouse=body.warehouse,
                    unit=str(request_row["unit"]),
                    ordered_quantity=body.ordered_quantity,
                    shipped_quantity=Decimal("0"),
                    received_quantity=Decimal("0"),
                    status=status.value,
                    quality_state="Pending",
                    quality_note=None,
                    expected_arrival=body.expected_arrival,
                    source_version=0,
                    source_system=body.source_system,
                    responsible_id=body.responsible_id,
                    responsible_name=body.responsible_name,
                    cancel_requested=False,
                    last_event_at=now,
                )
            )
            self._append_fulfillment_event(
                connection,
                context,
                fulfillment_id=str(fulfillment_id),
                source_event_id=f"REG-{body.document_number}"[:64],
                source_version=0,
                kind="registered",
                shipped_quantity=Decimal("0"),
                received_quantity=Decimal("0"),
                occurred_at=now,
                detail=f"源单据 {body.document_number} 已登记履约",
                applied=True,
                ignore_reason=None,
                payload={"document_number": body.document_number},
            )
            self._audit(
                connection,
                context,
                resource_id=fulfillment_id,
                event_type="registerFulfillment",
                object_ref=f"fulfillment_record/{fulfillment_id}",
                object_version=1,
                evidence=[body.document_number, body.source_system],
            )
            created = self._fulfillment_row(connection, context, fulfillment_id)
            view = self._fulfillment_view(connection, context, created)
            self._remember(
                connection,
                context,
                operation="registerFulfillment",
                key=key,
                digest=request_digest,
                resource_id=fulfillment_id,
                version=1,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_fulfillments(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> FulfillmentPage:
        self._require_action(context, "fulfillment.record.read")
        return self._list_fulfillments(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    def _list_fulfillments(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> FulfillmentPage:
        offset = 0 if cursor is None else int(cursor)
        clauses: list[Any] = []
        if status is not None:
            clauses.append(store.fulfillment_record.c.status == status)
        if query:
            needle = f"%{query.strip()}%"
            clauses.append(
                store.fulfillment_record.c.fulfillment_number.ilike(needle)
                | store.fulfillment_record.c.document_number.ilike(needle)
                | store.fulfillment_record.c.product_name.ilike(needle)
                | store.fulfillment_record.c.store_name.ilike(needle)
            )
        with self._transaction(context) as connection:
            base = (
                select(store.fulfillment_record)
                .where(
                    store.fulfillment_record.c.environment_id
                    == str(context.environment_id),
                    store.fulfillment_record.c.organization_id
                    == str(context.organization_id),
                    *clauses,
                )
                .order_by(
                    store.fulfillment_record.c.updated_at.desc(),
                    store.fulfillment_record.c.fulfillment_id,
                )
            )
            total = int(
                connection.execute(
                    select(func.count()).select_from(base.subquery())
                ).scalar_one()
            )
            rows = list(connection.execute(base.offset(offset).limit(limit)).mappings())
            items = [
                self._fulfillment_view(connection, context, row) for row in rows
            ]
            return FulfillmentPage(
                items=items,
                next_cursor=str(offset + limit) if offset + limit < total else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def get_fulfillment(
        self, context: TrustedExecutionContext, fulfillment_id: UUID
    ) -> FulfillmentView:
        self._require_action(context, "fulfillment.record.read")
        with self._transaction(context) as connection:
            row = self._fulfillment_row(connection, context, fulfillment_id)
            return self._fulfillment_view(connection, context, row)

    def read_fulfillment_id_for_approval(
        self, context: TrustedExecutionContext, approval_id: UUID
    ) -> str | None:
        self._require_action(context, "fulfillment.record.read")
        record = store.fulfillment_record
        request = store.source_request
        with self._transaction(context) as connection:
            return connection.execute(
                select(record.c.fulfillment_id)
                .join(
                    request,
                    (request.c.environment_id == record.c.environment_id)
                    & (request.c.organization_id == record.c.organization_id)
                    & (request.c.request_id == record.c.request_id),
                )
                .where(
                    record.c.environment_id == str(context.environment_id),
                    record.c.organization_id == str(context.organization_id),
                    request.c.approval_id == str(approval_id),
                )
                .order_by(record.c.updated_at.desc(), record.c.fulfillment_id)
                .limit(1)
            ).scalar_one_or_none()

    def _append_fulfillment_event(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        fulfillment_id: str,
        source_event_id: str,
        source_version: int,
        kind: str,
        shipped_quantity: Decimal | None,
        received_quantity: Decimal | None,
        occurred_at: datetime,
        detail: str,
        applied: bool,
        ignore_reason: str | None,
        payload: dict[str, object],
    ) -> None:
        connection.execute(
            store.fulfillment_event.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                event_id=str(store.new_id()),
                fulfillment_id=fulfillment_id,
                source_event_id=source_event_id,
                source_version=source_version,
                kind=kind,
                shipped_quantity=shipped_quantity,
                received_quantity=received_quantity,
                occurred_at=occurred_at,
                detail=detail,
                applied=applied,
                ignore_reason=ignore_reason,
                payload=payload,
            )
        )

    def ingest_event(
        self,
        context: TrustedExecutionContext,
        fulfillment_id: UUID,
        body: SourceEventInput,
        key: str,
    ) -> FulfillmentView:
        self._require_action(context, "fulfillment.record.ingest")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "ingestFulfillmentEvent", key, request_digest
            )
            if replay is not None:
                return FulfillmentView.model_validate(replay)
            row = self._fulfillment_row(connection, context, fulfillment_id, for_update=True)
            existing = (
                connection.execute(
                    select(store.fulfillment_event).where(
                        store.fulfillment_event.c.environment_id
                        == str(context.environment_id),
                        store.fulfillment_event.c.organization_id
                        == str(context.organization_id),
                        store.fulfillment_event.c.source_event_id
                        == body.source_event_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                view = self._fulfillment_view(connection, context, row)
                self._remember(
                    connection,
                    context,
                    operation="ingestFulfillmentEvent",
                    key=key,
                    digest=request_digest,
                    resource_id=fulfillment_id,
                    version=int(row["version"]),
                    response=view.model_dump(mode="json"),
                )
                return view
            current_version = int(row["source_version"])
            now = datetime.now(UTC)
            if body.source_version <= current_version:
                reason = (
                    f"来源事件版本 {body.source_version} 不晚于当前 {current_version}，"
                    "未覆盖当前事实"
                )
                self._append_fulfillment_event(
                    connection,
                    context,
                    fulfillment_id=str(fulfillment_id),
                    source_event_id=body.source_event_id,
                    source_version=body.source_version,
                    kind=body.kind,
                    shipped_quantity=body.shipped_quantity,
                    received_quantity=body.received_quantity,
                    occurred_at=body.occurred_at,
                    detail=body.detail,
                    applied=False,
                    ignore_reason=reason,
                    payload=body.payload,
                )
                self._audit(
                    connection,
                    context,
                    resource_id=fulfillment_id,
                    event_type="ignoreFulfillmentEvent",
                    object_ref=f"fulfillment_record/{fulfillment_id}",
                    object_version=int(row["version"]),
                    evidence=[body.source_event_id, reason],
                    outcome=Outcome.Succeeded,
                )
                view = self._fulfillment_view(connection, context, row)
                self._remember(
                    connection,
                    context,
                    operation="ingestFulfillmentEvent",
                    key=key,
                    digest=request_digest,
                    resource_id=fulfillment_id,
                    version=int(row["version"]),
                    response=view.model_dump(mode="json"),
                )
                return view
            applied, ignore_reason, status, document_state = self._apply_source_event(
                connection, context, row, body
            )
            connection.execute(
                store.fulfillment_record.update()
                .where(
                    store.fulfillment_record.c.environment_id
                    == str(context.environment_id),
                    store.fulfillment_record.c.organization_id
                    == str(context.organization_id),
                    store.fulfillment_record.c.fulfillment_id == str(fulfillment_id),
                )
                .values(
                    status=status.value,
                    source_version=body.source_version,
                    quality_state=body.quality_state or str(row["quality_state"]),
                    quality_note=(
                        body.quality_note
                        if body.quality_note is not None
                        else row["quality_note"]
                    ),
                    last_event_at=body.occurred_at,
                    updated_at=now,
                    version=int(row["version"]) + 1,
                )
            )
            self._sync_document_state(
                connection, context, row, document_state, now
            )
            self._append_fulfillment_event(
                connection,
                context,
                fulfillment_id=str(fulfillment_id),
                source_event_id=body.source_event_id,
                source_version=body.source_version,
                kind=body.kind,
                shipped_quantity=body.shipped_quantity,
                received_quantity=body.received_quantity,
                occurred_at=body.occurred_at,
                detail=body.detail,
                applied=applied,
                ignore_reason=ignore_reason,
                payload=body.payload,
            )
            self._audit(
                connection,
                context,
                resource_id=fulfillment_id,
                event_type="ingestFulfillmentEvent",
                object_ref=f"fulfillment_record/{fulfillment_id}",
                object_version=int(row["version"]) + 1,
                evidence=[body.source_event_id, body.detail],
            )
            updated = self._fulfillment_row(connection, context, fulfillment_id)
            view = self._fulfillment_view(connection, context, updated)
            self._remember(
                connection,
                context,
                operation="ingestFulfillmentEvent",
                key=key,
                digest=request_digest,
                resource_id=fulfillment_id,
                version=int(updated["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def _apply_source_event(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        body: SourceEventInput,
    ) -> tuple[bool, str | None, FulfillmentStatus, DocumentState]:
        ordered = Decimal(str(row["ordered_quantity"]))
        current_received = Decimal(str(row["received_quantity"]))
        current_status = FulfillmentStatus(str(row["status"]))
        if body.received_quantity is not None and body.received_quantity > ordered:
            raise FulfillmentFailure(422, "RECEIVED_EXCEEDS_ORDERED", "实收数量超过原单据数量")
        if body.kind == "shipped":
            shipped = max(
                Decimal(str(row["shipped_quantity"])),
                Decimal(str(body.shipped_quantity or body.received_quantity or 0)),
            )
            connection.execute(
                store.fulfillment_record.update()
                .where(
                    store.fulfillment_record.c.environment_id
                    == str(context.environment_id),
                    store.fulfillment_record.c.organization_id
                    == str(context.organization_id),
                    store.fulfillment_record.c.fulfillment_id
                    == str(row["fulfillment_id"]),
                )
                .values(shipped_quantity=shipped)
            )
            if current_received >= ordered:
                return True, None, FulfillmentStatus.RECEIVED, DocumentState.RECEIVED
            return True, None, FulfillmentStatus.SHIPPED, DocumentState.SHIPPED
        if body.kind == "received":
            received = max(
                current_received,
                Decimal(str(body.received_quantity or 0)),
            )
            connection.execute(
                store.fulfillment_record.update()
                .where(
                    store.fulfillment_record.c.environment_id
                    == str(context.environment_id),
                    store.fulfillment_record.c.organization_id
                    == str(context.organization_id),
                    store.fulfillment_record.c.fulfillment_id
                    == str(row["fulfillment_id"]),
                )
                .values(received_quantity=received)
            )
            if received >= ordered:
                return True, None, FulfillmentStatus.RECEIVED, DocumentState.RECEIVED
            return (
                True,
                None,
                FulfillmentStatus.PARTIALLY_RECEIVED,
                DocumentState.PARTIALLY_RECEIVED,
            )
        if body.kind == "completed":
            open_differences = int(
                connection.execute(
                    select(func.count())
                    .select_from(store.difference_record)
                    .where(
                        store.difference_record.c.environment_id
                        == str(context.environment_id),
                        store.difference_record.c.organization_id
                        == str(context.organization_id),
                        store.difference_record.c.fulfillment_id
                        == str(row["fulfillment_id"]),
                        store.difference_record.c.status.in_(
                            [
                                DifferenceStatus.PENDING.value,
                                DifferenceStatus.IN_REVIEW.value,
                            ]
                        ),
                    )
                ).scalar_one()
            )
            if current_received < ordered or open_differences > 0:
                reason = "未满足全部签收与差异处理条件，不能标记完成"
                return False, reason, current_status, self._document_state_for_status(
                    current_status
                )
            return True, None, FulfillmentStatus.COMPLETED, DocumentState.COMPLETED
        if body.kind == "cancelled":
            return True, None, FulfillmentStatus.CANCELLED, DocumentState.CANCELLED
        raise FulfillmentFailure(422, "SOURCE_EVENT_KIND_INVALID", "未登记的原系统事件类型")

    def _document_state_for_status(self, status: FulfillmentStatus) -> DocumentState:
        return {
            FulfillmentStatus.PENDING: DocumentState.PENDING_OUTBOUND,
            FulfillmentStatus.SHIPPED: DocumentState.SHIPPED,
            FulfillmentStatus.PARTIALLY_RECEIVED: DocumentState.PARTIALLY_RECEIVED,
            FulfillmentStatus.RECEIVED: DocumentState.RECEIVED,
            FulfillmentStatus.COMPLETED: DocumentState.COMPLETED,
            FulfillmentStatus.CANCELLED: DocumentState.CANCELLED,
            FulfillmentStatus.DIFFERENCED: DocumentState.PARTIALLY_RECEIVED,
        }[status]

    def _sync_document_state(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        fulfillment_row: RowMapping,
        state: DocumentState,
        now: datetime,
    ) -> None:
        document_id = fulfillment_row["document_id"]
        if document_id is None:
            return
        connection.execute(
            store.source_document.update()
            .where(
                store.source_document.c.environment_id == str(context.environment_id),
                store.source_document.c.organization_id
                == str(context.organization_id),
                store.source_document.c.document_id == str(document_id),
            )
            .values(state=state.value, updated_at=now, version=store.source_document.c.version + 1)
        )

    def receive(
        self,
        context: TrustedExecutionContext,
        fulfillment_id: UUID,
        body: ReceiptCreateInput,
        key: str,
    ) -> FulfillmentView:
        self._require_action(context, "fulfillment.record.receive")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "registerFulfillmentReceipt", key, request_digest
            )
            if replay is not None:
                return FulfillmentView.model_validate(replay)
            row = self._fulfillment_row(connection, context, fulfillment_id, for_update=True)
            if str(row["version"]) != body.expected_version:
                raise FulfillmentFailure(409, "RESOURCE_VERSION_CONFLICT", "履约记录已经被更新")
            if not body.verified:
                raise FulfillmentFailure(422, "VERIFICATION_REQUIRED", "需要先核对原单据与批次")
            ordered = Decimal(str(row["ordered_quantity"]))
            current = Decimal(str(row["received_quantity"]))
            if body.received_quantity < current:
                raise FulfillmentFailure(
                    409, "RECEIPT_NOT_MONOTONIC", "本次累计实收不能小于已登记数量"
                )
            if body.received_quantity > ordered:
                raise FulfillmentFailure(
                    422, "RECEIVED_EXCEEDS_ORDERED", "实收数量超过原单据数量"
                )
            status = FulfillmentStatus(str(row["status"]))
            if status in {FulfillmentStatus.COMPLETED, FulfillmentStatus.CANCELLED}:
                raise FulfillmentFailure(409, "FULFILLMENT_TERMINAL", "当前履约单已经终止")
            now = datetime.now(UTC)
            received = body.received_quantity
            if received >= ordered:
                next_status = FulfillmentStatus.RECEIVED
            elif received > 0:
                next_status = FulfillmentStatus.PARTIALLY_RECEIVED
            else:
                next_status = FulfillmentStatus.SHIPPED
            connection.execute(
                store.fulfillment_record.update()
                .where(
                    store.fulfillment_record.c.environment_id
                    == str(context.environment_id),
                    store.fulfillment_record.c.organization_id
                    == str(context.organization_id),
                    store.fulfillment_record.c.fulfillment_id == str(fulfillment_id),
                )
                .values(
                    received_quantity=received,
                    status=next_status.value,
                    quality_state=body.quality_state or str(row["quality_state"]),
                    quality_note=(
                        body.quality_note
                        if body.quality_note is not None
                        else row["quality_note"]
                    ),
                    updated_at=now,
                    last_event_at=now,
                    version=int(row["version"]) + 1,
                )
            )
            missing = ordered - received
            if missing > 0:
                self._ensure_difference(
                    connection,
                    context,
                    row,
                    kind=DifferenceKind.QUANTITY,
                    quantity=missing,
                    reason=body.reason,
                    source_flow="WMS 履约差异处理",
                )
            if body.quality_state in {"Failed", "Damaged"}:
                self._ensure_difference(
                    connection,
                    context,
                    row,
                    kind=DifferenceKind.QUALITY,
                    quantity=Decimal("0"),
                    reason=body.reason,
                    source_flow="质量管理岗位复核",
                )
            self._sync_document_state(
                connection,
                context,
                row,
                (
                    DocumentState.RECEIVED
                    if next_status is FulfillmentStatus.RECEIVED
                    else DocumentState.PARTIALLY_RECEIVED
                ),
                now,
            )
            if row["request_id"] is not None:
                self._append_event(
                    connection,
                    context,
                    request_id=str(row["request_id"]),
                    kind="receipt.registered",
                    title="门店收货已登记",
                    detail=f"{store.decimal_text(received)} {row['unit']} · {body.reason}",
                    state_label=(
                        DOCUMENT_LABELS[DocumentState.RECEIVED]
                        if next_status is FulfillmentStatus.RECEIVED
                        else DOCUMENT_LABELS[DocumentState.PARTIALLY_RECEIVED]
                    ),
                    occurred_at=now,
                    actor_id=context.executor_id,
                    applied=True,
                    evidence_ref=str(row["fulfillment_number"]),
                )
            self._audit(
                connection,
                context,
                resource_id=fulfillment_id,
                event_type="registerFulfillmentReceipt",
                object_ref=f"fulfillment_record/{fulfillment_id}",
                object_version=int(row["version"]) + 1,
                evidence=[str(row["fulfillment_number"]), body.reason],
            )
            updated = self._fulfillment_row(connection, context, fulfillment_id)
            view = self._fulfillment_view(connection, context, updated)
            self._remember(
                connection,
                context,
                operation="registerFulfillmentReceipt",
                key=key,
                digest=request_digest,
                resource_id=fulfillment_id,
                version=int(updated["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def _ensure_difference(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        *,
        kind: DifferenceKind,
        quantity: Decimal,
        reason: str,
        source_flow: str,
    ) -> None:
        existing = (
            connection.execute(
                select(store.difference_record).where(
                    store.difference_record.c.environment_id
                    == str(context.environment_id),
                    store.difference_record.c.organization_id
                    == str(context.organization_id),
                    store.difference_record.c.fulfillment_id
                    == str(row["fulfillment_id"]),
                    store.difference_record.c.kind == kind.value,
                    store.difference_record.c.status.in_(
                        [
                            DifferenceStatus.PENDING.value,
                            DifferenceStatus.IN_REVIEW.value,
                        ]
                    ),
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            return
        sequence = int(
            connection.execute(
                select(func.count())
                .select_from(store.difference_record)
                .where(
                    store.difference_record.c.environment_id
                    == str(context.environment_id),
                    store.difference_record.c.organization_id
                    == str(context.organization_id),
                    store.difference_record.c.fulfillment_id
                    == str(row["fulfillment_id"]),
                )
            ).scalar_one()
        ) + 1
        connection.execute(
            store.difference_record.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                difference_id=str(store.new_id()),
                version=1,
                created_at=datetime.now(UTC),
                created_by=str(context.executor_id),
                updated_at=datetime.now(UTC),
                fulfillment_id=str(row["fulfillment_id"]),
                difference_number=(
                    f"DIF-{row['fulfillment_number']}-{sequence}"[:48]
                ),
                kind=kind.value,
                quantity=quantity,
                unit=str(row["unit"]),
                reason=reason,
                status=DifferenceStatus.PENDING.value,
                responsible_id=str(row["responsible_id"]),
                responsible_name=str(row["responsible_name"]),
                resolution=None,
                resolved_at=None,
                source_flow=source_flow,
            )
        )

    def create_difference(
        self,
        context: TrustedExecutionContext,
        fulfillment_id: UUID,
        body: DifferenceCreateInput,
        key: str,
    ) -> FulfillmentView:
        self._require_action(context, "fulfillment.difference.create")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "createFulfillmentDifference", key, request_digest
            )
            if replay is not None:
                return FulfillmentView.model_validate(replay)
            row = self._fulfillment_row(connection, context, fulfillment_id, for_update=True)
            if str(row["version"]) != body.expected_version:
                raise FulfillmentFailure(409, "RESOURCE_VERSION_CONFLICT", "履约记录已经被更新")
            if not body.verified:
                raise FulfillmentFailure(422, "VERIFICATION_REQUIRED", "需要先核对原单据与差异依据")
            status = FulfillmentStatus(str(row["status"]))
            if status in {FulfillmentStatus.COMPLETED, FulfillmentStatus.CANCELLED}:
                raise FulfillmentFailure(409, "FULFILLMENT_TERMINAL", "当前履约单已经终止")
            now = datetime.now(UTC)
            sequence = int(
                connection.execute(
                    select(func.count())
                    .select_from(store.difference_record)
                    .where(
                        store.difference_record.c.environment_id
                        == str(context.environment_id),
                        store.difference_record.c.organization_id
                        == str(context.organization_id),
                        store.difference_record.c.fulfillment_id
                        == str(fulfillment_id),
                    )
                ).scalar_one()
            ) + 1
            source_flow = {
                DifferenceKind.QUANTITY: "WMS 履约差异处理",
                DifferenceKind.QUALITY: "质量管理岗位复核",
                DifferenceKind.CANCEL: "WMS 履约撤销申请",
            }[body.kind]
            connection.execute(
                store.difference_record.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    difference_id=str(store.new_id()),
                    version=1,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    fulfillment_id=str(fulfillment_id),
                    difference_number=f"DIF-{row['fulfillment_number']}-{sequence}"[:48],
                    kind=body.kind.value,
                    quantity=body.quantity,
                    unit=body.unit,
                    reason=body.reason,
                    status=DifferenceStatus.PENDING.value,
                    responsible_id=str(row["responsible_id"]),
                    responsible_name=str(row["responsible_name"]),
                    resolution=None,
                    resolved_at=None,
                    source_flow=source_flow,
                )
            )
            if body.kind is DifferenceKind.CANCEL:
                connection.execute(
                    store.fulfillment_record.update()
                    .where(
                        store.fulfillment_record.c.environment_id
                        == str(context.environment_id),
                        store.fulfillment_record.c.organization_id
                        == str(context.organization_id),
                        store.fulfillment_record.c.fulfillment_id
                        == str(fulfillment_id),
                    )
                    .values(cancel_requested=True)
                )
            if row["request_id"] is not None:
                self._append_event(
                    connection,
                    context,
                    request_id=str(row["request_id"]),
                    kind="difference.created",
                    title=DIFFERENCE_LABELS[body.kind],
                    detail=body.reason,
                    state_label=DIFFERENCE_STATUS_LABELS[DifferenceStatus.PENDING],
                    occurred_at=now,
                    actor_id=context.executor_id,
                    applied=True,
                    evidence_ref=str(row["fulfillment_number"]),
                )
            self._audit(
                connection,
                context,
                resource_id=fulfillment_id,
                event_type="createFulfillmentDifference",
                object_ref=f"fulfillment_record/{fulfillment_id}",
                object_version=int(row["version"]) + 1,
                evidence=[str(row["fulfillment_number"]), body.reason],
            )
            updated = self._fulfillment_row(connection, context, fulfillment_id)
            view = self._fulfillment_view(connection, context, updated)
            self._remember(
                connection,
                context,
                operation="createFulfillmentDifference",
                key=key,
                digest=request_digest,
                resource_id=fulfillment_id,
                version=int(updated["version"]),
                response=view.model_dump(mode="json"),
            )
            return view

    def partial_completion(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> PartialCompletionPage:
        self._require_action(context, "fulfillment.partial.read")
        return self._partial_page(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    def _partial_page(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> PartialCompletionPage:
        page = self._list_fulfillments(
            context, status=status, query=query, cursor=cursor, limit=limit
        )
        pending: list[str] = []
        for item in page.items:
            missing = Decimal(item.ordered_quantity) - Decimal(item.received_quantity)
            if missing > 0:
                pending.append(
                    f"{item.fulfillment_number} 待接收 {store.decimal_text(missing)} {item.unit}"
                )
            if item.open_difference_count:
                pending.append(
                    f"{item.fulfillment_number} 待处理差异 {item.open_difference_count} 项"
                )
        return PartialCompletionPage(
            items=page.items,
            pending_items=pending,
            as_of=page.as_of,
        )

    def record_partial_completion(
        self,
        context: TrustedExecutionContext,
        fulfillment_id: UUID,
        body: RecoveryRecordInput,
        key: str,
    ) -> PartialCompletionPage:
        self._require_action(context, "fulfillment.partial.record")
        request_digest = _digest(body.model_dump(mode="json"))
        with self._transaction(context) as connection:
            replay = self._replay(
                connection, context, "recordPartialCompletion", key, request_digest
            )
            if replay is not None:
                return PartialCompletionPage.model_validate(replay)
            row = self._fulfillment_row(connection, context, fulfillment_id, for_update=True)
            if not body.verified:
                raise FulfillmentFailure(422, "VERIFICATION_REQUIRED", "需要先核对未完成范围")
            pending: list[str] = []
            missing = Decimal(str(row["ordered_quantity"])) - Decimal(
                str(row["received_quantity"])
            )
            if missing > 0:
                pending.append(
                    f"待接收 {store.decimal_text(missing)} {row['unit']}"
                )
            if row["cancel_requested"]:
                pending.append("撤销申请待原系统确认")
            connection.execute(
                store.completion_review.insert().values(
                    environment_id=str(context.environment_id),
                    organization_id=str(context.organization_id),
                    review_id=str(store.new_id()),
                    fulfillment_id=str(fulfillment_id),
                    reason=body.reason,
                    pending_items=pending,
                    actor_id=str(context.executor_id),
                    actor_name=self._name_for(context.executor_id),
                    created_at=datetime.now(UTC),
                )
            )
            self._audit(
                connection,
                context,
                resource_id=fulfillment_id,
                event_type="recordPartialCompletion",
                object_ref=f"fulfillment_record/{fulfillment_id}",
                object_version=int(row["version"]),
                evidence=[str(row["fulfillment_number"]), body.reason],
            )
            page = self._partial_page(
                context, status=None, query=None, cursor=None, limit=100
            )
            self._remember(
                connection,
                context,
                operation="recordPartialCompletion",
                key=key,
                digest=request_digest,
                resource_id=fulfillment_id,
                version=int(row["version"]),
                response=page.model_dump(mode="json"),
            )
            return page
