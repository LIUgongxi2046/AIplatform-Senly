from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import MetaData, Table, and_, func, insert, or_, select, text, tuple_, update
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.capability_models import AccessGrantView, EnforcementState, GrantStatus
from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure


class AccessGrantStore:
    def __init__(self, engine: Engine) -> None:
        metadata = MetaData(schema="tooling")
        self.record = Table("access_grant_record", metadata, autoload_with=engine)
        self.revision = Table("access_grant_revision", metadata, autoload_with=engine)
        self.command = Table("access_grant_command", metadata, autoload_with=engine)
        self.event = Table("access_grant_event", metadata, autoload_with=engine)
        self.decision = Table("access_grant_decision", metadata, autoload_with=engine)
        self.verification_request = Table(
            "access_grant_verification_request", metadata, autoload_with=engine
        )
        self.verification = Table("access_grant_verification", metadata, autoload_with=engine)
        self.consumer_receipt = Table(
            "access_grant_consumer_receipt", metadata, autoload_with=engine
        )
        self.outbox = Table("outbox", MetaData(schema="runtime"), autoload_with=engine)

    def read(
        self,
        connection: Connection,
        environment: UUID,
        organization: UUID,
        grant: UUID,
        *,
        lock: bool = False,
    ) -> AccessGrantView | None:
        query = select(self.record.c.payload).where(
            self.record.c.environment_id == str(environment),
            self.record.c.organization_id == str(organization),
            self.record.c.grant_id == grant,
        )
        if lock:
            query = query.with_for_update()
        document = connection.scalar(query)
        return AccessGrantView.model_validate(document) if document is not None else None

    def previous(
        self,
        connection: Connection,
        environment: UUID,
        organization: UUID,
        actor: UUID,
        operation: str,
        key: str,
        digest: str,
    ) -> AccessGrantView | None:
        if not connection.in_transaction():
            raise ValueError("访问授权幂等检查需要调用方当前事务")
        lock_key = f"access-grant:{environment}:{organization}:{actor}:{operation}:{key}"
        connection.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
        row = connection.execute(
            select(self.command.c.request_digest, self.revision.c.payload)
            .join(
                self.revision,
                (self.command.c.environment_id == self.revision.c.environment_id)
                & (self.command.c.organization_id == self.revision.c.organization_id)
                & (self.command.c.grant_id == self.revision.c.grant_id)
                & (self.command.c.result_version == self.revision.c.version),
            )
            .where(
                self.command.c.environment_id == str(environment),
                self.command.c.organization_id == str(organization),
                self.command.c.actor_id == actor,
                self.command.c.operation == operation,
                self.command.c.idempotency_key == key,
            )
        ).one_or_none()
        if row is None:
            return None
        if row.request_digest != digest:
            raise IdentityFailure(
                409, "IDEMPOTENCY_CONFLICT", "幂等键对应的申请内容已经变化",
                RecoveryAction.READ_CURRENT,
            )
        return AccessGrantView.model_validate(row.payload)

    def list_current(
        self,
        connection: Connection,
        environment: UUID,
        organization: UUID,
        *,
        resource_id: UUID | None,
        consumer_id: UUID | None,
        status: str | None,
        as_of: datetime,
        before: tuple[datetime, UUID] | None,
        limit: int,
        visible_resources: set[tuple[str, UUID]] | None = None,
    ) -> list[AccessGrantView]:
        if not connection.in_transaction() or not 1 <= limit <= 100:
            raise ValueError("访问授权列表需要当前事务和有效分页数量")
        query = select(self.record.c.payload).where(
            self.record.c.environment_id == str(environment),
            self.record.c.organization_id == str(organization),
            self.record.c.created_at <= as_of,
        )
        if visible_resources is not None:
            resource = tuple_(self.record.c.resource_kind, self.record.c.resource_id)
            query = query.where(resource.in_(visible_resources))
        if resource_id is not None:
            query = query.where(self.record.c.resource_id == resource_id)
        if consumer_id is not None:
            query = query.where(self.record.c.consumer_id == consumer_id)
        if status is not None:
            query = query.where(self.record.c.status == status)
        if before is not None:
            created_at, grant_id = before
            query = query.where(
                or_(
                    self.record.c.created_at < created_at,
                    and_(self.record.c.created_at == created_at, self.record.c.grant_id < grant_id),
                )
            )
        query = query.order_by(
            self.record.c.created_at.desc(), self.record.c.grant_id.desc()
        ).limit(limit + 1)
        return [AccessGrantView.model_validate(document) for document in connection.scalars(query)]

    def latest_receipt(
        self, connection: Connection, view: AccessGrantView
    ) -> RowMapping | None:
        if view.policy_version is None:
            return None
        return connection.execute(text(
            "SELECT c.*,a.object_version FROM tooling.access_grant_consumer_receipt c "
            "JOIN governance.audit_event a ON a.environment_id=c.environment_id::uuid "
            "AND a.organization_id=c.organization_id::uuid AND a.event_id=c.audit_event_id "
            "WHERE c.environment_id=:environment_id AND c.organization_id=:organization_id "
            "AND c.grant_id=:grant_id AND c.policy_version=:policy_version "
            "AND c.consumer_kind=:consumer_kind AND c.consumer_id=:consumer_id "
            "ORDER BY c.receipt_version DESC LIMIT 1"
        ), self.receipt_scope(view)).mappings().one_or_none()

    def receipt_scope(self, view: AccessGrantView) -> dict[str, str | int | UUID]:
        if view.policy_version is None:
            raise ValueError("访问授权消费方回执需要原批准政策")
        consumer = view.definition.consumer
        return {
            "environment_id": str(view.environment_id),
            "organization_id": str(view.organization_id),
            "grant_id": view.grant_id,
            "policy_version": int(view.policy_version.root),
            "consumer_kind": consumer.kind.value,
            "consumer_id": consumer.consumer_id,
        }

    def enable_applied(
        self, connection: Connection, view: AccessGrantView, now: datetime
    ) -> bool:
        return self.applied_enable_receipt(connection, view, now) is not None

    def applied_enable_receipt(
        self, connection: Connection, view: AccessGrantView, now: datetime
    ) -> RowMapping | None:
        if (
            view.status != GrantStatus.Approved
            or view.enforcement_state != EnforcementState.ENABLED
            or view.verification_ref is None
            or view.approved_expires_at is None
            or not view.definition.valid_from <= now < view.approved_expires_at
        ):
            return None
        latest = self.latest_receipt(connection, view)
        if (
            latest is not None
            and latest["operation"] == "ENABLE"
            and latest["state"] == "Applied"
            and latest["object_version"] == int(view.version)
            and latest["verification_ref"] == view.verification_ref
        ):
            return latest
        return None

    def append_pending_receipt(
        self,
        connection: Connection,
        view: AccessGrantView,
        operation: Literal["ENABLE", "DISABLE", "REVOKE"],
        audit_event_id: UUID,
        occurred_at: datetime,
    ) -> UUID:
        if not connection.in_transaction() or view.policy_version is None:
            raise ValueError("访问授权消费方回执需要当前事务和原批准政策")
        receipts = self.consumer_receipt
        receipt_scope = self.receipt_scope(view)
        prior = connection.execute(
            select(receipts.c.receipt_id, receipts.c.receipt_version)
            .filter_by(**receipt_scope)
            .order_by(receipts.c.receipt_version.desc())
            .limit(1)
        ).one_or_none()
        receipt_id = uuid4()
        connection.execute(insert(receipts).values(
            **receipt_scope,
            receipt_id=receipt_id,
            receipt_version=1 if prior is None else prior.receipt_version + 1,
            supersedes_receipt_id=None if prior is None else prior.receipt_id,
            operation=operation,
            state="Pending",
            verification_ref=view.verification_ref,
            audit_event_id=audit_event_id,
            created_at=occurred_at,
        ))
        return receipt_id

    def append(
        self,
        connection: Connection,
        view: AccessGrantView,
        actor: UUID,
        operation: str,
        key: str,
        digest: str,
        occurred_at: datetime,
        expected_version: str | None,
        *,
        reason: str | None = None,
    ) -> None:
        if not connection.in_transaction():
            raise ValueError("访问授权持久记录需要调用方当前事务")
        definition = view.definition
        document = view.model_dump(mode="json")
        scope = {
            "environment_id": str(view.environment_id),
            "organization_id": str(view.organization_id),
        }
        if expected_version is None:
            if view.version != "1":
                raise ValueError("新访问授权的版本必须为一")
            connection.execute(
                insert(self.record).values(
                    **scope,
                    grant_id=view.grant_id,
                    version=1,
                    resource_kind=definition.resource_kind.value,
                    resource_id=definition.resource_id,
                    api_resource_id=(
                        definition.resource_id if definition.resource_kind.value == "API" else None
                    ),
                    tool_resource_id=(
                        definition.resource_id if definition.resource_kind.value == "TOOL" else None
                    ),
                    resource_revision=int(definition.resource_revision),
                    consumer_kind=definition.consumer.kind.value,
                    consumer_id=definition.consumer.consumer_id,
                    status=view.status.value,
                    enforcement_state=view.enforcement_state.value,
                    verification_state=view.verification_state.value,
                    effective=view.effective,
                    payload=document,
                    created_by=view.created_by,
                    created_at=view.created_at,
                    updated_at=view.updated_at,
                )
            )
        else:
            if int(view.version) != int(expected_version) + 1:
                raise ValueError("访问授权版本必须连续")
            result = connection.execute(
                update(self.record)
                .where(
                    self.record.c.environment_id == scope["environment_id"],
                    self.record.c.organization_id == scope["organization_id"],
                    self.record.c.grant_id == view.grant_id,
                    self.record.c.version == int(expected_version),
                )
                .values(
                    version=int(view.version),
                    status=view.status.value,
                    enforcement_state=view.enforcement_state.value,
                    verification_state=view.verification_state.value,
                    effective=view.effective,
                    payload=document,
                    updated_at=view.updated_at,
                )
            )
            if result.rowcount != 1:
                raise ValueError("访问授权版本已经变化")
        event_id = uuid4()
        event_type = f"access_grant.{operation}"
        connection.execute(
            insert(self.revision).values(
                **scope,
                grant_id=view.grant_id,
                version=int(view.version),
                payload=document,
                actor_id=actor,
                operation=operation,
                created_at=occurred_at,
                event_id=event_id,
            )
        )
        connection.execute(
            insert(self.event).values(
                **scope,
                event_id=event_id,
                grant_id=view.grant_id,
                version=int(view.version),
                event_type=event_type,
                schema_version="1.0.0",
                created_at=occurred_at,
                payload={
                    "grant_id": str(view.grant_id),
                    "version": view.version,
                    "resource_kind": definition.resource_kind.value,
                    "resource_id": str(definition.resource_id),
                    "resource_revision": definition.resource_revision,
                    "consumer_kind": definition.consumer.kind.value,
                    "consumer_id": str(definition.consumer.consumer_id),
                    "scope_ref": str(definition.scope_ref),
                    "policy_version": document["policy_version"],
                    "status": view.status.value,
                    "verification_ref": (
                        str(view.verification_ref) if view.verification_ref else None
                    ),
                    "occurred_at": occurred_at.isoformat(),
                },
            )
        )
        connection.execute(
            insert(self.outbox).values(
                event_id=event_id,
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                aggregate_id=view.grant_id,
                aggregate_version=int(view.version),
                event_type=event_type,
                schema_version="1.0.0",
                payload_ref=event_id,
                created_at=occurred_at,
            )
        )
        connection.execute(
            insert(self.command).values(
                **scope,
                actor_id=actor,
                operation=operation,
                idempotency_key=key,
                request_digest=digest,
                grant_id=view.grant_id,
                result_version=int(view.version),
                created_at=occurred_at,
                reason=reason,
            )
        )
