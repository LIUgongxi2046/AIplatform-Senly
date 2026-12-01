from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import MetaData, Table, insert, select, text, update
from sqlalchemy.engine import Connection, RowMapping

from senly.cases.modes import delivery_next_status
from senly.cases.reader import CaseReader
from senly.cases.schemas import (
    DELIVERY_TITLES,
    EVENT_TITLES,
    NotificationPage,
    NotificationView,
    utc,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.runtime.cursors import CursorCodec


class DeliveryUncertain(Exception):
    pass


class NotificationTransport(Protocol):
    def send(self, notification: NotificationView) -> str: ...


class CaseNotificationCenter:
    def __init__(
        self,
        reader: CaseReader,
        cursors: CursorCodec,
        audit: AuditStore,
        policies: RetentionPolicySource,
    ) -> None:
        self.reader = reader
        self.cursors = cursors
        self.audit = audit
        self.policies = policies
        metadata = MetaData(schema="cases")
        self.outbox = Table("notification_outbox", metadata, autoload_with=reader.engine)
        self.events = Table("business_event", metadata, autoload_with=reader.engine)
        self.command = Table("command", metadata, autoload_with=reader.engine)

    def list(
        self,
        status: str | None,
        limit: int,
        cursor: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> NotificationPage:
        if not 1 <= limit <= 100:
            raise IdentityFailure(422, "NOTIFICATION_LIMIT_INVALID", "列表数量超出允许范围")
        filters: dict[str, JsonValue] = {"status": status} if status else {}
        digest = parameter_digest(
            {
                "resource": "notifications",
                "filters": filters,
                "limit": limit,
                "purpose": context.purpose,
                "grant_id": str(context.grant_id),
            }
        )
        page = None if cursor is None else self.cursors.decode_page(cursor, context, digest)
        as_of = datetime.now(UTC) if page is None else page.as_of
        with self.reader.engine.begin() as connection:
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
            require_current_authorization(
                connection,
                self.reader.store,
                self.reader.authority,
                context,
                context.organization_id,
                "notification.read",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            statement = select(self.outbox).where(
                self.outbox.c.environment_id == context.environment_id,
                self.outbox.c.organization_id == context.organization_id,
                self.outbox.c.recipient_id == context.executor_id,
                self.outbox.c.created_at <= as_of,
            )
            if status:
                if status not in DELIVERY_TITLES:
                    raise IdentityFailure(422, "NOTIFICATION_STATUS_INVALID", "通知状态未登记")
                statement = statement.where(self.outbox.c.status == status)
            if page is not None:
                statement = statement.where(
                    self.outbox.c.created_at <= page.created_at,
                    self.outbox.c.notification_id < page.run_id,
                )
            rows = (
                connection.execute(
                    statement.order_by(
                        self.outbox.c.created_at.desc(), self.outbox.c.notification_id.desc()
                    ).limit(limit + 1)
                )
                .mappings()
                .all()
            )
            items = [self._view(connection, row) for row in rows[:limit]]
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = self.cursors.page(
                    context, digest, last["created_at"], last["notification_id"], as_of
                )
            return NotificationPage(items=items, next_cursor=next_cursor, as_of=as_of)

    def get(
        self,
        notification_id: UUID,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> NotificationView:
        with self.reader.engine.begin() as connection:
            self._scope(connection, context)
            require_current_authorization(
                connection,
                self.reader.store,
                self.reader.authority,
                context,
                context.organization_id,
                "notification.read",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            row = self._row(connection, context, notification_id)
            if row is None or row["recipient_id"] != context.executor_id:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            return self._view(connection, row)

    def acknowledge(
        self,
        notification_id: UUID,
        key: str,
        expected_version: str | None,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> NotificationView:
        if expected_version is None:
            raise IdentityFailure(428, "NOTIFICATION_VERSION_REQUIRED", "处理需要当前If-Match版本")
        if not key.strip() or len(key) > 128:
            raise IdentityFailure(422, "IDEMPOTENCY_KEY_INVALID", "请求标识需要有效内容")
        digest = parameter_digest(
            {"resource_id": str(notification_id), "expected_version": expected_version}
        )
        with self.reader.engine.begin() as connection:
            self._scope(connection, context)
            require_current_authorization(
                connection,
                self.reader.store,
                self.reader.authority,
                context,
                context.organization_id,
                "notification.read",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            row = self._row(connection, context, notification_id)
            if row is None or row["recipient_id"] != context.executor_id:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            prior = (
                connection.execute(
                    select(self.command).where(
                        self.command.c.environment_id == context.environment_id,
                        self.command.c.organization_id == context.organization_id,
                        self.command.c.executor_id == context.executor_id,
                        self.command.c.operation == "readNotification",
                        self.command.c.idempotency_key == key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(409, "IDEMPOTENCY_CONFLICT", "原请求对应不同通知")
                return NotificationView.model_validate(prior["response"])
            if str(row["version"]) != expected_version:
                raise IdentityFailure(409, "NOTIFICATION_VERSION_CONFLICT", "通知版本已经变化")
            if row["status"] != "Delivered":
                raise IdentityFailure(409, "NOTIFICATION_STATE_CONFLICT", "通知尚未送达")
            now = datetime.now(UTC)
            audit_id = uuid4()
            receipt_ref = "urn:senly:audit:event:" + str(audit_id)
            version = int(row["version"]) + 1
            connection.execute(
                update(self.outbox)
                .where(
                    self.outbox.c.environment_id == context.environment_id,
                    self.outbox.c.organization_id == context.organization_id,
                    self.outbox.c.notification_id == notification_id,
                )
                .values(version=version, updated_at=now, status="Received", receipt_ref=receipt_ref)
            )
            updated = {
                **dict(row),
                "version": version,
                "updated_at": now,
                "status": "Received",
                "receipt_ref": receipt_ref,
            }
            view = self._view(connection, updated)
            connection.execute(
                insert(self.command).values(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    command_id=uuid4(),
                    version=1,
                    created_at=now,
                    created_by=context.executor_id,
                    updated_at=now,
                    case_id=row["case_id"],
                    executor_id=context.executor_id,
                    operation="readNotification",
                    idempotency_key=key,
                    parameter_hash=digest,
                    resource_id=notification_id,
                    result_version=version,
                    response=view.model_dump(mode="json"),
                )
            )
            policy = self._policy(context, now)
            self._audit(
                connection,
                context,
                notification_id,
                audit_id,
                "readNotification",
                version,
                now,
                policy,
                [receipt_ref],
            )
            return view

    def deliver(
        self,
        notification_id: UUID,
        transport: NotificationTransport,
        context: TrustedExecutionContext,
    ) -> NotificationView:
        with self.reader.engine.begin() as connection:
            self._scope(connection, context)
            row = self._row(connection, context, notification_id)
            if row is None:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            view = self._view(connection, row)
            if row["status"] != "Pending":
                raise IdentityFailure(409, "NOTIFICATION_STATE_CONFLICT", "通知不在待送达状态")
        try:
            delivery_ref = transport.send(view)
        except DeliveryUncertain as error:
            self._finish_delivery(notification_id, "Unknown", None, context)
            raise DeliveryUncertain("通知送达结果未知，只能查询原请求") from error
        except Exception:
            self._finish_delivery(notification_id, "Failed", None, context)
            raise
        return self._finish_delivery(notification_id, "Delivered", delivery_ref, context)

    def delivery_state(
        self, notification_id: UUID, context: TrustedExecutionContext
    ) -> NotificationView:
        with self.reader.engine.connect() as connection:
            self._scope(connection, context)
            row = self._row(connection, context, notification_id)
            if row is None:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            return self._view(connection, row)

    def _finish_delivery(
        self,
        notification_id: UUID,
        status: str,
        delivery_ref: str | None,
        context: TrustedExecutionContext,
    ) -> NotificationView:
        with self.reader.engine.begin() as connection:
            self._scope(connection, context)
            row = self._row(connection, context, notification_id, lock=True)
            if row is None:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            delivery_next_status(row["status"], status)
            if status == "Delivered" and not delivery_ref:
                raise ValueError("送达结果需要回执引用")
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            connection.execute(
                update(self.outbox)
                .where(
                    self.outbox.c.environment_id == context.environment_id,
                    self.outbox.c.organization_id == context.organization_id,
                    self.outbox.c.notification_id == notification_id,
                )
                .values(version=version, updated_at=now, status=status, delivery_ref=delivery_ref)
            )
            policy = self._policy(context, now)
            audit_id = uuid4()
            self._audit(
                connection,
                context,
                notification_id,
                audit_id,
                "deliverNotification",
                version,
                now,
                policy,
                [delivery_ref] if delivery_ref else [],
            )
            return self._view(
                connection,
                {
                    **dict(row),
                    "version": version,
                    "updated_at": now,
                    "status": status,
                    "delivery_ref": delivery_ref,
                },
            )

    def _row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        notification_id: UUID,
        lock: bool = False,
    ) -> RowMapping | None:
        statement = select(self.outbox).where(
            self.outbox.c.environment_id == context.environment_id,
            self.outbox.c.organization_id == context.organization_id,
            self.outbox.c.notification_id == notification_id,
        )
        if lock:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().one_or_none()

    def _view(self, connection: Connection, row: Mapping[Any, Any]) -> NotificationView:
        event_type = "caseEvent"
        value = connection.scalar(
            select(self.events.c.event_type).where(
                self.events.c.environment_id == row["environment_id"],
                self.events.c.organization_id == row["organization_id"],
                self.events.c.event_id == row["event_id"],
            )
        )
        if value is not None:
            event_type = str(value)
        return NotificationView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            notification_id=row["notification_id"],
            version=str(row["version"]),
            created_at=utc(row["created_at"]),
            updated_at=utc(row["updated_at"]),
            case_id=row["case_id"],
            event_id=row["event_id"],
            event_type=event_type,
            recipient_id=row["recipient_id"],
            purpose=row["purpose"],
            status=row["status"],
            title=EVENT_TITLES.get(event_type, "事项通知") + " · " + DELIVERY_TITLES[row["status"]],
            delivery_ref=row["delivery_ref"],
            receipt_ref=row["receipt_ref"],
        )

    def _policy(self, context: TrustedExecutionContext, now: datetime) -> Any:
        policy = self.policies.current(context)
        if (
            policy.environment_id != context.environment_id
            or policy.organization_id != context.organization_id
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        notification_id: UUID,
        event_id: UUID,
        operation: str,
        version: int,
        now: datetime,
        policy: Any,
        evidence: Sequence[str],
    ) -> None:
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=event_id,
                resource_id=notification_id,
                event_type=operation,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=now,
                object_ref="urn:senly:cases:notification:" + str(notification_id),
                object_version=str(version),
                outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> None:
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
