from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.support import store
from senly.support.models import (
    DECISION_LABELS,
    RECEIPT_STATE_LABELS,
    REPLY_STATE_LABELS,
    TICKET_STATUS_LABELS,
    CitedFact,
    DraftReplyView,
    OrderFact,
    OrderFactSnapshot,
    OrderFactsRefreshInput,
    ReceiptState,
    ReplyConfirmInput,
    ReplyCreateInput,
    ReplyState,
    ReplyView,
    TicketEventView,
    TicketPage,
    TicketStatus,
    TicketSummaryView,
    TicketView,
)

PrincipalName = Callable[[UUID], str | None]
ReplyDrafter = Callable[[TrustedExecutionContext, TicketView], dict[str, Any]]


class SupportFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _digest(document: dict[str, Any]) -> str:
    return parameter_digest(document)


def _utc(value: Any) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("时间字段类型无效")
    return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _facts(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in value]


class Support:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        principal_name: PrincipalName | None = None,
        reply_drafter: ReplyDrafter | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.principal_name = principal_name
        self.reply_drafter = reply_drafter

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise SupportFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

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

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise SupportFailure(403, "SUPPORT_SCOPE_DENIED", "当前请求超出授权动作")

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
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
        if row["parameter_hash"] != digest:
            raise SupportFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    def _ticket_row(self, connection: Connection, scope: dict[str, str], ticket_id: UUID) -> Any:
        row = (
            connection.execute(
                select(store.ticket).where(
                    store.ticket.c.environment_id == scope["environment"],
                    store.ticket.c.organization_id == scope["organization"],
                    store.ticket.c.ticket_id == str(ticket_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise SupportFailure(404, "TICKET_UNAVAILABLE", "当前范围没有对应工单")
        return row

    def _events(
        self, connection: Connection, scope: dict[str, str], ticket_id: UUID
    ) -> list[dict[str, Any]]:
        rows = (
            connection.execute(
                select(store.ticket_event)
                .where(
                    store.ticket_event.c.environment_id == scope["environment"],
                    store.ticket_event.c.organization_id == scope["organization"],
                    store.ticket_event.c.ticket_id == str(ticket_id),
                )
                .order_by(store.ticket_event.c.sequence)
            )
            .mappings()
            .all()
        )
        return [dict(item) for item in rows]

    def _latest_reply(
        self, connection: Connection, scope: dict[str, str], ticket_id: UUID
    ) -> Any:
        return (
            connection.execute(
                select(store.reply)
                .where(
                    store.reply.c.environment_id == scope["environment"],
                    store.reply.c.organization_id == scope["organization"],
                    store.reply.c.ticket_id == str(ticket_id),
                )
                .order_by(store.reply.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )

    def _reply_view(self, row: Any) -> ReplyView:
        state = ReplyState(row["state"])
        decision = row["decision"]
        receipt_state = row["receipt_state"]
        receipt = (
            None
            if row["receipt"] is None
            else {str(key): str(value) for key, value in dict(row["receipt"]).items()}
        )
        return ReplyView(
            reply_id=UUID(row["reply_id"]),
            reply_number=row["reply_number"],
            ticket_id=UUID(row["ticket_id"]),
            content=str(row["content"]),
            basis=str(row["basis"]),
            facts=[CitedFact.model_validate(dict(item)) for item in _facts(row["facts"])],
            state=row["state"],
            state_label=REPLY_STATE_LABELS[state],
            decision=decision,
            decision_label=DECISION_LABELS.get(decision) if decision is not None else None,
            review_reason=row["review_reason"],
            channel_request_id=row["channel_request_id"],
            receipt_state=receipt_state,
            receipt_label=(
                RECEIPT_STATE_LABELS[ReceiptState(receipt_state)]
                if receipt_state is not None
                else None
            ),
            receipt=receipt,
            version=str(row["version"]),
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
            confirmed_by=None if row["confirmed_by"] is None else UUID(row["confirmed_by"]),
            confirmed_at=None if row["confirmed_at"] is None else _utc(row["confirmed_at"]),
            sent_at=None if row["sent_at"] is None else _utc(row["sent_at"]),
            can_edit=state is ReplyState.DRAFT,
            can_confirm=state is ReplyState.DRAFT,
        )

    def _ticket_summary(self, row: Any) -> TicketSummaryView:
        status = TicketStatus(row["status"])
        return TicketSummaryView(
            ticket_id=UUID(row["ticket_id"]),
            ticket_number=row["ticket_number"],
            subject=row["subject"],
            member_name=row["member_name"],
            assignee_id=UUID(row["assignee_id"]),
            assignee_name=row["assignee_name"],
            status=row["status"],
            status_label=TICKET_STATUS_LABELS[status],
            channel=row["channel"],
            order_number=row["order_number"],
            updated_at=_utc(row["updated_at"]),
        )

    def list_tickets(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> TicketPage:
        self._require_action(context, "support.ticket.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            conditions = [
                store.ticket.c.environment_id == scope["environment"],
                store.ticket.c.organization_id == scope["organization"],
            ]
            if status is not None:
                conditions.append(store.ticket.c.status == status)
            if query:
                pattern = f"%{query}%"
                conditions.append(
                    store.ticket.c.ticket_number.ilike(pattern)
                    | store.ticket.c.subject.ilike(pattern)
                    | store.ticket.c.member_name.ilike(pattern)
                )
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.ticket).where(*conditions)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.ticket)
                    .where(*conditions)
                    .order_by(store.ticket.c.ticket_number)
                    .offset(offset)
                    .limit(limit + 1)
                )
                .mappings()
                .all()
            )
            has_more = len(rows) > limit
            rows = rows[:limit]
            return TicketPage(
                items=[self._ticket_summary(row) for row in rows],
                next_cursor=str(offset + len(rows)) if has_more else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def _ticket_view(
        self, connection: Connection, scope: dict[str, str], row: Any, ticket_id: UUID
    ) -> TicketView:
        status = TicketStatus(row["status"])
        facts = OrderFactSnapshot.model_validate(row["order_facts"])
        latest_reply = self._latest_reply(connection, scope, ticket_id)
        return TicketView(
            ticket_id=UUID(row["ticket_id"]),
            ticket_number=row["ticket_number"],
            subject=row["subject"],
            member_name=row["member_name"],
            assignee_id=UUID(row["assignee_id"]),
            assignee_name=row["assignee_name"],
            order_id=row["order_id"],
            order_number=row["order_number"],
            channel=row["channel"],
            status=row["status"],
            status_label=TICKET_STATUS_LABELS[status],
            order_facts=[
                CitedFact(label=item.label, value=item.value) for item in facts.items
            ],
            order_facts_version=facts.source_version,
            order_facts_as_of=facts.data_as_of,
            order_facts_valid_until=facts.valid_until,
            events=[
                TicketEventView(
                    event_id=UUID(item["event_id"]),
                    sequence=int(item["sequence"]),
                    kind=str(item["kind"]),
                    title=str(item["title"]),
                    detail=str(item["detail"]),
                    occurred_at=_utc(item["occurred_at"]),
                    actor_id=UUID(item["actor_id"]),
                )
                for item in self._events(connection, scope, ticket_id)
            ],
            latest_reply=(
                None if latest_reply is None else self._reply_view(latest_reply)
            ),
            version=str(row["version"]),
            updated_at=_utc(row["updated_at"]),
            can_reply=status not in {TicketStatus.COMPLETED},
        )

    def get_ticket(self, context: TrustedExecutionContext, ticket_id: UUID) -> TicketView:
        self._require_action(context, "support.ticket.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._ticket_row(connection, scope, ticket_id)
            return self._ticket_view(connection, scope, row, ticket_id)

    def create_reply(
        self,
        context: TrustedExecutionContext,
        ticket_id: UUID,
        body: ReplyCreateInput,
        key: str,
    ) -> ReplyView:
        self._require_action(context, "support.reply.write")
        digest = _digest({"ticket_id": str(ticket_id), **body.model_dump()})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "reply.save", key, digest)
            if replay is not None:
                return ReplyView.model_validate(replay)
            row = self._ticket_row(connection, scope, ticket_id)
            status = TicketStatus(row["status"])
            if status is TicketStatus.COMPLETED:
                raise SupportFailure(409, "TICKET_COMPLETED", "已完成工单不能继续编辑回复")
            now = datetime.now(UTC)
            reply_id = str(store.new_id())
            reply_number = _reply_number(connection, scope)
            version = 1
            connection.execute(
                store.reply.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    reply_id=reply_id,
                    reply_number=reply_number,
                    ticket_id=str(ticket_id),
                    content=body.content,
                    basis=body.basis,
                    facts=[item.model_dump() for item in body.facts],
                    state=ReplyState.DRAFT.value,
                    version=version,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                ticket_id,
                kind="reply.draft",
                title="保存回复版本",
                detail=f"回复草稿 {reply_number} 已保存，等待客服复核。",
            )
            view = self._reply_view(
                {
                    "reply_id": reply_id,
                    "reply_number": reply_number,
                    "ticket_id": str(ticket_id),
                    "content": body.content,
                    "basis": body.basis,
                    "facts": [item.model_dump() for item in body.facts],
                    "state": ReplyState.DRAFT.value,
                    "decision": None,
                    "review_reason": None,
                    "channel_request_id": None,
                    "receipt": None,
                    "receipt_state": None,
                    "version": str(version),
                    "created_at": now,
                    "updated_at": now,
                    "confirmed_by": None,
                    "confirmed_at": None,
                    "sent_at": None,
                }
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(reply_id),
                event_type="support.reply.draft",
                object_ref=f"support.reply:{reply_id}",
                object_version=version,
                evidence=[str(ticket_id)],
            )
            self._remember(
                connection,
                context,
                operation="reply.save",
                key=key,
                digest=digest,
                resource_id=reply_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def get_reply(self, context: TrustedExecutionContext, reply_id: UUID) -> ReplyView:
        self._require_action(context, "support.reply.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.reply).where(
                        store.reply.c.environment_id == scope["environment"],
                        store.reply.c.organization_id == scope["organization"],
                        store.reply.c.reply_id == str(reply_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise SupportFailure(404, "REPLY_UNAVAILABLE", "当前范围没有对应回复")
            return self._reply_view(row)

    def confirm_reply(
        self,
        context: TrustedExecutionContext,
        reply_id: UUID,
        body: ReplyConfirmInput,
        key: str,
    ) -> ReplyView:
        self._require_action(context, "support.reply.confirm")
        digest = _digest({"reply_id": str(reply_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "reply.confirm", key, digest)
            if replay is not None:
                return ReplyView.model_validate(replay)
            row = (
                connection.execute(
                    select(store.reply).where(
                        store.reply.c.environment_id == scope["environment"],
                        store.reply.c.organization_id == scope["organization"],
                        store.reply.c.reply_id == str(reply_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise SupportFailure(404, "REPLY_UNAVAILABLE", "当前范围没有对应回复")
            if body.ticket_id is not None and str(body.ticket_id) != str(row["ticket_id"]):
                raise SupportFailure(
                    409,
                    "REPLY_TICKET_MISMATCH",
                    "回复不属于当前工单，无法确认发送",
                )
            if ReplyState(row["state"]) is not ReplyState.DRAFT:
                raise SupportFailure(409, "REPLY_ALREADY_CONFIRMED", "该回复版本已经复核")
            ticket_row = self._ticket_row(
                connection, scope, UUID(row["ticket_id"])
            )
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            if body.decision == "approved":
                self._guard_order_facts(ticket_row)
                state = ReplyState.SENT
                channel_request_id = str(store.new_id())
                receipt_state = ReceiptState.UNKNOWN.value
                receipt = None
                sent_at = now
                self._append_event(
                    connection,
                    scope,
                    context,
                    UUID(row["ticket_id"]),
                    kind="reply.sent",
                    title="回复已确认并提交原渠道",
                    detail=f"回复 {row['reply_number']} 已通过复核并提交原渠道发送。",
                )
            else:
                state = ReplyState.DRAFT
                channel_request_id = None
                receipt_state = None
                receipt = None
                sent_at = None
                self._append_event(
                    connection,
                    scope,
                    context,
                    UUID(row["ticket_id"]),
                    kind="reply.returned" if body.decision == "returned" else "reply.deferred",
                    title=DECISION_LABELS[body.decision],
                    detail=body.reason,
                )
            connection.execute(
                store.reply.update()
                .where(
                    store.reply.c.environment_id == scope["environment"],
                    store.reply.c.organization_id == scope["organization"],
                    store.reply.c.reply_id == str(reply_id),
                )
                .values(
                    state=state.value,
                    decision=body.decision,
                    review_reason=body.reason,
                    channel_request_id=channel_request_id,
                    receipt=receipt,
                    receipt_state=receipt_state,
                    confirmed_by=str(context.executor_id),
                    confirmed_at=now,
                    sent_at=sent_at,
                    version=version,
                    updated_at=now,
                )
            )
            view = self._reply_view(
                {
                    "reply_id": str(reply_id),
                    "reply_number": row["reply_number"],
                    "ticket_id": row["ticket_id"],
                    "content": row["content"],
                    "basis": row["basis"],
                    "facts": row["facts"],
                    "state": state.value,
                    "decision": body.decision,
                    "review_reason": body.reason,
                    "channel_request_id": channel_request_id,
                    "receipt": receipt,
                    "receipt_state": receipt_state,
                    "version": str(version),
                    "created_at": row["created_at"],
                    "updated_at": now,
                    "confirmed_by": str(context.executor_id),
                    "confirmed_at": now,
                    "sent_at": sent_at,
                }
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(row["reply_id"]),
                event_type="support.reply.confirm",
                object_ref=f"support.reply:{row['reply_id']}",
                object_version=version,
                evidence=[row["ticket_id"], body.decision],
                outcome=Outcome.Succeeded if body.decision == "approved" else Outcome.Rejected,
            )
            self._remember(
                connection,
                context,
                operation="reply.confirm",
                key=key,
                digest=digest,
                resource_id=str(reply_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def _guard_order_facts(self, ticket_row: Any) -> None:
        facts = OrderFactSnapshot.model_validate(ticket_row["order_facts"])
        if not facts.items:
            raise SupportFailure(422, "ORDER_FACTS_UNAVAILABLE", "无订单事实，禁止生成订单结论")
        if _utc(facts.valid_until) < datetime.now(UTC):
            raise SupportFailure(409, "ORDER_FACTS_STALE", "订单事实已经过期，需要重新核对")

    def reply_result(self, context: TrustedExecutionContext, reply_id: UUID) -> ReplyView:
        self._require_action(context, "support.reply.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.reply).where(
                        store.reply.c.environment_id == scope["environment"],
                        store.reply.c.organization_id == scope["organization"],
                        store.reply.c.reply_id == str(reply_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise SupportFailure(404, "REPLY_UNAVAILABLE", "当前范围没有对应回复")
            return self._reply_view(row)

    def refresh_order_facts(
        self,
        context: TrustedExecutionContext,
        ticket_id: UUID,
        body: OrderFactsRefreshInput,
        key: str,
    ) -> TicketView:
        self._require_action(context, "support.reply.write")
        digest = _digest({"ticket_id": str(ticket_id), **body.model_dump()})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "ticket.refresh_facts", key, digest)
            if replay is not None:
                return TicketView.model_validate(replay)
            row = self._ticket_row(connection, scope, ticket_id)
            facts = OrderFactSnapshot.model_validate(row["order_facts"])
            now = datetime.now(UTC)
            new_source_version = (
                body.source_version.strip()
                if body.source_version is not None and body.source_version.strip()
                else facts.source_version
            )
            updated_facts = OrderFactSnapshot(
                source_version=new_source_version,
                data_as_of=now,
                valid_until=now + timedelta(hours=body.valid_hours),
                items=facts.items,
            )
            version = int(row["version"]) + 1
            connection.execute(
                store.ticket.update()
                .where(
                    store.ticket.c.environment_id == scope["environment"],
                    store.ticket.c.organization_id == scope["organization"],
                    store.ticket.c.ticket_id == str(ticket_id),
                )
                .values(
                    order_facts=updated_facts.model_dump(mode="json"),
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                ticket_id,
                kind="facts.refreshed",
                title="刷新订单事实快照",
                detail=f"订单事实已更新至 {new_source_version}，有效期 {body.valid_hours} 小时。",
            )
            self._audit(
                connection,
                context,
                resource_id=ticket_id,
                event_type="support.ticket.facts_refreshed",
                object_ref=f"support.ticket:{ticket_id}",
                object_version=version,
                evidence=[new_source_version],
            )
            view = self._ticket_view(
                connection, scope, self._ticket_row(connection, scope, ticket_id), ticket_id
            )
            self._remember(
                connection,
                context,
                operation="ticket.refresh_facts",
                key=key,
                digest=digest,
                resource_id=str(ticket_id),
                version=int(view.version),
                response=view.model_dump(mode="json"),
            )
            return view

    def query_receipt(
        self, context: TrustedExecutionContext, reply_id: UUID, key: str
    ) -> ReplyView:
        self._require_action(context, "support.reply.read")
        digest = _digest({"reply_id": str(reply_id)})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "reply.query_receipt", key, digest)
            if replay is not None:
                return ReplyView.model_validate(replay)
            row = (
                connection.execute(
                    select(store.reply).where(
                        store.reply.c.environment_id == scope["environment"],
                        store.reply.c.organization_id == scope["organization"],
                        store.reply.c.reply_id == str(reply_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise SupportFailure(404, "REPLY_UNAVAILABLE", "当前范围没有对应回复")
            if ReplyState(row["state"]) is not ReplyState.SENT or not row["channel_request_id"]:
                raise SupportFailure(
                    409, "REPLY_NOT_SENT", "当前回复尚未提交原渠道，无法查询渠道回执"
                )
            if row["receipt_state"] == ReceiptState.RECEIVED.value:
                return self._reply_view(row)
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            channel_request_id = str(row["channel_request_id"])
            receipt = {
                "channel_request_id": channel_request_id,
                "query_mode": "SIMULATED",
                "delivery_status": "Delivered",
                "queried_at": now.isoformat(),
            }
            connection.execute(
                store.reply.update()
                .where(
                    store.reply.c.environment_id == scope["environment"],
                    store.reply.c.organization_id == scope["organization"],
                    store.reply.c.reply_id == str(reply_id),
                )
                .values(
                    receipt=receipt,
                    receipt_state=ReceiptState.RECEIVED.value,
                    version=version,
                    updated_at=now,
                )
            )
            self._append_event(
                connection,
                scope,
                context,
                UUID(row["ticket_id"]),
                kind="reply.receipt_received",
                title="查询并确认渠道回执",
                detail=(
                    f"已按原请求编号 {channel_request_id} 查得渠道已送达回执；"
                    "后续业务处置仍按源工单独立跟踪。"
                ),
            )
            self._audit(
                connection,
                context,
                resource_id=reply_id,
                event_type="support.reply.receipt_queried",
                object_ref=f"support.reply:{reply_id}",
                object_version=version,
                evidence=[channel_request_id],
            )
            view = self._reply_view(
                {
                    "reply_id": str(reply_id),
                    "reply_number": row["reply_number"],
                    "ticket_id": row["ticket_id"],
                    "content": row["content"],
                    "basis": row["basis"],
                    "facts": row["facts"],
                    "state": row["state"],
                    "decision": row["decision"],
                    "review_reason": row["review_reason"],
                    "channel_request_id": channel_request_id,
                    "receipt": receipt,
                    "receipt_state": ReceiptState.RECEIVED.value,
                    "version": str(version),
                    "created_at": row["created_at"],
                    "updated_at": now,
                    "confirmed_by": row["confirmed_by"],
                    "confirmed_at": row["confirmed_at"],
                    "sent_at": row["sent_at"],
                }
            )
            self._remember(
                connection,
                context,
                operation="reply.query_receipt",
                key=key,
                digest=digest,
                resource_id=str(reply_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def draft_reply(self, context: TrustedExecutionContext, ticket_id: UUID) -> DraftReplyView:
        self._require_action(context, "support.reply.write")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._ticket_row(connection, scope, ticket_id)
            facts = OrderFactSnapshot.model_validate(row["order_facts"])
            if not facts.items:
                raise SupportFailure(422, "ORDER_FACTS_UNAVAILABLE", "无订单事实，禁止生成订单结论")
            ticket_view = self._ticket_view(connection, scope, row, ticket_id)
        if self.reply_drafter is None:
            raise SupportFailure(
                503,
                "MODEL_ADAPTER_UNAVAILABLE",
                "真实大模型通道未就绪，无法生成客服回复草稿",
            )
        draft = self.reply_drafter(context, ticket_view)
        return DraftReplyView(
            ticket_id=ticket_id,
            content=str(draft["content"]),
            basis=str(draft["basis"]),
            facts=ticket_view.order_facts,
            model_run_id=(
                str(draft["model_run_id"]) if draft.get("model_run_id") is not None else None
            ),
            model_call_id=(
                str(draft["model_call_id"]) if draft.get("model_call_id") is not None else None
            ),
            model_version=(
                str(draft["model_version"]) if draft.get("model_version") is not None else None
            ),
        )

    def _append_event(
        self,
        connection: Connection,
        scope: dict[str, str],
        context: TrustedExecutionContext,
        ticket_id: UUID,
        *,
        kind: str,
        title: str,
        detail: str,
    ) -> None:
        sequence = (
            int(
                connection.execute(
                    select(func.max(store.ticket_event.c.sequence)).where(
                        store.ticket_event.c.environment_id == scope["environment"],
                        store.ticket_event.c.organization_id == scope["organization"],
                        store.ticket_event.c.ticket_id == str(ticket_id),
                    )
                ).scalar_one()
            )
            + 1
        )
        connection.execute(
            store.ticket_event.insert().values(
                environment_id=scope["environment"],
                organization_id=scope["organization"],
                event_id=str(store.new_id()),
                ticket_id=str(ticket_id),
                sequence=sequence,
                kind=kind,
                title=title,
                detail=detail,
                occurred_at=datetime.now(UTC),
                actor_id=str(context.executor_id),
            )
        )


def _reply_number(connection: Connection, scope: dict[str, str]) -> str:
    count = int(
        connection.execute(
            select(func.count())
            .select_from(store.reply)
            .where(
                store.reply.c.environment_id == scope["environment"],
                store.reply.c.organization_id == scope["organization"],
            )
        ).scalar_one()
    )
    return f"REPLY-{count + 1:05d}"


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    environment = str(environment_id)
    organization = str(organization_id)
    scope = {"environment_id": environment, "organization_id": organization}
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment_id,true),"
                "set_config('senly.organization_id',:organization_id,true)"
            ),
            scope,
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.ticket)
            .where(
                store.ticket.c.environment_id == environment,
                store.ticket.c.organization_id == organization,
            )
        ).scalar_one()
        if int(existing) > 0:
            return
        facts = OrderFactSnapshot(
            source_version="OMS-20261107-1428",
            data_as_of=datetime(2026, 11, 7, 9, 18, tzinfo=UTC),
            valid_until=datetime(2026, 11, 7, 16, 0, tzinfo=UTC),
            items=[
                OrderFact(label="最近物流节点", value="今天 09:18 到达东莞转运中心"),
                OrderFact(label="承诺送达窗口", value="今天 16:00 前"),
                OrderFact(label="签收记录", value="当前没有新的签收记录"),
            ],
        )
        tickets = [
            {
                "number": "CS-1107-0068",
                "subject": "订单配送进度查询",
                "member": "SIMULATED会员",
                "channel": "企业微信",
                "status": TicketStatus.PROCESSING.value,
            },
            {
                "number": "CS-1107-0067",
                "subject": "退款进度咨询",
                "member": "SIMULATED会员",
                "channel": "企业微信",
                "status": TicketStatus.PENDING_REPLY.value,
            },
            {
                "number": "CS-1107-0066",
                "subject": "会员权益说明",
                "member": "SIMULATED会员",
                "channel": "短信",
                "status": TicketStatus.PENDING.value,
            },
        ]
        for item in tickets:
            ticket_id = str(store.new_id())
            connection.execute(
                store.ticket.insert().values(
                    **scope,
                    ticket_id=ticket_id,
                    ticket_number=item["number"],
                    subject=item["subject"],
                    member_name=item["member"],
                    assignee_id=str(actor_id),
                    assignee_name="SIMULATED客服",
                    order_id="OMS-20261107-1428",
                    order_number="OMS-20261107-1428",
                    channel=item["channel"],
                    status=item["status"],
                    order_facts=facts.model_dump(mode="json"),
                    version=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                )
            )
            connection.execute(
                store.ticket_event.insert().values(
                    environment_id=environment,
                    organization_id=organization,
                    event_id=str(store.new_id()),
                    ticket_id=ticket_id,
                    sequence=1,
                    kind="ticket.created",
                    title="工单创建",
                    detail=f"客服工单 {item['number']} 已创建。",
                    occurred_at=now,
                    actor_id=str(actor_id),
                )
            )
