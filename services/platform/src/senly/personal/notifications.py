from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import MetaData, Table, and_, exists, func, insert, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.sql import Select

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.personal_models import (
    NotificationAcknowledgeInput,
    NotificationCreateInput,
    NotificationDeletedView,
    NotificationDeliveryReceipt,
    NotificationDispatchState,
    NotificationEventType,
    NotificationMessageView,
    NotificationPage,
    NotificationReadReceipt,
    NotificationReceiptPage,
    NotificationSettingsDefinition,
    NotificationSettingsView,
    NotificationStateEvent,
)
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.personal.authority import NotificationRecipientAuthority
from senly.personal.policies import NotificationPolicyVerifier
from senly.personal.sources import case_handoff_sources, runtime_wait_sources
from senly.runtime.cursors import CursorCodec

type Revalidate = Callable[[Connection, TrustedExecutionContext], None]
type SourceRevalidate = Callable[[Connection, TrustedExecutionContext, Mapping[Any, Any]], None]
type ResourceRevalidate = Callable[[Connection, TrustedExecutionContext, UUID, str], None]


class NotificationService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        retention: RetentionPolicySource,
        policies: NotificationPolicyVerifier,
        revalidate: Revalidate,
        source_revalidate: SourceRevalidate,
        resource_revalidate: ResourceRevalidate,
        recipients: NotificationRecipientAuthority,
        cursors: CursorCodec,
    ) -> None:
        if retention.mode != policies.mode:
            raise ValueError("通知政策与审计政策环境模式不一致")
        self.engine = engine
        self.audit = audit
        self.retention = retention
        self.policies = policies
        self.revalidate = revalidate
        self.source_revalidate = source_revalidate
        self.resource_revalidate = resource_revalidate
        self.recipients = recipients
        self.cursors = cursors
        metadata = MetaData(schema="personal")
        self.settings = Table("notification_settings", metadata, autoload_with=engine)
        self.revisions = Table("notification_settings_revision", metadata, autoload_with=engine)
        self.commands = Table("notification_command", metadata, autoload_with=engine)
        self.messages = Table("notification_message", metadata, autoload_with=engine)
        self.read_receipts = Table("notification_read_receipt", metadata, autoload_with=engine)
        self.delivery_receipts = Table(
            "notification_delivery_receipt", metadata, autoload_with=engine
        )
        self.outbox = Table("notification_outbox", metadata, autoload_with=engine)
        self.grants = Table("resource_grant", MetaData(schema="identity"), autoload_with=engine)
        self.runs = Table("run", MetaData(schema="runtime"), autoload_with=engine)
        self.waits = Table("wait", MetaData(schema="runtime"), autoload_with=engine)
        self.cases = Table("business_case", MetaData(schema="cases"), autoload_with=engine)

    def list_messages(
        self,
        context: TrustedExecutionContext,
        limit: int,
        cursor: str | None,
        kind: str,
        channel: str | None,
        read_state: str | None,
        search: str | None,
    ) -> NotificationPage:
        if context.action != "notification.read" or not 1 <= limit <= 100:
            raise PermissionError("当前身份没有通知列表读取权限")
        if kind not in {"NOTIFICATION", "NOTIFICATION_SETTINGS"}:
            raise ValueError("通知列表类型无效")
        if channel not in (None, "WORKBENCH", "HEYSENLY"):
            raise ValueError("通知列表类型或渠道无效")
        if read_state not in (None, "READ", "UNREAD"):
            raise ValueError("通知阅读状态无效")
        if kind == "NOTIFICATION_SETTINGS":
            return self.list_settings(context, limit, cursor, channel, read_state, search)
        digest = parameter_digest({
            "resource": "personal.notifications", "limit": limit, "kind": kind,
            "channel": channel, "read_state": read_state, "search": search,
        })
        page = None if cursor is None else self.cursors.decode_page(cursor, context, digest)
        as_of = datetime.now(UTC) if page is None else page.as_of
        with self.engine.begin() as connection:
            self._scope(connection, context)
            query = self.message_query(context, as_of, channel, read_state, search)
            total_count = connection.scalar(query.with_only_columns(func.count()))
            if page is not None:
                query = query.where(or_(
                    self.messages.c.created_at < page.created_at,
                    and_(self.messages.c.created_at == page.created_at,
                         self.messages.c.notification_id < page.run_id),
                ))
            rows = connection.execute(query.order_by(
                self.messages.c.created_at.desc(), self.messages.c.notification_id.desc()
            ).limit(limit + 1)).mappings().all()
            items: list[
                NotificationSettingsView | NotificationMessageView | NotificationDeletedView
            ] = []
            for row in rows[:limit]:
                items.append(self._message_view(connection, context, row))
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = self.cursors.page(
                    context, digest, last["created_at"], last["notification_id"], as_of
                )
            return NotificationPage.model_validate({
                "items": items, "next_cursor": next_cursor,
                "total_count": str(total_count), "as_of": as_of,
            })

    def message_query(
        self, context: TrustedExecutionContext, as_of: datetime, channel: str | None,
        read_state: str | None, search: str | None, delivery_status: str | None = None,
    ) -> Select[tuple[Any, ...]]:
        source_grant = exists(select(self.grants.c.grant_id).where(
            self.grants.c.environment_id == context.environment_id,
            self.grants.c.organization_id == context.organization_id,
            self.grants.c.principal_id == context.executor_id,
            self.grants.c.purpose == context.purpose,
            self.grants.c.valid_from <= func.statement_timestamp(),
            self.grants.c.valid_until > func.statement_timestamp(),
            self.grants.c.revoked_at.is_(None),
            or_(
                and_(self.messages.c.source_kind.in_(("RUN", "WAIT")),
                     self.grants.c.resource_id == self.messages.c.source_run_id,
                     self.grants.c.action == "run.read"),
                and_(self.messages.c.source_kind == "CASE",
                     self.grants.c.resource_id == self.messages.c.source_resource_id,
                     self.grants.c.action == "case.read"),
            ),
        ))
        receipt_exists = exists(select(self.read_receipts.c.receipt_id).where(
            self.read_receipts.c.environment_id == self.messages.c.environment_id,
            self.read_receipts.c.organization_id == self.messages.c.organization_id,
            self.read_receipts.c.notification_id == self.messages.c.notification_id,
            self.read_receipts.c.read_by == context.executor_id,
        ))
        run_exists = exists(select(self.runs.c.run_id).where(
            self.runs.c.environment_id == self.messages.c.environment_id,
            self.runs.c.organization_id == self.messages.c.organization_id,
            self.runs.c.run_id == self.messages.c.source_run_id,
        ))
        wait_exists = exists(select(self.waits.c.wait_id).where(
            self.waits.c.environment_id == self.messages.c.environment_id,
            self.waits.c.organization_id == self.messages.c.organization_id,
            self.waits.c.run_id == self.messages.c.source_run_id,
            self.waits.c.wait_id == self.messages.c.source_resource_id,
        ))
        case_exists = exists(select(self.cases.c.case_id).where(
            self.cases.c.environment_id == self.messages.c.environment_id,
            self.cases.c.organization_id == self.messages.c.organization_id,
            self.cases.c.case_id == self.messages.c.source_resource_id,
        ))
        query = select(self.messages).where(
            self.messages.c.environment_id == context.environment_id,
            self.messages.c.organization_id == context.organization_id,
            self.messages.c.receiver_id == context.executor_id,
            self.messages.c.created_at <= as_of,
            source_grant,
            or_(
                and_(self.messages.c.source_kind == "RUN", run_exists),
                and_(self.messages.c.source_kind == "WAIT", wait_exists),
                and_(self.messages.c.source_kind == "CASE", case_exists),
            ),
        )
        if channel is not None:
            query = query.where(self.messages.c.channel == channel)
        if read_state is not None:
            query = query.where(receipt_exists if read_state == "READ" else ~receipt_exists)
        if search:
            query = query.where(self.messages.c.title.icontains(search, autoescape=True))
        if delivery_status is not None:
            query = query.where(self.messages.c.delivery_status == delivery_status)
        return query

    def list_settings(
        self, context: TrustedExecutionContext, limit: int, cursor: str | None,
        channel: str | None, read_state: str | None, search: str | None,
    ) -> NotificationPage:
        if read_state is not None or search:
            raise ValueError("提醒设置不支持阅读状态或标题筛选")
        digest = parameter_digest({
            "resource": "personal.notification.settings", "limit": limit, "channel": channel,
        })
        page = None if cursor is None else self.cursors.decode_page(cursor, context, digest)
        as_of = datetime.now(UTC) if page is None else page.as_of
        with self.engine.begin() as connection:
            self._scope(connection, context)
            grant_exists = exists(select(self.grants.c.grant_id).where(
                self.grants.c.environment_id == context.environment_id,
                self.grants.c.organization_id == context.organization_id,
                self.grants.c.principal_id == context.executor_id,
                self.grants.c.resource_id == self.settings.c.settings_id,
                self.grants.c.action == "notification.read",
                self.grants.c.purpose == context.purpose,
                self.grants.c.valid_from <= func.statement_timestamp(),
                self.grants.c.valid_until > func.statement_timestamp(),
                self.grants.c.revoked_at.is_(None),
            ))
            query = select(
                self.settings, self.revisions.c.definition, self.revisions.c.source_ref
            ).join(
                self.revisions,
                (self.settings.c.environment_id == self.revisions.c.environment_id)
                & (self.settings.c.organization_id == self.revisions.c.organization_id)
                & (self.settings.c.settings_id == self.revisions.c.settings_id)
                & (self.settings.c.current_revision == self.revisions.c.revision),
            ).where(
                self.settings.c.environment_id == context.environment_id,
                self.settings.c.organization_id == context.organization_id,
                self.settings.c.owner_id == context.executor_id,
                self.settings.c.created_at <= as_of,
                grant_exists,
            )
            rows = connection.execute(query.order_by(
                self.settings.c.created_at.desc(), self.settings.c.settings_id.desc()
            )).mappings().all()
            filtered = [
                row for row in rows
                if channel is None or channel in row["definition"]["channels"]
            ]
            total_count = len(filtered)
            if page is not None:
                filtered = [
                    row for row in filtered
                    if (row["created_at"], row["settings_id"]) < (page.created_at, page.run_id)
                ]
            items: list[NotificationSettingsView] = []
            for row in filtered[:limit]:
                self.resource_revalidate(
                    connection, context, row["settings_id"], "notification.read"
                )
                items.append(NotificationSettingsView.model_validate({
                    "environment_id": row["environment_id"],
                    "organization_id": row["organization_id"],
                    "resource_id": row["settings_id"], "version": str(row["current_revision"]),
                    "revision": str(row["current_revision"]), "owner_id": row["owner_id"],
                    "source_ref": row["source_ref"], "created_by": row["created_by"],
                    "created_at": row["created_at"].astimezone(UTC),
                    "updated_at": row["updated_at"].astimezone(UTC),
                    "kind": "NOTIFICATION_SETTINGS", "definition": row["definition"],
                    "dispatch_state": row["dispatch_state"], "acknowledgement_ref": None,
                }))
            next_cursor = None
            if len(filtered) > limit:
                last = filtered[limit - 1]
                next_cursor = self.cursors.page(
                    context, digest, last["created_at"], last["settings_id"], as_of
                )
            return NotificationPage.model_validate({
                "items": items, "next_cursor": next_cursor,
                "total_count": str(total_count), "as_of": as_of,
            })

    def list_receipts(
        self, context: TrustedExecutionContext, notification_id: UUID,
        limit: int, cursor: str | None,
    ) -> NotificationReceiptPage:
        if (
            context.action != "notification.read_receipts"
            or context.resource_id != context.organization_id
            or not 1 <= limit <= 100
        ):
            raise PermissionError("当前身份没有通知回执读取权限")
        digest = parameter_digest({
            "resource": "personal.notification.receipts",
            "notification_id": str(notification_id), "limit": limit,
        })
        page = None if cursor is None else self.cursors.decode_page(cursor, context, digest)
        as_of = datetime.now(UTC) if page is None else page.as_of
        with self.engine.begin() as connection:
            self._scope(connection, context)
            message = connection.execute(select(self.messages).where(
                self.messages.c.environment_id == context.environment_id,
                self.messages.c.organization_id == context.organization_id,
                self.messages.c.notification_id == notification_id,
                self.messages.c.receiver_id == context.executor_id,
            )).mappings().one_or_none()
            if message is None:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            self.source_revalidate(connection, context, message)
            read_rows = connection.execute(select(self.read_receipts).where(
                self.read_receipts.c.environment_id == context.environment_id,
                self.read_receipts.c.organization_id == context.organization_id,
                self.read_receipts.c.notification_id == notification_id,
                self.read_receipts.c.read_at <= as_of,
            )).mappings().all()
            delivery_rows = connection.execute(select(self.delivery_receipts).where(
                self.delivery_receipts.c.environment_id == context.environment_id,
                self.delivery_receipts.c.organization_id == context.organization_id,
                self.delivery_receipts.c.notification_id == notification_id,
                self.delivery_receipts.c.started_at <= as_of,
            )).mappings().all()
            entries: list[
                tuple[datetime, UUID, NotificationDeliveryReceipt | NotificationReadReceipt]
            ] = []
            for row in read_rows:
                view = NotificationReadReceipt.model_validate({
                    **dict(row), "kind": "READ",
                    "displayed_revision": str(row["displayed_revision"]),
                })
                entries.append((row["read_at"], row["receipt_id"], view))
            for row in delivery_rows:
                view = NotificationDeliveryReceipt.model_validate({**dict(row), "kind": "DELIVERY"})
                entries.append((row["started_at"], row["receipt_id"], view))
            entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
            if page is not None:
                entries = [
                    item for item in entries if (item[0], item[1]) < (page.created_at, page.run_id)
                ]
            next_cursor = None
            if len(entries) > limit:
                last = entries[limit - 1]
                next_cursor = self.cursors.page(context, digest, last[0], last[1], as_of)
            return NotificationReceiptPage(
                items=[item[2] for item in entries[:limit]], next_cursor=next_cursor
            )

    def _message_view(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping
    ) -> NotificationMessageView:
        self.source_revalidate(connection, context, row)
        receipt = connection.execute(select(self.read_receipts).where(
            self.read_receipts.c.environment_id == context.environment_id,
            self.read_receipts.c.organization_id == context.organization_id,
            self.read_receipts.c.notification_id == row["notification_id"],
            self.read_receipts.c.read_by == context.executor_id,
        )).mappings().one_or_none()
        data = dict(row)
        data.pop("notification_id")
        return NotificationMessageView.model_validate({
            **data, "kind": "NOTIFICATION", "resource_id": row["notification_id"],
            "revision": "1", "version": str(row["version"]),
            "owner_id": row["receiver_id"], "source_ref": row["event_id"],
            "source_version": str(row["source_version"]),
            "settings_revision": str(row["settings_revision"]),
            "read_state": "READ" if receipt else "UNREAD",
            "read_receipt_ref": str(receipt["receipt_id"]) if receipt else None,
            "read_at": receipt["read_at"] if receipt else None,
            "read_by": receipt["read_by"] if receipt else None,
        })

    def append_event(
        self, connection: Connection, context: TrustedExecutionContext, notification_id: UUID,
        attempt_id: UUID | None, event_type: str, occurred_at: datetime, audit_ref: UUID,
    ) -> None:
        if connection.engine is not self.engine or not connection.in_transaction():
            raise ValueError("通知事件需要所属服务的当前事务")
        row = connection.execute(select(self.messages).where(
            self.messages.c.environment_id == context.environment_id,
            self.messages.c.organization_id == context.organization_id,
            self.messages.c.notification_id == notification_id,
        )).mappings().one()
        event = NotificationStateEvent.model_validate({
            "environment_id": context.environment_id, "organization_id": context.organization_id,
            "event_id": uuid4(), "notification_id": notification_id, "attempt_id": attempt_id,
            "receiver_id": row["receiver_id"], "channel": row["channel"],
            "message_version": str(row["version"]), "event_type": event_type,
            "delivery_status": row["delivery_status"], "schema_version": "1.0.0",
            "occurred_at": occurred_at, "audit_ref": audit_ref,
        })
        self.audit.schemas.validate_reference(
            "urn:senly:lld:personal:1.0.0#/$defs/NotificationStateEvent",
            event.model_dump(mode="json"),
        )
        values = event.model_dump()
        values["message_version"] = int(event.message_version)
        values["channel"] = event.channel.value
        values["event_type"] = event.event_type.value
        values["delivery_status"] = event.delivery_status.value
        connection.execute(insert(self.outbox).values(**values, delivered_at=None))

    def acknowledge(
        self, context: TrustedExecutionContext, notification_id: UUID,
        body: NotificationAcknowledgeInput, key: str, expected_version: str | None,
    ) -> NotificationMessageView:
        if (
            context.action != "notification.acknowledge"
            or context.resource_id != context.organization_id
        ):
            raise PermissionError("当前身份没有通知阅读确认权限")
        if expected_version is None:
            raise IdentityFailure(428, "NOTIFICATION_VERSION_REQUIRED", "通知阅读需要当前版本")
        if expected_version != body.version:
            raise IdentityFailure(409, "NOTIFICATION_VERSION_CONFLICT", "通知版本不一致")
        if not key.strip() or len(key) > 128:
            raise ValueError("通知阅读请求标识无效")
        digest = parameter_digest({
            "notification_id": str(notification_id), "input": body.model_dump(mode="json"),
        })
        with self.engine.begin() as connection:
            self._scope(connection, context)
            row = connection.execute(select(self.messages).where(
                self.messages.c.environment_id == context.environment_id,
                self.messages.c.organization_id == context.organization_id,
                self.messages.c.notification_id == notification_id,
                self.messages.c.receiver_id == context.executor_id,
            ).with_for_update()).mappings().one_or_none()
            if row is None:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            self.source_revalidate(connection, context, row)
            prior = connection.execute(select(self.commands).where(
                self.commands.c.environment_id == context.environment_id,
                self.commands.c.organization_id == context.organization_id,
                self.commands.c.executor_id == context.executor_id,
                self.commands.c.operation == "acknowledge",
                self.commands.c.idempotency_key == key,
            )).mappings().one_or_none()
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise IdentityFailure(
                        409, "IDEMPOTENCY_CONFLICT", "通知阅读请求标识对应不同内容"
                    )
                return NotificationMessageView.model_validate(prior["response"])
            if str(row["version"]) != expected_version or body.displayed_revision != "1":
                raise IdentityFailure(
                    409, "NOTIFICATION_VERSION_CONFLICT", "通知版本或展示内容版本已经变化"
                )
            if body.source_ref != row["event_id"]:
                raise IdentityFailure(
                    409, "NOTIFICATION_SOURCE_CHANGED", "通知阅读来源与原事件不一致"
                )
            existing = connection.scalar(select(self.read_receipts.c.receipt_id).where(
                self.read_receipts.c.environment_id == context.environment_id,
                self.read_receipts.c.organization_id == context.organization_id,
                self.read_receipts.c.notification_id == notification_id,
                self.read_receipts.c.read_by == context.executor_id,
            ))
            if existing is not None:
                raise IdentityFailure(409, "NOTIFICATION_ALREADY_READ", "通知已有阅读回执")
            now = datetime.now(UTC)
            policy = self.retention.current(context)
            if (
                (policy.environment_id, policy.organization_id)
                != (context.environment_id, context.organization_id)
                or not policy.valid_from <= now < policy.valid_until
                or not policy.source_ref.strip()
            ):
                raise PermissionError("当前范围缺少有效审计保留政策")
            receipt_id, audit_id = uuid4(), uuid4()
            scope = {
                "environment_id": context.environment_id,
                "organization_id": context.organization_id,
            }
            connection.execute(insert(self.read_receipts).values(
                **scope, receipt_id=receipt_id, notification_id=notification_id,
                displayed_revision=1, read_by=context.executor_id, read_at=now,
                evidence_ref=audit_id,
            ))
            connection.execute(update(self.messages).where(
                self.messages.c.environment_id == context.environment_id,
                self.messages.c.organization_id == context.organization_id,
                self.messages.c.notification_id == notification_id,
            ).values(version=self.messages.c.version + 1, updated_at=now))
            self.audit.append(connection, context, AuditEventDraft(
                event_id=audit_id, resource_id=notification_id, event_type="notification.read",
                run_id=None, step_id=None, trace_id=None, span_id=None, parent_span_id=None,
                occurred_at=now, object_ref="personal.notification_message/" + str(notification_id),
                object_version=str(int(row["version"]) + 1), outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=policy.source_ref)],
                retention_policy_id=policy.retention_policy_id, correction_of=None,
                correction_reason=None, integrity_state=IntegrityState.Complete,
            ))
            self.append_event(
                connection, context, notification_id, None, "notification.read", now, audit_id
            )
            updated = connection.execute(select(self.messages).where(
                self.messages.c.environment_id == context.environment_id,
                self.messages.c.organization_id == context.organization_id,
                self.messages.c.notification_id == notification_id,
            )).mappings().one()
            view = self._message_view(connection, context, updated)
            connection.execute(insert(self.commands).values(
                **scope, executor_id=context.executor_id, operation="acknowledge",
                idempotency_key=key, parameter_hash=digest, resource_id=notification_id,
                response=view.model_dump(mode="json"),
            ))
            return view

    @staticmethod
    def _send_after(
        definition: NotificationSettingsDefinition, now: datetime
    ) -> tuple[bool, datetime | None]:
        quiet = definition.quiet_hours
        if not quiet.enabled:
            return False, None
        zone = ZoneInfo(quiet.timezone)
        local = now.astimezone(zone)
        start = time.fromisoformat(quiet.start)
        end = time.fromisoformat(quiet.end)
        current = local.timetz().replace(tzinfo=None)
        if start == end:
            return True, None
        if start < end and not start <= current < end:
            return False, None
        if start > end and end <= current < start:
            return False, None
        day = local.date()
        if start > end and current >= start:
            day += timedelta(days=1)
        target = datetime.combine(day, end, tzinfo=zone)
        utc_target = target.astimezone(UTC)
        if utc_target.astimezone(zone).replace(tzinfo=None) != target.replace(tzinfo=None):
            raise ValueError("静默结束时间在当前时区不存在")
        return True, utc_target

    def consume_event(
        self, context: TrustedExecutionContext, source_kind: str, event_id: UUID, receiver_id: UUID,
        *, source_resource_id: UUID | None = None, source_version: str | None = None,
        connection: Connection | None = None,
    ) -> tuple[UUID, ...]:
        if context.action != "notification.consume":
            raise PermissionError("当前身份没有通知事件消费权限")
        with self._transaction(connection) as connection:
            self.recipients.lock(connection, context, receiver_id)
            self._scope(connection, context)
            if source_kind == "runtime":
                sources = runtime_wait_sources(connection, context, event_id, receiver_id)
            elif source_kind == "cases":
                sources = case_handoff_sources(connection, context, event_id)
            else:
                raise ValueError("通知事件来源未登记")
            sources = tuple(source for source in sources if source.receiver_id == receiver_id)
            if (source_resource_id is None) != (source_version is None):
                raise ValueError("通知消费需要完整来源对象和版本")
            if source_resource_id is not None:
                sources = tuple(
                    source for source in sources
                    if source.resource_id == source_resource_id
                    and source.resource_version == source_version
                )
            if not sources:
                raise ValueError("原事件没有当前接收人的通知来源")
            result: list[UUID] = []
            now = datetime.now(UTC)
            for source in sources:
                self.recipients.require(connection, context, source)
                self.source_revalidate(connection, context, {
                    "source_kind": source.kind.value,
                    "source_run_id": source.run_id,
                    "source_resource_id": source.resource_id,
                })
                settings_rows = connection.execute(
                    select(self.settings, self.revisions.c.definition)
                    .join(self.revisions, (
                        (self.settings.c.environment_id == self.revisions.c.environment_id)
                        & (self.settings.c.organization_id == self.revisions.c.organization_id)
                        & (self.settings.c.settings_id == self.revisions.c.settings_id)
                        & (self.settings.c.current_revision == self.revisions.c.revision)
                    ))
                    .where(
                        self.settings.c.environment_id == context.environment_id,
                        self.settings.c.organization_id == context.organization_id,
                        self.settings.c.owner_id == source.receiver_id,
                        self.settings.c.dispatch_state == "Enabled",
                    )
                    .order_by(self.settings.c.settings_id)
                    .with_for_update(read=True, of=self.settings)
                ).mappings().all()
                matched: list[tuple[RowMapping, NotificationSettingsDefinition]] = []
                for row in settings_rows:
                    definition = NotificationSettingsDefinition.model_validate(row["definition"])
                    if source.event_type not in definition.enabled_event_types:
                        continue
                    verified = self.policies.verify(connection, context, definition)
                    if source.kind.value == "CASE" and not verified.handoff.enabled:
                        raise PermissionError("当前交接通知政策未启用")
                    matched.append((row, definition))
                if len(matched) != 1:
                    raise ValueError("通知事件缺少唯一有效接收设置")
                row, definition = matched[0]
                if source.event_type not in {
                    NotificationEventType.HUMAN_REQUIRED,
                    NotificationEventType.HANDOFF_RECEIVED,
                    NotificationEventType.HANDOFF_RETURNED,
                }:
                    raise ValueError("通知事件类型尚未登记消费规则")
                deferred, send_after = self._send_after(definition, now)
                for channel in definition.channels:
                    digest = parameter_digest({
                        "event_id": str(source.event_id), "source_kind": source.kind.value,
                        "source_resource_id": str(source.resource_id),
                        "source_version": source.resource_version,
                        "receiver_id": str(source.receiver_id), "channel": channel.value,
                    })
                    notification_id = uuid4()
                    values: dict[str, Any] = {
                        "environment_id": context.environment_id,
                        "organization_id": context.organization_id,
                        "notification_id": notification_id, "receiver_id": source.receiver_id,
                        "event_id": source.event_id, "settings_id": row["settings_id"],
                        "settings_revision": row["current_revision"],
                        "source_kind": source.kind.value, "source_resource_id": source.resource_id,
                        "source_version": int(source.resource_version),
                        "source_run_id": source.run_id,
                        "event_type": source.event_type.value,
                        "source_occurred_at": source.occurred_at,
                        "deduplication_hash": digest, "channel": channel.value,
                        "dispatch_state": "Enabled",
                        "delivery_status": "Deferred" if deferred else "Pending",
                        "receipt_ref": None, "send_after": send_after, "sent_at": None,
                        "delivered_at": None, "presentation": "PRESENCE_ONLY", "content_ref": None,
                        "title": source.title, "error": None, "created_by": context.executor_id,
                        "created_at": now, "updated_at": now, "version": 1,
                    }
                    statement = pg_insert(self.messages).values(**values).on_conflict_do_nothing(
                        constraint="notification_event_receiver_channel"
                    ).returning(self.messages.c.notification_id)
                    inserted = connection.scalar(statement)
                    if inserted is not None:
                        audit_id = uuid4()
                        retention = self.retention.current(context)
                        if (
                            (retention.environment_id, retention.organization_id)
                            != (context.environment_id, context.organization_id)
                            or not retention.valid_from <= now < retention.valid_until
                            or not retention.source_ref.strip()
                        ):
                            raise PermissionError("当前范围缺少有效审计保留政策")
                        self.audit.append(connection, context, AuditEventDraft(
                            event_id=audit_id, resource_id=inserted,
                            event_type="notification.message.create", run_id=source.run_id,
                            step_id=None, trace_id=None, span_id=None, parent_span_id=None,
                            occurred_at=now,
                            object_ref="personal.notification_message/" + str(inserted),
                            object_version="1", outcome=Outcome.Succeeded,
                            evidence_refs=[
                                EvidenceRef(root=retention.source_ref),
                                EvidenceRef(root="urn:senly:event:" + str(source.event_id)),
                            ],
                            retention_policy_id=retention.retention_policy_id, correction_of=None,
                            correction_reason=None, integrity_state=IntegrityState.Complete,
                        ))
                        self.append_event(
                            connection, context, inserted, None,
                            "notification.message.create", now, audit_id,
                        )
                    if inserted is None:
                        inserted = connection.scalar(select(self.messages.c.notification_id).where(
                            self.messages.c.environment_id == context.environment_id,
                            self.messages.c.organization_id == context.organization_id,
                            self.messages.c.deduplication_hash == digest,
                        ))
                    if inserted is None:
                        raise ValueError("通知事件去重记录不可读取")
                    result.append(inserted)
            return tuple(result)

    @contextmanager
    def _transaction(self, connection: Connection | None) -> Generator[Connection]:
        if connection is None:
            with self.engine.begin() as current:
                yield current
            return
        if connection.engine is not self.engine or not connection.in_transaction():
            raise ValueError("通知消费需要所属服务的当前事务")
        yield connection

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
        self.revalidate(connection, context)

    def require_current(self, connection: Connection, context: TrustedExecutionContext) -> None:
        self._scope(connection, context)

    def create_settings(
        self, context: TrustedExecutionContext, body: NotificationCreateInput, key: str
    ) -> NotificationSettingsView:
        if context.action != "notification.create":
            raise PermissionError("当前身份没有通知设置创建权限")
        if not key.strip() or len(key) > 128:
            raise ValueError("通知设置请求标识无效")
        self.audit.schemas.validate_reference(
            "urn:senly:lld:personal:1.0.0#/$defs/NotificationCreateInput",
            body.model_dump(mode="json"),
        )
        ZoneInfo(body.definition.quiet_hours.timezone)
        digest = parameter_digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self._scope(connection, context)
            prior = connection.execute(
                select(self.commands).where(
                    self.commands.c.environment_id == context.environment_id,
                    self.commands.c.organization_id == context.organization_id,
                    self.commands.c.executor_id == context.executor_id,
                    self.commands.c.operation == "create_settings",
                    self.commands.c.idempotency_key == key,
                )
            ).mappings().one_or_none()
            if prior is not None:
                if prior["parameter_hash"] != digest:
                    raise ValueError("通知设置请求标识对应不同内容")
                return NotificationSettingsView.model_validate(prior["response"])
            self.policies.verify(connection, context, body.definition)
            now = datetime.now(UTC)
            retention = self.retention.current(context)
            if (
                (retention.environment_id, retention.organization_id)
                != (context.environment_id, context.organization_id)
                or not retention.valid_from <= now < retention.valid_until
                or not retention.source_ref.strip()
            ):
                raise PermissionError("当前范围缺少有效审计保留政策")
            settings_id = uuid4()
            scope = {
                "environment_id": context.environment_id,
                "organization_id": context.organization_id,
            }
            connection.execute(insert(self.settings).values(
                **scope, settings_id=settings_id, owner_id=context.executor_id, current_revision=1,
                dispatch_state="Enabled", created_by=context.executor_id,
                created_at=now, updated_at=now,
            ))
            connection.execute(insert(self.revisions).values(
                **scope, settings_id=settings_id, owner_id=context.executor_id, revision=1,
                definition=body.definition.model_dump(mode="json"),
                source_ref=str(context.grant_id),
                created_by=context.executor_id, created_at=now,
            ))
            view = NotificationSettingsView(
                **scope, resource_id=settings_id, version="1", revision="1",
                owner_id=context.executor_id,
                source_ref=context.grant_id, created_by=context.executor_id, created_at=now,
                updated_at=now, kind="NOTIFICATION_SETTINGS", definition=body.definition,
                dispatch_state=NotificationDispatchState.Enabled, acknowledgement_ref=None,
            )
            self.audit.append(connection, context, AuditEventDraft(
                event_id=uuid4(), resource_id=settings_id,
                event_type="notification.settings.create",
                run_id=None, step_id=None, trace_id=None, span_id=None, parent_span_id=None,
                occurred_at=now, object_ref="personal.notification_settings/" + str(settings_id),
                object_version="1", outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=retention.source_ref)],
                retention_policy_id=retention.retention_policy_id, correction_of=None,
                correction_reason=None, integrity_state=IntegrityState.Complete,
            ))
            connection.execute(insert(self.commands).values(
                **scope, executor_id=context.executor_id, operation="create_settings",
                idempotency_key=key, parameter_hash=digest, resource_id=settings_id,
                response=view.model_dump(mode="json"),
            ))
            return view

    def get_settings(
        self, context: TrustedExecutionContext, settings_id: UUID
    ) -> NotificationSettingsView:
        if context.action != "notification.read" or context.resource_id != settings_id:
            raise PermissionError("当前身份没有通知设置读取权限")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            row = connection.execute(
                select(self.settings, self.revisions.c.definition, self.revisions.c.source_ref)
                .join(self.revisions, (
                    (self.settings.c.environment_id == self.revisions.c.environment_id)
                    & (self.settings.c.organization_id == self.revisions.c.organization_id)
                    & (self.settings.c.settings_id == self.revisions.c.settings_id)
                    & (self.settings.c.current_revision == self.revisions.c.revision)
                ))
                .where(
                    self.settings.c.environment_id == context.environment_id,
                    self.settings.c.organization_id == context.organization_id,
                    self.settings.c.settings_id == settings_id,
                    self.settings.c.owner_id == context.executor_id,
                )
            ).mappings().one()
            return NotificationSettingsView.model_validate({
                "environment_id": row["environment_id"], "organization_id": row["organization_id"],
                "resource_id": row["settings_id"], "version": str(row["current_revision"]),
                "revision": str(row["current_revision"]), "owner_id": row["owner_id"],
                "source_ref": row["source_ref"], "created_by": row["created_by"],
                "created_at": row["created_at"].astimezone(UTC),
                "updated_at": row["updated_at"].astimezone(UTC),
                "kind": "NOTIFICATION_SETTINGS", "definition": row["definition"],
                "dispatch_state": row["dispatch_state"], "acknowledgement_ref": None,
            })
