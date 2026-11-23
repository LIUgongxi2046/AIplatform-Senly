from datetime import UTC, datetime
from typing import Any, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import MetaData, Table, insert, select, text, update
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.core_models import SessionScope
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.models import RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, RetentionPolicySource

ModelT = TypeVar("ModelT", bound=BaseModel)


class ManagedCommand:
    def __init__(
        self,
        directory: IdentityDirectory,
        audit: AuditStore,
        policies: RetentionPolicySource,
    ) -> None:
        if policies.mode != directory.authority.settings.mode:
            raise ValueError("审计政策来源与当前环境模式不符")
        self.directory = directory
        self.audit = audit
        self.policies = policies
        self.command = Table(
            "management_command",
            MetaData(schema="identity"),
            autoload_with=directory.store.engine,
        )

    def begin(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        scope: SessionScope,
        identity: AuthenticatedIdentity,
        *,
        resource_id: UUID,
        action: str,
        operation: str,
        key: str,
        code: str,
        denial: str,
    ) -> tuple[datetime, RetentionPolicy]:
        session_digest = identity.session_digest
        now = datetime.now(UTC)
        if (
            scope.environment_id != context.environment_id
            or scope.organization_id != context.organization_id
            or scope.policy_version != context.policy_version
            or scope.purpose != context.purpose
            or not scope.selected_at <= now < scope.expires_at
        ):
            raise IdentityFailure(403, code + "_SCOPE_DENIED", denial)
        policy = self.policies.current(context)
        self.directory.require_current(
            connection,
            context,
            resource_id,
            action,
            authenticated_identity=identity,
        )
        session: RowMapping | None = None
        saved_scope: SessionScope | None = None
        if session_digest is not None:
            session = (
                connection.execute(
                    select(self.directory.store.session)
                    .where(
                        self.directory.store.session.c.environment_id == context.environment_id,
                        self.directory.store.session.c.session_digest == session_digest,
                        self.directory.store.session.c.principal_id == context.executor_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            scope_row = (
                connection.execute(
                    select(self.directory.store.scope)
                    .where(
                        self.directory.store.scope.c.environment_id == context.environment_id,
                        self.directory.store.scope.c.session_digest == session_digest,
                        self.directory.store.scope.c.principal_id == context.executor_id,
                    )
                    .with_for_update(read=True)
                )
                .mappings()
                .one_or_none()
            )
            if session is None or scope_row is None:
                raise IdentityFailure(401, "SESSION_REVOKED", "当前会话或范围已经失效")
            saved_scope = SessionScope.model_validate(
                {
                    **{name: scope_row[name] for name in SessionScope.model_fields},
                    "scope_version": str(scope_row["scope_version"]),
                    "policy_version": str(scope_row["policy_version"]),
                }
            )
        lock_key = parameter_digest(
            {
                "environment_id": str(context.environment_id),
                "organization_id": str(context.organization_id),
                "principal_id": str(context.executor_id),
                "operation": operation,
                "key": key,
            }
        )
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": lock_key}
        )
        checked_at = datetime.now(UTC)
        if checked_at >= scope.expires_at or (
            session_digest is not None
            and (
                session is None
                or saved_scope != scope
                or session["revoked_at"] is not None
                or checked_at >= session["expires_at"]
            )
        ):
            raise IdentityFailure(
                409,
                "SESSION_SCOPE_CHANGED",
                "当前会话范围已经变化",
                RecoveryAction.READ_CURRENT,
            )
        if (
            policy.environment_id != context.environment_id
            or policy.organization_id != context.organization_id
            or not policy.source_ref.strip()
            or not policy.valid_from <= checked_at < policy.valid_until
        ):
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return checked_at, policy

    def recheck_after_lock(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        scope: SessionScope,
        identity: AuthenticatedIdentity,
        resource_id: UUID,
        action: str,
        policy: RetentionPolicy,
    ) -> datetime:
        self.directory.require_current(
            connection, context, resource_id, action, authenticated_identity=identity
        )
        checked_at = datetime.now(UTC)
        if not scope.selected_at <= checked_at < scope.expires_at:
            raise IdentityFailure(409, "SESSION_SCOPE_CHANGED", "当前会话范围已经变化")
        if not policy.valid_from <= checked_at < policy.valid_until:
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return checked_at

    def prior(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
        view_type: type[ModelT],
    ) -> ModelT | None:
        prior = (
            connection.execute(
                select(self.command).where(
                    self.command.c.environment_id == context.environment_id,
                    self.command.c.organization_id == context.organization_id,
                    self.command.c.principal_id == context.executor_id,
                    self.command.c.operation_id == operation,
                    self.command.c.client_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if prior is None:
            return None
        if prior["request_hash"] != digest:
            raise IdentityFailure(
                409,
                "IDEMPOTENCY_CONFLICT",
                "原请求标识对应不同内容",
                RecoveryAction.READ_CURRENT,
            )
        payload = connection.execute(
            select(self.directory.revision.c.payload).where(
                self.directory.revision.c.environment_id == context.environment_id,
                self.directory.revision.c.organization_id == context.organization_id,
                self.directory.revision.c.resource_id == prior["resource_id"],
                self.directory.revision.c.version == prior["result_version"],
            )
        ).scalar_one()
        return view_type.model_validate(payload)

    def insert_resource(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: Any,
        payload: dict[str, Any],
        *,
        kind: str,
        operation: str,
        key: str,
        digest: str,
        checked_at: datetime,
        policy: RetentionPolicy,
        event_id: UUID | None = None,
    ) -> UUID:
        connection.execute(
            insert(self.directory.resource).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                resource_id=view.resource_id,
                resource_kind=kind,
                version=int(view.version),
                payload=payload,
                created_by=view.created_by,
                created_at=view.created_at,
                updated_at=view.updated_at,
            )
        )
        return self.record(
            connection,
            context,
            view,
            payload,
            kind=kind,
            operation=operation,
            key=key,
            digest=digest,
            checked_at=checked_at,
            policy=policy,
            event_id=event_id,
        )

    def update_resource(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: Any,
        payload: dict[str, Any],
        *,
        kind: str,
        expected_version: str,
        operation: str,
        key: str,
        digest: str,
        checked_at: datetime,
        policy: RetentionPolicy,
        event_id: UUID | None = None,
    ) -> UUID:
        result = connection.execute(
            update(self.directory.resource)
            .where(
                self.directory.resource.c.environment_id == context.environment_id,
                self.directory.resource.c.organization_id == context.organization_id,
                self.directory.resource.c.resource_id == view.resource_id,
                self.directory.resource.c.version == int(expected_version),
            )
            .values(version=int(view.version), payload=payload, updated_at=checked_at)
        )
        if result.rowcount != 1:
            raise IdentityFailure(
                409,
                "IDENTITY_RESOURCE_STALE",
                "当前管理对象版本已经变化",
                RecoveryAction.READ_CURRENT,
            )
        return self.record(
            connection,
            context,
            view,
            payload,
            kind=kind,
            operation=operation,
            key=key,
            digest=digest,
            checked_at=checked_at,
            policy=policy,
            event_id=event_id,
        )

    def record_effect(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: Any,
        *,
        kind: str,
        operation: str,
        key: str,
        digest: str,
        checked_at: datetime,
        policy: RetentionPolicy,
    ) -> UUID:
        event_id = uuid4()
        connection.execute(
            insert(self.command).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                principal_id=context.executor_id,
                operation_id=operation,
                client_key=key,
                request_hash=digest,
                resource_id=view.resource_id,
                result_version=int(view.version),
                created_at=checked_at,
            )
        )
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=event_id,
                resource_id=event_id,
                event_type=operation,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=checked_at,
                object_ref=f"urn:senly:identity:{kind}:" + str(view.resource_id),
                object_version=view.version,
                outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=policy.source_ref)],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
        return event_id

    def record(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        view: Any,
        payload: dict[str, Any],
        *,
        kind: str,
        operation: str,
        key: str,
        digest: str,
        checked_at: datetime,
        policy: RetentionPolicy,
        event_id: UUID | None = None,
    ) -> UUID:
        connection.execute(
            insert(self.directory.revision).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                resource_id=view.resource_id,
                version=int(view.version),
                payload=payload,
                actor_id=context.executor_id,
                operation_id=operation,
                request_hash=digest,
                created_at=checked_at,
            )
        )
        connection.execute(
            insert(self.command).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                principal_id=context.executor_id,
                operation_id=operation,
                client_key=key,
                request_hash=digest,
                resource_id=view.resource_id,
                result_version=int(view.version),
                created_at=checked_at,
            )
        )
        event_id = event_id if event_id is not None else uuid4()
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=event_id,
                resource_id=event_id,
                event_type=operation,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=checked_at,
                object_ref=f"urn:senly:identity:{kind}:" + str(view.resource_id),
                object_version=view.version,
                outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=policy.source_ref)],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
        return event_id
