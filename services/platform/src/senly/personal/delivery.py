from collections.abc import Callable, Mapping
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from threading import Event, RLock
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    MetaData,
    Table,
    and_,
    case,
    exists,
    func,
    insert,
    null,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.engine import Connection

from senly.contracts.core_models import SessionScope
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.models import CreateRunRequest, RunInput3
from senly.contracts.personal_models import (
    NotificationDeliveryAcknowledgeInput,
    NotificationDeliveryAttemptView,
    NotificationDeliveryEvent,
    NotificationDeliveryInput,
    NotificationDeliveryReceipt,
    NotificationDeliveryResult,
    NotificationSettingsDefinition,
)
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.personal.delivery_manifest import NODE, QUEUE, RESULT_REF
from senly.personal.notifications import NotificationService
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope
from senly.runtime.service import RunService


class WorkbenchDeliveries:
    def __init__(
        self, notifications: NotificationService, runs: RunService,
        application_id: UUID, manifest_id: UUID,
        sender_revalidate: Callable[
            [Connection, TrustedExecutionContext, AuthenticatedIdentity], None
        ],
        sender_source_revalidate: Callable[
            [Connection, TrustedExecutionContext, Mapping[str, object], AuthenticatedIdentity], None
        ],
        ack_authorize: Callable[
            [Connection, AuthenticatedIdentity, TrustedExecutionContext],
            TrustedExecutionContext | None,
        ],
    ) -> None:
        if runs.engine is not notifications.engine:
            raise ValueError("工作台发送与通知服务需要同一数据库连接")
        self.notifications = notifications
        self.runs = runs
        self.application_id = application_id
        self.manifest_id = manifest_id
        self.sender_revalidate = sender_revalidate
        self.sender_source_revalidate = sender_source_revalidate
        self.ack_authorize = ack_authorize
        metadata = MetaData(schema="personal")
        self.attempts = Table(
            "notification_delivery_attempt", metadata, autoload_with=notifications.engine
        )
        self.confirmations = Table(
            "notification_delivery_confirmation", metadata, autoload_with=notifications.engine
        )
        self._lock = RLock()
        self._connections: dict[
            str, tuple[AuthenticatedIdentity, TrustedExecutionContext, SessionScope, UUID]
        ] = {}
        self._sent: dict[UUID, Event] = {}
        self._assigned: dict[UUID, tuple[str, UUID]] = {}
        self._leases: dict[
            UUID, tuple[JobLease, AuthenticatedIdentity, TrustedExecutionContext]
        ] = {}
        self._sent_gate = Event()
        self._sent_gate.set()
        self._reconcile_gate = Event()
        self._reconcile_gate.set()
        self._lease_seconds = 60

    def pause_sent(self) -> None:
        self._sent_gate.clear()

    def resume_sent(self) -> None:
        self._sent_gate.set()

    def set_lease_seconds(self, seconds: int) -> None:
        if not 1 <= seconds <= 300:
            raise ValueError("通知发送租约期限无效")
        with self._lock:
            self._lease_seconds = seconds

    def pause_reconciliation(self) -> None:
        self._reconcile_gate.clear()

    def resume_reconciliation(self) -> None:
        self._reconcile_gate.set()

    def attach(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        scope: SessionScope,
    ) -> tuple[str, UUID]:
        if authenticated.transport != "SESSION" or authenticated.session_digest is None:
            raise IdentityFailure(403, "NOTIFICATION_SESSION_REQUIRED", "工作台通知需要当前会话")
        if (
            context.action != "notification.read"
            or context.executor_id != authenticated.principal_id
        ):
            raise PermissionError("通知连接与当前主体不一致")
        digest = authenticated.session_digest
        connection_id = uuid4()
        with self.notifications.engine.begin() as connection:
            self.notifications.recipients.lock(connection, context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                raise IdentityFailure(403, "NOTIFICATION_SCOPE_DENIED", "通知连接需要当前会话范围")
            self.notifications.require_current(connection, context)
            with self._lock:
                current = self._connections.get(digest)
                if current is not None and (current[2].scope_id, current[2].scope_version) == (
                    scope.scope_id, scope.scope_version,
                ):
                    raise IdentityFailure(409, "NOTIFICATION_STREAM_EXISTS", "当前会话已有通知连接")
                self._connections[digest] = (authenticated, context, scope, connection_id)
        return digest, connection_id

    def detach(self, digest: str, connection_id: UUID | None = None) -> None:
        with self._lock:
            current = self._connections.get(digest)
            if current is not None and (connection_id is None or current[3] == connection_id):
                self._connections.pop(digest)

    def connections(
        self,
    ) -> tuple[tuple[AuthenticatedIdentity, TrustedExecutionContext, SessionScope, UUID], ...]:
        with self._lock:
            return tuple(self._connections.values())

    def _audit_delivery(
        self, connection: Connection, context: TrustedExecutionContext, notification_id: UUID,
        attempt_id: UUID, version: int, outcome: Outcome, event_type: str,
    ) -> None:
        now = datetime.now(UTC)
        service = self.notifications
        policy = service.retention.current(context)
        if (
            (policy.environment_id, policy.organization_id)
            != (context.environment_id, context.organization_id)
            or not policy.valid_from <= now < policy.valid_until or not policy.source_ref.strip()
        ):
            raise PermissionError("当前范围缺少有效审计保留政策")
        audit_id = uuid4()
        service.audit.append(connection, context, AuditEventDraft(
            event_id=audit_id, resource_id=notification_id, event_type=event_type,
            run_id=None, step_id=None, trace_id=None, span_id=None, parent_span_id=None,
            occurred_at=now, object_ref="personal.notification_message/" + str(notification_id),
            object_version=str(version), outcome=outcome,
            evidence_refs=[EvidenceRef(root=policy.source_ref),
                           EvidenceRef(root="urn:senly:notification-attempt:" + str(attempt_id))],
            retention_policy_id=policy.retention_policy_id, correction_of=None,
            correction_reason=None, integrity_state=IntegrityState.Complete,
        ))
        service.append_event(
            connection, context, notification_id, attempt_id, event_type, now, audit_id
        )

    def _settings_current(
        self, connection: Connection, context: TrustedExecutionContext, notification_id: UUID
    ) -> bool:
        return bool(connection.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM personal.notification_message m "
            "JOIN personal.notification_settings s ON s.environment_id=m.environment_id "
            "AND s.organization_id=m.organization_id AND s.settings_id=m.settings_id "
            "AND s.owner_id=m.receiver_id AND s.current_revision=m.settings_revision "
            "JOIN personal.notification_settings_revision revision "
            "ON revision.environment_id=s.environment_id "
            "AND revision.organization_id=s.organization_id "
            "AND revision.settings_id=s.settings_id AND revision.revision=s.current_revision "
            "JOIN personal.notification_policy allowed ON allowed.environment_id=s.environment_id "
            "AND allowed.organization_id=s.organization_id "
            "AND allowed.policy_id=(revision.definition->>'allowed_event_policy_ref')::uuid "
            "AND allowed.kind='ALLOWED_EVENT' "
            "WHERE m.environment_id=:environment AND m.organization_id=:organization "
            "AND m.notification_id=:notification AND m.receiver_id=:receiver "
            "AND s.dispatch_state='Enabled' "
            "AND jsonb_exists(revision.definition->'enabled_event_types',m.event_type) "
            "AND jsonb_exists(revision.definition->'channels',m.channel) "
            "AND (revision.definition->'enabled_event_types') <@ "
            "(allowed.definition->'allowed_event_types') "
            "AND NOT EXISTS (SELECT 1 FROM (VALUES "
            "('ALLOWED_EVENT','allowed_event_policy_ref'),('OVERDUE','overdue_policy_ref'),"
            "('HANDOFF','handoff_policy_ref'),('CHANNEL_EXCEPTION','channel_exception_policy_ref')"
            ") refs(kind,field) WHERE NOT EXISTS (SELECT 1 FROM personal.notification_policy p "
            "WHERE p.environment_id=s.environment_id AND p.organization_id=s.organization_id "
            "AND p.policy_id=(revision.definition->>refs.field)::uuid AND p.kind=refs.kind "
            "AND p.environment_mode='SIMULATED' AND p.revoked_at IS NULL "
            "AND p.valid_from<=statement_timestamp() AND p.valid_until>statement_timestamp() "
            "AND (refs.kind<>'HANDOFF' OR m.source_kind<>'CASE' "
            "OR p.definition->>'enabled'='true'))))"
        ), {"environment": context.environment_id, "organization": context.organization_id,
            "notification": notification_id, "receiver": context.executor_id}))

    def _require_settings(
        self, connection: Connection, context: TrustedExecutionContext, notification_id: UUID
    ) -> None:
        service = self.notifications
        settings = connection.execute(select(
            service.settings, service.revisions.c.definition, service.messages.c.source_kind
        ).join(
            service.revisions,
            (service.settings.c.environment_id == service.revisions.c.environment_id)
            & (service.settings.c.organization_id == service.revisions.c.organization_id)
            & (service.settings.c.settings_id == service.revisions.c.settings_id)
            & (service.settings.c.current_revision == service.revisions.c.revision),
        ).join(
            service.messages,
            (service.messages.c.environment_id == service.settings.c.environment_id)
            & (service.messages.c.organization_id == service.settings.c.organization_id)
            & (service.messages.c.settings_id == service.settings.c.settings_id)
            & (service.messages.c.settings_revision == service.settings.c.current_revision),
        ).where(
            service.settings.c.environment_id == context.environment_id,
            service.settings.c.organization_id == context.organization_id,
            service.settings.c.owner_id == context.executor_id,
            service.settings.c.dispatch_state == "Enabled",
            service.messages.c.notification_id == notification_id,
            service.messages.c.receiver_id == context.executor_id,
        ).with_for_update(read=True, of=service.settings)).mappings().one_or_none()
        if settings is None:
            raise PermissionError("通知发送需要当前有效的原设置版本")
        definition = NotificationSettingsDefinition.model_validate(settings["definition"])
        verified = service.policies.verify(connection, context, definition)
        if settings["source_kind"] == "CASE" and not verified.handoff.enabled:
            raise PermissionError("当前交接通知政策未启用")

    def _session_current(
        self, connection: Connection, authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext, scope: SessionScope,
    ) -> bool:
        if (authenticated.transport != "SESSION" or authenticated.session_digest is None
            or authenticated.expires_at <= datetime.now(UTC)):
            return False
        if (
            (scope.environment_id, scope.organization_id, scope.purpose, scope.policy_version)
            != (
                context.environment_id, context.organization_id,
                context.purpose, context.policy_version,
            )
        ):
            return False
        mapped = connection.scalar(text(
            "SELECT identity.lock_external_identity(:environment,:issuer,:subject)"
        ), {"environment": context.environment_id, "issuer": authenticated.issuer,
            "subject": authenticated.subject})
        if not mapped:
            return False
        locked = connection.scalar(text(
            "SELECT identity.lock_session(:environment,:session)"
        ), {"environment": context.environment_id, "session": authenticated.session_digest})
        if not locked:
            return False
        return bool(connection.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM identity.session session "
            "JOIN identity.principal principal ON principal.environment_id=session.environment_id "
            "AND principal.principal_id=session.principal_id "
            "JOIN identity.external_identity external "
            "ON external.environment_id=principal.environment_id "
            "AND external.principal_id=principal.principal_id AND external.issuer=:issuer "
            "AND external.external_subject=:subject "
            "JOIN identity.membership membership "
            "ON membership.environment_id=principal.environment_id "
            "AND membership.principal_id=principal.principal_id "
            "AND membership.organization_id=:organization "
            "JOIN identity.session_scope selected "
            "ON selected.environment_id=session.environment_id "
            "AND selected.session_digest=session.session_digest "
            "AND selected.principal_id=session.principal_id "
            "AND selected.organization_id=membership.organization_id "
            "AND selected.membership_id=membership.membership_id "
            "AND selected.position_id=membership.position_id "
            "JOIN identity.resource_grant grant_record "
            "ON grant_record.environment_id=principal.environment_id "
            "AND grant_record.principal_id=principal.principal_id "
            "AND grant_record.organization_id=:organization "
            "WHERE session.environment_id=:environment AND session.session_digest=:session "
            "AND session.principal_id=:principal AND session.revoked_at IS NULL "
            "AND session.expires_at>statement_timestamp() "
            "AND principal.enabled AND external.enabled "
            "AND principal.status='Active' AND principal.kind='EMPLOYEE' "
            "AND :client=ANY(principal.allowed_client_ids) "
            "AND :issued_at>=principal.tokens_valid_after "
            "AND principal.policy_version=:policy_version "
            "AND principal.authentication_version=session.authentication_version "
            "AND selected.scope_id=:scope_id AND selected.scope_version=:scope_version "
            "AND session.scope_version=selected.scope_version "
            "AND selected.policy_version=principal.policy_version AND selected.purpose=:purpose "
            "AND selected.selected_at<=statement_timestamp() "
            "AND selected.expires_at>statement_timestamp() "
            "AND membership.valid_from<=statement_timestamp() "
            "AND (membership.valid_until IS NULL OR membership.valid_until>statement_timestamp()) "
            "AND grant_record.resource_id=:organization "
            "AND grant_record.action='notification.read' "
            "AND grant_record.purpose=:purpose AND grant_record.revoked_at IS NULL "
            "AND grant_record.valid_from<=statement_timestamp() "
            "AND grant_record.valid_until>statement_timestamp())"
        ), {"environment": context.environment_id, "organization": context.organization_id,
            "session": authenticated.session_digest, "principal": context.executor_id,
            "policy_version": int(context.policy_version), "purpose": context.purpose,
            "issuer": authenticated.issuer, "subject": authenticated.subject,
            "client": authenticated.client_id, "issued_at": authenticated.issued_at,
            "scope_id": scope.scope_id, "scope_version": int(scope.scope_version)}))

    def recover_expired(
        self, sender: AuthenticatedIdentity, context: TrustedExecutionContext
    ) -> int:
        if context.action != "notification.deliver":
            raise PermissionError("当前身份没有通知发送权限")
        if not self._reconcile_gate.is_set():
            return 0
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, context, context.executor_id)
            self.sender_revalidate(connection, context, sender)
            rows = connection.execute(text(
                "SELECT a.attempt_id,a.notification_id,a.delivery_run_id,a.delivery_step_id,"
                "a.delivery_job_id,j.fence FROM personal.notification_delivery_attempt a "
                "JOIN runtime.job j ON j.environment_id=a.environment_id "
                "AND j.organization_id=a.organization_id AND j.run_id=a.delivery_run_id "
                "AND j.step_id=a.delivery_step_id AND j.job_id=a.delivery_job_id "
                "JOIN runtime.run r ON r.environment_id=j.environment_id "
                "AND r.organization_id=j.organization_id AND r.run_id=j.run_id "
                "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                "AND a.status='Sending' AND r.executor_id=:executor AND j.status='Leased' "
                "AND j.lease_until<=statement_timestamp() ORDER BY j.run_id,j.job_id"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "executor": context.executor_id}).mappings().all()
            count = 0
            for row in rows:
                scope = RunScope(
                    context.environment_id, context.organization_id, row["delivery_run_id"]
                )
                self.runs.stream.locked_run(connection, scope)
                job = connection.execute(text(
                    "SELECT fence,status,lease_until FROM runtime.job "
                    "WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run AND job_id=:job FOR UPDATE"
                ), {"environment": context.environment_id, "organization": context.organization_id,
                    "run": row["delivery_run_id"], "job": row["delivery_job_id"]}).mappings().one()
                if (job["fence"] != row["fence"] or job["status"] != "Leased"
                    or job["lease_until"] > datetime.now(UTC)):
                    continue
                changed = connection.execute(update(self.attempts).where(
                    self.attempts.c.environment_id == context.environment_id,
                    self.attempts.c.organization_id == context.organization_id,
                    self.attempts.c.attempt_id == row["attempt_id"],
                    self.attempts.c.status == "Sending",
                ).values(status="Unknown").returning(self.attempts.c.attempt_id)).scalar_one_or_none()
                if changed is not None:
                    version = connection.execute(update(service.messages).where(
                        service.messages.c.environment_id == context.environment_id,
                        service.messages.c.organization_id == context.organization_id,
                        service.messages.c.notification_id == row["notification_id"],
                        service.messages.c.delivery_status.in_(("Pending", "Deferred")),
                    ).values(delivery_status="Unknown", updated_at=datetime.now(UTC),
                             version=service.messages.c.version + 1)
                        .returning(service.messages.c.version)).scalar_one()
                    self._audit_delivery(
                        connection, context, row["notification_id"], row["attempt_id"],
                        version, Outcome.Unknown, "notification.send_unknown",
                    )
                    with self._lock:
                        self._assigned.pop(row["attempt_id"], None)
                        self._leases.pop(row["attempt_id"], None)
                    count += 1
            return count

    def claim_ready(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        sender: AuthenticatedIdentity, sender_context: TrustedExecutionContext,
        scope: SessionScope, connection_id: UUID,
    ) -> UUID | None:
        if authenticated.transport != "SESSION" or authenticated.session_digest is None:
            raise PermissionError("通知发送需要当前员工会话")
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, sender_context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                self.detach(authenticated.session_digest, connection_id)
                return None
            service.require_current(connection, context)
            self.sender_revalidate(connection, sender_context, sender)
            row = connection.execute(text(
                "SELECT a.attempt_id,a.notification_id,a.delivery_run_id,"
                "a.delivery_job_id,m.source_kind,"
                "m.source_run_id,m.source_resource_id "
                "FROM personal.notification_delivery_attempt a "
                "JOIN personal.notification_message m "
                "USING(environment_id,organization_id,notification_id,receiver_id,channel) "
                "JOIN runtime.job j ON j.environment_id=a.environment_id "
                "AND j.organization_id=a.organization_id AND j.run_id=a.delivery_run_id "
                "AND j.step_id=a.delivery_step_id AND j.job_id=a.delivery_job_id "
                "JOIN runtime.run r ON r.environment_id=j.environment_id "
                "AND r.organization_id=j.organization_id AND r.run_id=j.run_id "
                "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                "AND a.receiver_id=:receiver AND a.recipient_session_digest=:session "
                "AND a.recipient_scope_id=:scope_id AND a.recipient_scope_version=:scope_version "
                "AND a.status='Sending' AND j.status='Ready' AND j.fence=0 "
                "AND r.executor_id=:executor AND NOT EXISTS ("
                "SELECT 1 FROM (VALUES (:receiver),(:executor)) actors(principal_id) "
                "WHERE NOT EXISTS (SELECT 1 FROM identity.resource_grant g "
                "WHERE g.environment_id=a.environment_id AND g.organization_id=a.organization_id "
                "AND g.principal_id=actors.principal_id AND g.purpose=:purpose "
                "AND g.resource_id=COALESCE(m.source_run_id,m.source_resource_id) "
                "AND g.action=CASE WHEN m.source_kind IN ('RUN','WAIT') "
                "THEN 'run.read' ELSE 'case.read' END "
                "AND g.revoked_at IS NULL AND g.valid_from<=statement_timestamp() "
                "AND g.valid_until>statement_timestamp())) "
                "ORDER BY a.started_at,a.attempt_id LIMIT 1"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "receiver": context.executor_id, "session": authenticated.session_digest,
                "executor": sender_context.executor_id,
                "purpose": context.purpose, "scope_id": scope.scope_id,
                "scope_version": int(scope.scope_version)}).mappings().one_or_none()
            if row is None:
                return None
            if not self._settings_current(connection, context, row["notification_id"]):
                return None
            self._require_settings(connection, context, row["notification_id"])
            service.source_revalidate(connection, context, row)
            self.sender_source_revalidate(connection, sender_context, dict(row), sender)
        run_scope = RunScope(
            context.environment_id, context.organization_id, row["delivery_run_id"]
        )
        with self._lock:
            lease_seconds = self._lease_seconds
        lease = self.runs.claim_step(run_scope, QUEUE, uuid4(), lease_seconds)
        if lease is None:
            return None
        if lease.job_id != row["delivery_job_id"]:
            raise ValueError("工作台发送租约与原作业不一致")
        attempt_id = row["attempt_id"]
        with self._lock:
            self._sent[attempt_id] = Event()
            self._assigned[attempt_id] = (authenticated.session_digest, connection_id)
            self._leases[attempt_id] = (lease, sender, sender_context)
            current = self._connections.get(authenticated.session_digest)
            connected = current is not None and current[3] == connection_id
        if not connected:
            self.abandon(authenticated, context, connection_id)
            return None
        return attempt_id

    def settle_confirmations(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        sender: AuthenticatedIdentity, sender_context: TrustedExecutionContext,
        scope: SessionScope, connection_id: UUID,
    ) -> int:
        if not self._reconcile_gate.is_set():
            return 0
        if authenticated.session_digest is None:
            raise PermissionError("通知确认恢复需要原员工会话")
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, sender_context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                self.detach(authenticated.session_digest, connection_id)
                return 0
            service.require_current(connection, context)
            self.sender_revalidate(connection, sender_context, sender)
            ack_context = self.ack_authorize(connection, authenticated, context)
            if ack_context is None:
                return 0
            rows = connection.execute(text(
                "SELECT confirmation.confirmation_id,confirmation.notification_id "
                "FROM personal.notification_delivery_confirmation confirmation "
                "JOIN personal.notification_delivery_attempt attempt "
                "USING(environment_id,organization_id,attempt_id,notification_id,"
                "receiver_id,channel) "
                "JOIN personal.notification_message m "
                "USING(environment_id,organization_id,notification_id,receiver_id,channel) "
                "WHERE confirmation.environment_id=:environment "
                "AND confirmation.organization_id=:organization "
                "AND confirmation.receiver_id=:receiver "
                "AND confirmation.recipient_session_digest=:session "
                "AND confirmation.recipient_scope_id=:scope_id "
                "AND confirmation.recipient_scope_version=:scope_version "
                "AND attempt.status IN ('Sent','Unknown') "
                "AND EXISTS (SELECT 1 FROM identity.resource_grant g "
                "WHERE g.environment_id=m.environment_id AND g.organization_id=m.organization_id "
                "AND g.principal_id=:receiver AND g.purpose=:purpose "
                "AND g.resource_id=COALESCE(m.source_run_id,m.source_resource_id) "
                "AND g.action=CASE WHEN m.source_kind IN ('RUN','WAIT') "
                "THEN 'run.read' ELSE 'case.read' END AND g.revoked_at IS NULL "
                "AND g.valid_from<=statement_timestamp() AND g.valid_until>statement_timestamp()) "
                "AND NOT EXISTS (SELECT 1 FROM personal.notification_delivery_receipt receipt "
                "WHERE receipt.environment_id=confirmation.environment_id "
                "AND receipt.organization_id=confirmation.organization_id "
                "AND receipt.attempt_id=confirmation.attempt_id) "
                "ORDER BY confirmation.received_at,confirmation.confirmation_id"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "receiver": context.executor_id, "session": authenticated.session_digest,
                "purpose": context.purpose, "scope_id": scope.scope_id,
                "scope_version": int(scope.scope_version)}).mappings().all()
            for row in rows:
                self._confirm_receipt(
                    authenticated, ack_context, row["notification_id"], row["confirmation_id"],
                    scope=scope, connection=connection,
                )
            return len(rows)

    def settle_saved_confirmations(
        self, sender: AuthenticatedIdentity, sender_context: TrustedExecutionContext,
        resume_session: Callable[
            [str, SessionScope], tuple[AuthenticatedIdentity, TrustedExecutionContext]
        ],
        bind: Callable[[AuthenticatedIdentity, Callable[[], Any]], Any],
    ) -> int:
        if not self._reconcile_gate.is_set():
            return 0
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, sender_context, sender_context.executor_id)
            self.sender_revalidate(connection, sender_context, sender)
            rows = connection.execute(text(
                "SELECT c.confirmation_id,c.notification_id,c.receiver_id,"
                "c.recipient_session_digest,c.recipient_scope_id,c.recipient_scope_version "
                "FROM personal.notification_delivery_confirmation c "
                "JOIN personal.notification_delivery_attempt a "
                "USING(environment_id,organization_id,attempt_id,notification_id,"
                "receiver_id,channel) "
                "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                "AND c.recipient_scope_id IS NOT NULL AND a.status IN ('Sent','Unknown') "
                "AND NOT EXISTS (SELECT 1 FROM personal.notification_delivery_receipt r "
                "WHERE r.environment_id=c.environment_id AND r.organization_id=c.organization_id "
                "AND r.attempt_id=c.attempt_id) ORDER BY c.received_at,c.confirmation_id"
            ), {"environment": sender_context.environment_id,
                "organization": sender_context.organization_id}).mappings().all()
        completed = 0
        for row in rows:
            with service.engine.begin() as connection:
                service.recipients.lock(connection, sender_context, row["receiver_id"])
                self.sender_revalidate(connection, sender_context, sender)
                session_identity = connection.execute(text(
                    "SELECT issuer,subject FROM identity.session WHERE environment_id=:environment "
                    "AND session_digest=:session AND principal_id=:receiver"
                ), {"environment": sender_context.environment_id,
                    "session": row["recipient_session_digest"],
                    "receiver": row["receiver_id"]}).mappings().one_or_none()
                if session_identity is None:
                    continue
                mapped = connection.scalar(text(
                    "SELECT identity.lock_external_identity(:environment,:issuer,:subject)"
                ), {"environment": sender_context.environment_id,
                    "issuer": session_identity["issuer"], "subject": session_identity["subject"]})
                locked = connection.scalar(
                    text("SELECT identity.lock_session(:environment,:session)"), {
                        "environment": sender_context.environment_id,
                        "session": row["recipient_session_digest"],
                    }
                )
                if not mapped or not locked:
                    continue
                current = connection.execute(text(
                    "SELECT selected.scope_id,selected.scope_version,selected.environment_id,"
                    "selected.organization_id,selected.membership_id,selected.position_id,"
                    "selected.purpose,selected.policy_version,"
                    "selected.selected_at,selected.expires_at,"
                    "m.source_kind,m.source_run_id,m.source_resource_id "
                    "FROM identity.session session JOIN identity.principal principal "
                    "ON principal.environment_id=session.environment_id "
                    "AND principal.principal_id=session.principal_id "
                    "JOIN identity.external_identity external "
                    "ON external.environment_id=session.environment_id "
                    "AND external.principal_id=session.principal_id "
                    "AND external.issuer=session.issuer "
                    "AND external.external_subject=session.subject "
                    "JOIN identity.session_scope selected "
                    "ON selected.environment_id=session.environment_id "
                    "AND selected.session_digest=session.session_digest "
                    "AND selected.principal_id=session.principal_id "
                    "JOIN identity.membership membership "
                    "ON membership.environment_id=selected.environment_id "
                    "AND membership.principal_id=selected.principal_id "
                    "AND membership.organization_id=selected.organization_id "
                    "AND membership.membership_id=selected.membership_id "
                    "AND membership.position_id=selected.position_id "
                    "JOIN personal.notification_message m "
                    "ON m.environment_id=selected.environment_id "
                    "AND m.organization_id=selected.organization_id "
                    "AND m.receiver_id=selected.principal_id "
                    "WHERE session.environment_id=:environment AND session.session_digest=:session "
                    "AND session.principal_id=:receiver AND session.revoked_at IS NULL "
                    "AND session.expires_at>statement_timestamp() AND principal.enabled "
                    "AND principal.kind='EMPLOYEE' AND principal.status='Active' "
                    "AND external.enabled "
                    "AND session.authentication_version=principal.authentication_version "
                    "AND session.created_at>=principal.tokens_valid_after "
                    "AND session.client_id=ANY(principal.allowed_client_ids) "
                    "AND selected.scope_id=:scope_id AND selected.scope_version=:scope_version "
                    "AND session.scope_version=selected.scope_version "
                    "AND selected.policy_version=principal.policy_version "
                    "AND selected.organization_id=:organization AND selected.purpose=:purpose "
                    "AND selected.selected_at<=statement_timestamp() "
                    "AND selected.expires_at>statement_timestamp() "
                    "AND membership.valid_from<=statement_timestamp() "
                    "AND (membership.valid_until IS NULL "
                    "OR membership.valid_until>statement_timestamp()) "
                    "AND m.notification_id=:notification "
                    "AND NOT EXISTS (SELECT 1 FROM (VALUES ('notification.read'),"
                    "('notification.acknowledge')) actions(action) WHERE NOT EXISTS ("
                    "SELECT 1 FROM identity.resource_grant g "
                    "WHERE g.environment_id=session.environment_id "
                    "AND g.organization_id=selected.organization_id "
                    "AND g.principal_id=session.principal_id "
                    "AND g.resource_id=selected.organization_id AND g.action=actions.action "
                    "AND g.purpose=selected.purpose AND g.revoked_at IS NULL "
                    "AND g.valid_from<=statement_timestamp() "
                    "AND g.valid_until>statement_timestamp())) "
                    "AND NOT EXISTS (SELECT 1 FROM "
                    "(VALUES (:receiver),(:sender)) actors(principal_id) "
                    "WHERE NOT EXISTS (SELECT 1 FROM identity.resource_grant g "
                    "WHERE g.environment_id=m.environment_id "
                    "AND g.organization_id=m.organization_id "
                    "AND g.principal_id=actors.principal_id AND g.purpose=selected.purpose "
                    "AND g.resource_id=COALESCE(m.source_run_id,m.source_resource_id) "
                    "AND g.action=CASE WHEN m.source_kind IN ('RUN','WAIT') "
                    "THEN 'run.read' ELSE 'case.read' END AND g.revoked_at IS NULL "
                    "AND g.valid_from<=statement_timestamp() "
                    "AND g.valid_until>statement_timestamp()))"
                ), {"environment": sender_context.environment_id,
                    "organization": sender_context.organization_id,
                    "purpose": sender_context.purpose,
                    "session": row["recipient_session_digest"], "receiver": row["receiver_id"],
                    "sender": sender_context.executor_id, "scope_id": row["recipient_scope_id"],
                    "scope_version": row["recipient_scope_version"],
                    "notification": row["notification_id"]}).mappings().one_or_none()
                if current is None:
                    continue
                scope = SessionScope.model_validate({
                    key: (str(current[key]) if key in {"scope_version", "policy_version"}
                          else current[key])
                    for key in SessionScope.model_fields
                })
                authenticated, context = resume_session(row["recipient_session_digest"], scope)
                if not self._session_current(connection, authenticated, context, scope):
                    continue
                ack_context = self.ack_authorize(connection, authenticated, context)
                if ack_context is None:
                    continue
                current_ack: TrustedExecutionContext = ack_context
                self.sender_source_revalidate(connection, sender_context, dict(current), sender)
                bind(authenticated, lambda actor=authenticated, authority=current_ack,
                     notification=row["notification_id"], confirmation=row["confirmation_id"],
                     selected=scope: self._confirm_receipt(
                    actor, authority, notification, confirmation,
                    scope=selected, connection=connection,
                ))
                completed += 1
        return completed

    def create_pending(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        sender: AuthenticatedIdentity, sender_context: TrustedExecutionContext,
        scope: SessionScope, connection_id: UUID,
    ) -> UUID | None:
        digest = authenticated.session_digest
        if authenticated.transport != "SESSION" or digest is None:
            raise PermissionError("通知发送需要当前员工会话")
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, sender_context, authenticated.principal_id)
            if not self._session_current(connection, authenticated, context, scope):
                self.detach(digest, connection_id)
                return None
            service.require_current(connection, context)
            self.sender_revalidate(connection, sender_context, sender)
            messages = connection.execute(select(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.receiver_id == context.executor_id,
                service.messages.c.channel == "WORKBENCH",
                service.messages.c.dispatch_state == "Enabled",
                or_(
                    service.messages.c.delivery_status == "Pending",
                    and_(service.messages.c.delivery_status == "Deferred",
                         service.messages.c.send_after.is_not(None),
                         service.messages.c.send_after <= func.statement_timestamp()),
                ),
                exists(select(service.grants.c.grant_id).where(
                    service.grants.c.environment_id == context.environment_id,
                    service.grants.c.organization_id == context.organization_id,
                    service.grants.c.principal_id == context.executor_id,
                    service.grants.c.resource_id == case(
                        (service.messages.c.source_kind.in_(("RUN", "WAIT")),
                         service.messages.c.source_run_id),
                        else_=service.messages.c.source_resource_id,
                    ),
                    service.grants.c.action == case(
                        (service.messages.c.source_kind.in_(("RUN", "WAIT")), "run.read"),
                        else_="case.read",
                    ),
                    service.grants.c.purpose == context.purpose,
                    service.grants.c.revoked_at.is_(None),
                    service.grants.c.valid_from <= func.statement_timestamp(),
                    service.grants.c.valid_until > func.statement_timestamp(),
                )),
                exists(select(service.grants.c.grant_id).where(
                    service.grants.c.environment_id == sender_context.environment_id,
                    service.grants.c.organization_id == sender_context.organization_id,
                    service.grants.c.principal_id == sender_context.executor_id,
                    service.grants.c.resource_id == case(
                        (service.messages.c.source_kind.in_(("RUN", "WAIT")),
                         service.messages.c.source_run_id),
                        else_=service.messages.c.source_resource_id,
                    ),
                    service.grants.c.action == case(
                        (service.messages.c.source_kind.in_(("RUN", "WAIT")), "run.read"),
                        else_="case.read",
                    ),
                    service.grants.c.purpose == sender_context.purpose,
                    service.grants.c.revoked_at.is_(None),
                    service.grants.c.valid_from <= func.statement_timestamp(),
                    service.grants.c.valid_until > func.statement_timestamp(),
                )),
                ~exists(select(self.attempts.c.attempt_id).where(
                    self.attempts.c.environment_id == service.messages.c.environment_id,
                    self.attempts.c.organization_id == service.messages.c.organization_id,
                    self.attempts.c.notification_id == service.messages.c.notification_id,
                    self.attempts.c.status.in_(("Sending", "Sent", "Unknown", "Delivered")),
                )),
            ).order_by(service.messages.c.created_at, service.messages.c.notification_id)
                .with_for_update(skip_locked=True)).mappings().all()
            message = next(
                (item for item in messages
                 if self._settings_current(connection, context, item["notification_id"])),
                None,
            )
            if message is None:
                return None
            service.source_revalidate(connection, context, message)
            self.sender_source_revalidate(connection, sender_context, dict(message), sender)
            self._require_settings(connection, context, message["notification_id"])
            attempt_id, request_id = uuid4(), uuid4()
            delivery_input = NotificationDeliveryInput(
                notification_id=message["notification_id"],
                attempt_id=attempt_id, channel="WORKBENCH"
            )
            request = CreateRunRequest(
                application_id=self.application_id, manifest_id=self.manifest_id,
                input=RunInput3(
                    text="", resource_ids=[], variables=delivery_input.model_dump(mode="json"),
                ),
                purpose=sender_context.purpose,
                deadline_at=datetime.now(UTC) + timedelta(minutes=15),
            )
            run, job_id = self.runs.create_scheduled_in_transaction(
                connection, sender_context, request, "delivery:" + str(attempt_id), QUEUE, NODE
            )
            step_id = connection.scalar(text(
                "SELECT step_id FROM runtime.job WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run AND job_id=:job"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "run": run.run_id, "job": job_id})
            if step_id is None:
                raise LookupError("工作台发送缺少原步骤")
            connection.execute(insert(self.attempts).values(
                environment_id=context.environment_id, organization_id=context.organization_id,
                attempt_id=attempt_id, notification_id=message["notification_id"],
                receiver_id=context.executor_id, recipient_session_digest=digest,
                channel="WORKBENCH", status="Sending", started_at=datetime.now(UTC),
                finished_at=None, source_request_ref=str(request_id), error=null(),
                delivery_run_id=run.run_id, delivery_step_id=step_id, delivery_job_id=job_id,
                recipient_scope_id=scope.scope_id,
                recipient_scope_version=int(scope.scope_version),
            ))
        run_scope = RunScope(context.environment_id, context.organization_id, run.run_id)
        with self._lock:
            lease_seconds = self._lease_seconds
        lease = self.runs.claim_step(run_scope, QUEUE, uuid4(), lease_seconds)
        if lease is None or lease.job_id != job_id:
            raise LookupError("工作台发送作业没有取得原租约")
        with self._lock:
            self._sent[attempt_id] = Event()
            self._assigned[attempt_id] = (digest, connection_id)
            self._leases[attempt_id] = (lease, sender, sender_context)
            current = self._connections.get(digest)
            connected = current is not None and current[3] == connection_id
        if not connected:
            self.abandon(authenticated, context, connection_id)
            return None
        return attempt_id

    def events(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        scope: SessionScope, connection_id: UUID,
    ) -> list[NotificationDeliveryEvent] | None:
        service = self.notifications
        if authenticated.session_digest is None:
            raise PermissionError("通知连接需要当前会话")
        with self._lock:
            current = self._connections.get(authenticated.session_digest)
            if current is None or current[3] != connection_id:
                return None
            leased = {
                attempt: self._leases[attempt]
                for attempt, owner in self._assigned.items()
                if owner == (authenticated.session_digest, connection_id)
                and attempt in self._leases
            }
        if not leased:
            with service.engine.begin() as connection:
                service.recipients.lock(connection, context, context.executor_id)
                if not self._session_current(connection, authenticated, context, scope):
                    return None
                service.require_current(connection, context)
            return []
        _, sender, sender_context = next(iter(leased.values()))
        with service.engine.begin() as connection:
            service.recipients.lock(connection, sender_context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                return None
            service.require_current(connection, context)
            self.sender_revalidate(connection, sender_context, sender)
            rows = connection.execute(select(self.attempts, service.messages).join(
                service.messages,
                (self.attempts.c.environment_id == service.messages.c.environment_id)
                & (self.attempts.c.organization_id == service.messages.c.organization_id)
                & (self.attempts.c.notification_id == service.messages.c.notification_id),
            ).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.receiver_id == context.executor_id,
                self.attempts.c.recipient_session_digest == authenticated.session_digest,
                self.attempts.c.recipient_scope_id == scope.scope_id,
                self.attempts.c.recipient_scope_version == int(scope.scope_version),
                self.attempts.c.status == "Sending",
            ).order_by(self.attempts.c.started_at, self.attempts.c.attempt_id)).mappings().all()
            events: list[NotificationDeliveryEvent] = []
            for row in rows:
                lease_entry = leased.get(row["attempt_id"])
                if lease_entry is None:
                    continue
                if not self._settings_current(connection, context, row["notification_id"]):
                    continue
                self._require_settings(connection, context, row["notification_id"])
                lease, current_sender, current_sender_context = lease_entry
                self.sender_revalidate(connection, current_sender_context, current_sender)
                self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
                service.source_revalidate(connection, context, row)
                self.sender_source_revalidate(
                    connection, current_sender_context, dict(row), current_sender
                )
                events.append(NotificationDeliveryEvent.model_validate({
                    "schema_version": "1.0.0", "environment_id": context.environment_id,
                    "organization_id": context.organization_id,
                    "notification_id": row["notification_id"], "receiver_id": context.executor_id,
                    "attempt_id": row["attempt_id"], "channel": "WORKBENCH",
                    "displayed_revision": "1", "source_request_ref": row["source_request_ref"],
                }))
            return events

    def mark_sent(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        attempt_id: UUID,
    ) -> None:
        service = self.notifications
        sent_at = datetime.now(UTC)
        with self._lock:
            lease, sender, sender_context = self._leases[attempt_id]
        if not self._sent_gate.wait(10):
            raise TimeoutError("工作台发送结果保存等待超时")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        with service.engine.begin() as connection:
            service.recipients.lock(connection, sender_context, context.executor_id)
            self.sender_revalidate(connection, sender_context, sender)
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            attempt = connection.execute(select(self.attempts).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.attempt_id == attempt_id,
                self.attempts.c.receiver_id == context.executor_id,
                self.attempts.c.recipient_session_digest == authenticated.session_digest,
            ).with_for_update()).mappings().one()
            message = connection.execute(select(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.notification_id == attempt["notification_id"],
                service.messages.c.receiver_id == context.executor_id,
            ).with_for_update()).mappings().one()
            if attempt["status"] == "Sending":
                now = sent_at
                connection.execute(update(self.attempts).where(
                    self.attempts.c.environment_id == context.environment_id,
                    self.attempts.c.organization_id == context.organization_id,
                    self.attempts.c.attempt_id == attempt_id,
                    self.attempts.c.status == "Sending",
                ).values(status="Sent"))
                version = connection.execute(update(service.messages).where(
                    service.messages.c.environment_id == context.environment_id,
                    service.messages.c.organization_id == context.organization_id,
                    service.messages.c.notification_id == attempt["notification_id"],
                    service.messages.c.delivery_status.in_(("Pending", "Deferred")),
                ).values(delivery_status="Sent", sent_at=now, updated_at=now,
                         version=service.messages.c.version + 1)
                    .returning(service.messages.c.version)).scalar_one()
                self._audit_delivery(
                    connection, sender_context, message["notification_id"], attempt_id,
                    version, Outcome.Succeeded, "notification.sent",
                )
                result = NotificationDeliveryResult.model_validate({
                    "schema_version": "1.0.0", "environment_id": context.environment_id,
                    "organization_id": context.organization_id, "run_id": lease.run_id,
                    "step_id": lease.step_id, "job_id": lease.job_id,
                    "notification_id": message["notification_id"],
                    "receiver_id": message["receiver_id"], "attempt_id": attempt_id,
                    "channel": "WORKBENCH", "status": "Sent", "sent_at": now, "error": None,
                })
                result_ref = uuid4()
                self.runs.results.save(
                    connection, scope, result_ref=result_ref, resource_type="step_output",
                    object_id=lease.step_id, version=1, schema_id=RESULT_REF,
                    schema_version="1.0.0",
                    content=result.model_dump(mode="json"),
                )
                self.runs.commit_step_in_transaction(
                    connection, lease, result_ref, lease.run_version
                )
        with self._lock:
            event = self._sent.get(attempt_id)
            if event is not None:
                event.set()
            self._assigned.pop(attempt_id, None)
            self._leases.pop(attempt_id, None)

    def abandon(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        connection_id: UUID,
    ) -> None:
        with self._lock:
            assigned = [attempt for attempt, owner in self._assigned.items()
                        if owner == (authenticated.session_digest, connection_id)]
        service = self.notifications
        with service.engine.begin() as connection:
            for attempt_id in assigned:
                with self._lock:
                    lease_entry = self._leases.get(attempt_id)
                if lease_entry is None:
                    continue
                lease, sender, sender_context = lease_entry
                service.recipients.lock(connection, sender_context, context.executor_id)
                self.sender_revalidate(connection, sender_context, sender)
                attempt = connection.execute(select(self.attempts).where(
                    self.attempts.c.environment_id == context.environment_id,
                    self.attempts.c.organization_id == context.organization_id,
                    self.attempts.c.attempt_id == attempt_id,
                    self.attempts.c.status == "Sending",
                )).mappings().one_or_none()
                if attempt is None:
                    continue
                self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
                attempt = connection.execute(select(self.attempts).where(
                    self.attempts.c.environment_id == context.environment_id,
                    self.attempts.c.organization_id == context.organization_id,
                    self.attempts.c.attempt_id == attempt_id,
                    self.attempts.c.status == "Sending",
                ).with_for_update()).mappings().one_or_none()
                if attempt is None:
                    continue
                connection.execute(select(service.messages).where(
                    service.messages.c.environment_id == context.environment_id,
                    service.messages.c.organization_id == context.organization_id,
                    service.messages.c.notification_id == attempt["notification_id"],
                    service.messages.c.receiver_id == context.executor_id,
                ).with_for_update()).mappings().one()
                now = datetime.now(UTC)
                connection.execute(update(self.attempts).where(
                    self.attempts.c.environment_id == context.environment_id,
                    self.attempts.c.organization_id == context.organization_id,
                    self.attempts.c.attempt_id == attempt_id,
                    self.attempts.c.status == "Sending",
                ).values(status="Unknown"))
                version = connection.execute(update(service.messages).where(
                    service.messages.c.environment_id == context.environment_id,
                    service.messages.c.organization_id == context.organization_id,
                    service.messages.c.notification_id == attempt["notification_id"],
                    service.messages.c.delivery_status.in_(("Pending", "Deferred")),
                ).values(delivery_status="Unknown", updated_at=now,
                         version=service.messages.c.version + 1)
                    .returning(service.messages.c.version)).scalar_one()
                self._audit_delivery(
                    connection, sender_context, attempt["notification_id"], attempt_id,
                    version, Outcome.Unknown, "notification.send_unknown",
                )
        with self._lock:
            for attempt_id in assigned:
                self._assigned.pop(attempt_id, None)

    def read_attempt(
        self, context: TrustedExecutionContext, notification_id: UUID, attempt_id: UUID
    ) -> NotificationDeliveryAttemptView:
        if (
            context.action != "notification.read_receipts"
            or context.resource_id != context.organization_id
        ):
            raise PermissionError("当前身份没有通知发送记录读取权限")
        service = self.notifications
        with service.engine.begin() as connection:
            service.require_current(connection, context)
            message = connection.execute(select(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.notification_id == notification_id,
                service.messages.c.receiver_id == context.executor_id,
            )).mappings().one_or_none()
            if message is None:
                raise IdentityFailure(404, "NOTIFICATION_UNAVAILABLE", "当前范围没有对应通知")
            service.source_revalidate(connection, context, message)
            row = connection.execute(select(self.attempts).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.notification_id == notification_id,
                self.attempts.c.receiver_id == context.executor_id,
                self.attempts.c.attempt_id == attempt_id,
            )).mappings().one_or_none()
            if row is None:
                raise IdentityFailure(
                    404, "NOTIFICATION_ATTEMPT_UNAVAILABLE", "当前范围没有对应发送记录"
                )
            return NotificationDeliveryAttemptView.model_validate({
                key: row[key] for key in NotificationDeliveryAttemptView.model_fields
            })

    def validate_cursor(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        attempt_id: UUID, scope: SessionScope,
    ) -> None:
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                raise IdentityFailure(403, "NOTIFICATION_SCOPE_DENIED", "当前会话范围不可用")
            service.require_current(connection, context)
            attempt = connection.execute(select(self.attempts).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.attempt_id == attempt_id,
                self.attempts.c.receiver_id == context.executor_id,
                self.attempts.c.recipient_session_digest == authenticated.session_digest,
                self.attempts.c.recipient_scope_id == scope.scope_id,
                self.attempts.c.recipient_scope_version == int(scope.scope_version),
            )).mappings().one_or_none()
            if attempt is None:
                raise IdentityFailure(
                    403, "NOTIFICATION_CURSOR_DENIED", "通知事件位置不属于当前会话"
                )
            message = connection.execute(select(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.notification_id == attempt["notification_id"],
                service.messages.c.receiver_id == context.executor_id,
            )).mappings().one()
            service.source_revalidate(connection, context, message)

    def acknowledge(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        notification_id: UUID, body: NotificationDeliveryAcknowledgeInput, key: str,
        received_at: datetime, scope: SessionScope,
    ) -> NotificationDeliveryReceipt:
        if (
            context.action != "notification.acknowledge"
            or context.resource_id != context.organization_id
        ):
            raise PermissionError("当前身份没有通知送达确认权限")
        if authenticated.transport != "SESSION" or authenticated.session_digest is None:
            raise IdentityFailure(403, "NOTIFICATION_SESSION_REQUIRED", "送达确认需要原接收会话")
        if not key.strip() or len(key) > 128:
            raise ValueError("送达确认请求标识无效")
        digest = parameter_digest({"notification_id": str(notification_id),
                                   "input": body.model_dump(mode="json")})
        service = self.notifications
        with service.engine.begin() as connection:
            service.recipients.lock(connection, context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                raise IdentityFailure(403, "NOTIFICATION_SCOPE_DENIED", "当前会话范围不可用")
            service.require_current(connection, context)
            attempt = connection.execute(select(self.attempts).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.attempt_id == body.attempt_id,
                self.attempts.c.notification_id == notification_id,
                self.attempts.c.receiver_id == context.executor_id,
                self.attempts.c.recipient_session_digest == authenticated.session_digest,
                self.attempts.c.recipient_scope_id == scope.scope_id,
                self.attempts.c.recipient_scope_version == int(scope.scope_version),
            ).with_for_update()).mappings().one_or_none()
            if attempt is None:
                raise IdentityFailure(
                    404, "NOTIFICATION_ATTEMPT_UNAVAILABLE", "当前范围没有对应发送记录"
                )
            message = connection.execute(select(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.notification_id == notification_id,
                service.messages.c.receiver_id == context.executor_id,
            ).with_for_update()).mappings().one()
            service.source_revalidate(connection, context, message)
            if (body.displayed_revision != "1"
                or str(body.source_request_ref) != attempt["source_request_ref"]):
                raise IdentityFailure(
                    409, "NOTIFICATION_DELIVERY_CHANGED", "送达确认与原发送记录不一致"
                )
            if attempt["status"] not in {"Sending", "Sent", "Delivered", "Unknown"}:
                raise IdentityFailure(
                    409, "NOTIFICATION_DELIVERY_CHANGED", "原发送状态不允许接收确认"
                )
            prior = connection.execute(select(self.confirmations).where(
                self.confirmations.c.environment_id == context.environment_id,
                self.confirmations.c.organization_id == context.organization_id,
                self.confirmations.c.receiver_id == context.executor_id,
                self.confirmations.c.idempotency_key == key,
            )).mappings().one_or_none()
            if prior is not None:
                if prior["parameter_hash"] != digest or prior["attempt_id"] != body.attempt_id:
                    raise IdentityFailure(
                        409, "IDEMPOTENCY_CONFLICT", "送达确认请求标识对应不同内容"
                    )
                confirmation_id = prior["confirmation_id"]
            else:
                existing = connection.scalar(select(self.confirmations.c.confirmation_id).where(
                    self.confirmations.c.environment_id == context.environment_id,
                    self.confirmations.c.organization_id == context.organization_id,
                    self.confirmations.c.attempt_id == body.attempt_id,
                ))
                if existing is not None:
                    raise IdentityFailure(
                        409, "NOTIFICATION_DELIVERY_CONFIRMED", "原发送已有接收确认"
                    )
                confirmation_id = uuid4()
                connection.execute(insert(self.confirmations).values(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    confirmation_id=confirmation_id, notification_id=notification_id,
                    receiver_id=context.executor_id, attempt_id=body.attempt_id,
                    channel="WORKBENCH", recipient_session_digest=authenticated.session_digest,
                    recipient_scope_id=scope.scope_id,
                    recipient_scope_version=int(scope.scope_version),
                    source_request_ref=str(body.source_request_ref), displayed_revision=1,
                    idempotency_key=key, parameter_hash=digest, received_at=received_at,
                ))
            status = attempt["status"]
        if status == "Sending":
            with self._lock:
                sent = self._sent.get(body.attempt_id)
            if sent is None or not sent.wait(5):
                raise IdentityFailure(409, "NOTIFICATION_SEND_UNKNOWN", "原发送结果尚未取得")
        return self._confirm_receipt(
            authenticated, context, notification_id, confirmation_id, scope=scope
        )

    def _confirm_receipt(
        self, authenticated: AuthenticatedIdentity, context: TrustedExecutionContext,
        notification_id: UUID, confirmation_id: UUID, *, scope: SessionScope,
        connection: Connection | None = None,
    ) -> NotificationDeliveryReceipt:
        service = self.notifications
        if connection is not None and (
            connection.engine is not service.engine or not connection.in_transaction()
        ):
            raise ValueError("通知确认需要所属服务的当前事务")
        manager = service.engine.begin() if connection is None else nullcontext(connection)
        with manager as connection:
            service.recipients.lock(connection, context, context.executor_id)
            if not self._session_current(connection, authenticated, context, scope):
                raise IdentityFailure(403, "NOTIFICATION_SCOPE_DENIED", "当前会话范围不可用")
            service.require_current(connection, context)
            confirmation = connection.execute(select(self.confirmations).where(
                self.confirmations.c.environment_id == context.environment_id,
                self.confirmations.c.organization_id == context.organization_id,
                self.confirmations.c.confirmation_id == confirmation_id,
                self.confirmations.c.notification_id == notification_id,
                self.confirmations.c.receiver_id == context.executor_id,
                self.confirmations.c.recipient_session_digest == authenticated.session_digest,
                self.confirmations.c.recipient_scope_id == scope.scope_id,
                self.confirmations.c.recipient_scope_version == int(scope.scope_version),
            )).mappings().one()
            attempt = connection.execute(select(self.attempts).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.attempt_id == confirmation["attempt_id"],
            ).with_for_update()).mappings().one()
            message = connection.execute(select(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.notification_id == notification_id,
                service.messages.c.receiver_id == context.executor_id,
            ).with_for_update()).mappings().one()
            service.source_revalidate(connection, context, message)
            existing = connection.execute(select(service.delivery_receipts).where(
                service.delivery_receipts.c.environment_id == context.environment_id,
                service.delivery_receipts.c.organization_id == context.organization_id,
                service.delivery_receipts.c.attempt_id == attempt["attempt_id"],
            )).mappings().one_or_none()
            if existing is not None:
                return NotificationDeliveryReceipt.model_validate(
                    {**dict(existing), "kind": "DELIVERY"}
                )
            if attempt["status"] not in {"Sent", "Unknown"}:
                raise IdentityFailure(409, "NOTIFICATION_SEND_UNKNOWN", "原发送结果尚未取得")
            if attempt["status"] == "Sent" and message["sent_at"] is None:
                raise ValueError("原发送完成记录缺少发送时点")
            now = datetime.now(UTC)
            policy = service.retention.current(context)
            if (
                (policy.environment_id, policy.organization_id)
                != (context.environment_id, context.organization_id)
                or not policy.valid_from <= now < policy.valid_until
                or not policy.source_ref.strip()
            ):
                raise PermissionError("当前范围缺少有效审计保留政策")
            receipt_id, audit_id = uuid4(), uuid4()
            receipt = {
                "environment_id": context.environment_id,
                "organization_id": context.organization_id,
                "receipt_id": receipt_id, "notification_id": notification_id,
                "receiver_id": context.executor_id, "attempt_id": attempt["attempt_id"],
                "channel": "WORKBENCH", "status": "Delivered", "started_at": attempt["started_at"],
                "finished_at": confirmation["received_at"],
                "source_receipt_ref": "urn:senly:notification-confirmation:" + str(confirmation_id),
                "evidence_refs": ["urn:senly:notification-confirmation:" + str(confirmation_id)],
                "error": None,
            }
            connection.execute(
                insert(service.delivery_receipts).values(**{**receipt, "error": null()})
            )
            connection.execute(update(self.attempts).where(
                self.attempts.c.environment_id == context.environment_id,
                self.attempts.c.organization_id == context.organization_id,
                self.attempts.c.attempt_id == attempt["attempt_id"],
                self.attempts.c.status.in_(("Sent", "Unknown")),
            ).values(status="Delivered", finished_at=confirmation["received_at"]))
            connection.execute(update(service.messages).where(
                service.messages.c.environment_id == context.environment_id,
                service.messages.c.organization_id == context.organization_id,
                service.messages.c.notification_id == notification_id,
                service.messages.c.delivery_status.in_(("Sent", "Unknown")),
            ).values(delivery_status="Delivered", receipt_ref=str(receipt_id),
                     delivered_at=confirmation["received_at"], updated_at=now,
                     version=service.messages.c.version + 1))
            service.audit.append(connection, context, AuditEventDraft(
                event_id=audit_id, resource_id=notification_id, event_type="notification.delivered",
                run_id=None, step_id=None, trace_id=None, span_id=None, parent_span_id=None,
                occurred_at=now, object_ref="personal.notification_message/" + str(notification_id),
                object_version=str(int(message["version"]) + 1), outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=policy.source_ref),
                               EvidenceRef(root=str(receipt["source_receipt_ref"]))],
                retention_policy_id=policy.retention_policy_id, correction_of=None,
                correction_reason=None, integrity_state=IntegrityState.Complete,
            ))
            service.append_event(
                connection, context, notification_id, attempt["attempt_id"],
                "notification.delivered", now, audit_id,
            )
            return NotificationDeliveryReceipt.model_validate({**receipt, "kind": "DELIVERY"})
