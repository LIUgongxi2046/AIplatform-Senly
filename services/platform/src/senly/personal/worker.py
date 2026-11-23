from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from senly.contracts.models import CreateRunRequest, RunInput3
from senly.contracts.personal_models import (
    NotificationConsumptionInput,
    NotificationConsumptionResult,
)
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.personal.manifest import NODE, QUEUE, RESULT_REF
from senly.personal.notifications import NotificationService
from senly.personal.sources import case_handoff_sources, runtime_wait_sources
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService


class NotificationWorker:
    def __init__(
        self, runs: RunService, notifications: NotificationService,
        application_id: UUID, manifest_id: UUID,
    ) -> None:
        if runs.engine is not notifications.engine:
            raise ValueError("通知消费与运行服务需要同一数据库连接")
        self.runs = runs
        self.notifications = notifications
        self.application_id = application_id
        self.manifest_id = manifest_id

    def discover(self, context: TrustedExecutionContext, limit: int = 100) -> int:
        if context.action != "notification.consume" or not 1 <= limit <= 1000:
            raise PermissionError("通知发现需要当前消费授权及有效数量")
        with self.runs.engine.begin() as connection:
            self.notifications.require_current(connection, context)
            candidates = connection.execute(text(
                "SELECT * FROM (SELECT 'WAIT' AS source_kind,o.event_id,"
                "w.wait_id AS source_resource_id,"
                "w.version AS source_version,(b.value->>'responsible_principal_id')::uuid "
                "AS receiver_id,e.run_id AS source_run_id,'HUMAN_REQUIRED' AS message_event "
                "FROM runtime.outbox o JOIN runtime.stream_event e "
                "ON e.environment_id=o.environment_id AND e.organization_id=o.organization_id "
                "AND e.event_id=o.payload_ref AND e.run_id=o.aggregate_id "
                "JOIN runtime.result r ON r.environment_id=e.environment_id "
                "AND r.organization_id=e.organization_id AND r.run_id=e.run_id "
                "AND r.result_ref=(e.event #>> '{data,result_ref}')::uuid "
                "CROSS JOIN LATERAL jsonb_array_elements(r.content->'blockers') b(value) "
                "JOIN runtime.wait w ON w.environment_id=e.environment_id "
                "AND w.organization_id=e.organization_id AND w.run_id=e.run_id "
                "AND w.wait_id=(b.value->>'wait_id')::uuid "
                "AND w.version=(b.value->>'version')::bigint "
                "WHERE o.environment_id=:environment AND o.organization_id=:organization "
                "AND o.event_type='step.waiting' AND e.expires_at>statement_timestamp() "
                "AND b.value->>'kind'='HUMAN' AND b.value->>'status'='Pending' "
                "AND b.value->>'responsible_principal_id' IS NOT NULL AND w.status='Pending' "
                "UNION ALL "
                "SELECT 'CASE',e.event_id,e.case_id,e.case_version,n.recipient_id,NULL::uuid,"
                "CASE e.event_type WHEN 'createHandoff' THEN 'HUMAN_REQUIRED' "
                "WHEN 'acceptHandoff' THEN 'HANDOFF_RECEIVED' ELSE 'HANDOFF_RETURNED' END "
                "FROM cases.business_event e JOIN cases.notification_outbox n "
                "USING(environment_id,organization_id,event_id,case_id) "
                "JOIN cases.handoff h USING(environment_id,organization_id,case_id,handoff_id) "
                "WHERE e.environment_id=:environment AND e.organization_id=:organization "
                "AND e.event_type IN ('createHandoff','acceptHandoff','returnHandoff') "
                "AND (e.event_type<>'createHandoff' OR "
                "(n.recipient_id=h.receiver_id AND h.status='AwaitingReceipt'))) candidate "
                "WHERE NOT EXISTS (SELECT 1 FROM personal.notification_consumption c "
                "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                "AND c.source_kind=candidate.source_kind AND c.event_id=candidate.event_id "
                "AND c.source_resource_id=candidate.source_resource_id "
                "AND c.source_version=candidate.source_version "
                "AND c.receiver_id=candidate.receiver_id) AND NOT EXISTS ("
                "SELECT 1 FROM personal.notification_message message "
                "WHERE message.environment_id=:environment "
                "AND message.organization_id=:organization "
                "AND message.source_kind=candidate.source_kind "
                "AND message.event_id=candidate.event_id "
                "AND message.source_resource_id=candidate.source_resource_id "
                "AND message.source_version=candidate.source_version "
                "AND message.receiver_id=candidate.receiver_id) AND EXISTS ("
                "SELECT 1 FROM identity.resource_grant g "
                "WHERE g.environment_id=:environment AND g.organization_id=:organization "
                "AND g.principal_id=:principal AND g.purpose=:purpose AND g.revoked_at IS NULL "
                "AND g.valid_from<=statement_timestamp() AND g.valid_until>statement_timestamp() "
                "AND g.resource_id=COALESCE(candidate.source_run_id,candidate.source_resource_id) "
                "AND g.action=CASE WHEN candidate.source_kind='WAIT' THEN 'run.read' "
                "ELSE 'case.read' END) AND EXISTS ("
                "SELECT 1 FROM identity.principal recipient "
                "JOIN identity.external_identity external "
                "ON external.environment_id=recipient.environment_id "
                "AND external.principal_id=recipient.principal_id "
                "AND external.issuer=recipient.issuer "
                "AND external.external_subject=recipient.subject "
                "JOIN identity.membership membership "
                "ON membership.environment_id=recipient.environment_id "
                "AND membership.principal_id=recipient.principal_id "
                "AND membership.organization_id=:organization "
                "JOIN identity.resource_grant grant_record "
                "ON grant_record.environment_id=recipient.environment_id "
                "AND grant_record.principal_id=recipient.principal_id "
                "AND grant_record.organization_id=:organization "
                "WHERE recipient.environment_id=:environment "
                "AND recipient.principal_id=candidate.receiver_id AND recipient.enabled "
                "AND recipient.status='Active' AND recipient.kind='EMPLOYEE' AND external.enabled "
                "AND membership.valid_from<=statement_timestamp() "
                "AND (membership.valid_until IS NULL "
                "OR membership.valid_until>statement_timestamp()) "
                "AND grant_record.resource_id=COALESCE("
                "candidate.source_run_id,candidate.source_resource_id) "
                "AND grant_record.action=CASE WHEN candidate.source_kind='WAIT' "
                "THEN 'run.read' ELSE 'case.read' END AND grant_record.purpose=:purpose "
                "AND grant_record.revoked_at IS NULL "
                "AND grant_record.valid_from<=statement_timestamp() "
                "AND grant_record.valid_until>statement_timestamp()) AND 1=("
                "SELECT count(*) FROM personal.notification_settings s "
                "JOIN personal.notification_settings_revision revision "
                "ON revision.environment_id=s.environment_id "
                "AND revision.organization_id=s.organization_id "
                "AND revision.settings_id=s.settings_id AND revision.revision=s.current_revision "
                "WHERE s.environment_id=:environment AND s.organization_id=:organization "
                "AND s.owner_id=candidate.receiver_id AND s.dispatch_state='Enabled' "
                "AND jsonb_exists(revision.definition->'enabled_event_types',"
                "candidate.message_event)) "
                "AND EXISTS (SELECT 1 FROM personal.notification_settings s "
                "JOIN personal.notification_settings_revision revision "
                "ON revision.environment_id=s.environment_id "
                "AND revision.organization_id=s.organization_id "
                "AND revision.settings_id=s.settings_id AND revision.revision=s.current_revision "
                "JOIN personal.notification_policy allowed "
                "ON allowed.environment_id=s.environment_id "
                "AND allowed.organization_id=s.organization_id "
                "AND allowed.policy_id=(revision.definition->>'allowed_event_policy_ref')::uuid "
                "AND allowed.kind='ALLOWED_EVENT' "
                "WHERE s.environment_id=:environment AND s.organization_id=:organization "
                "AND s.owner_id=candidate.receiver_id AND s.dispatch_state='Enabled' "
                "AND jsonb_exists(revision.definition->'enabled_event_types',"
                "candidate.message_event) "
                "AND (revision.definition->'enabled_event_types') "
                "<@ (allowed.definition->'allowed_event_types') "
                "AND NOT EXISTS (SELECT 1 FROM (VALUES "
                "('ALLOWED_EVENT','allowed_event_policy_ref'),('OVERDUE','overdue_policy_ref'),"
                "('HANDOFF','handoff_policy_ref'),('CHANNEL_EXCEPTION','channel_exception_policy_ref')"
                ") refs(kind,field) WHERE NOT EXISTS ("
                "SELECT 1 FROM personal.notification_policy p "
                "WHERE p.environment_id=s.environment_id AND p.organization_id=s.organization_id "
                "AND p.policy_id=(revision.definition->>refs.field)::uuid AND p.kind=refs.kind "
                "AND p.environment_mode='SIMULATED' AND p.revoked_at IS NULL "
                "AND p.valid_from<=statement_timestamp() AND p.valid_until>statement_timestamp() "
                "AND (refs.kind<>'HANDOFF' OR candidate.source_kind<>'CASE' "
                "OR p.definition->>'enabled'='true')))) "
                "ORDER BY event_id,source_resource_id,receiver_id LIMIT :limit"
            ), {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
                "purpose": context.purpose,
                "limit": limit,
            }).mappings().all()
        for candidate in candidates:
            self.schedule(context, NotificationConsumptionInput.model_validate({
                key: str(value) if key == "source_version" else value
                for key, value in candidate.items()
                if key not in {"source_run_id", "message_event"}
            }))
        return len(candidates)

    def schedule(
        self, context: TrustedExecutionContext, source: NotificationConsumptionInput
    ) -> tuple[UUID, UUID, UUID]:
        if context.action != "notification.consume":
            raise PermissionError("当前身份没有通知消费权限")
        if source.source_kind.value not in {"WAIT", "CASE"}:
            raise ValueError("当前通知来源没有已登记的消费规则")
        with self.runs.engine.begin() as connection:
            self.notifications.recipients.lock(connection, context, source.receiver_id)
            self.notifications.require_current(connection, context)
            candidates = (
                runtime_wait_sources(connection, context, source.event_id, source.receiver_id)
                if source.source_kind.value == "WAIT"
                else case_handoff_sources(connection, context, source.event_id)
            )
            matched = [
                item for item in candidates
                if item.kind == source.source_kind
                and item.resource_id == source.source_resource_id
                and item.resource_version == source.source_version
                and item.receiver_id == source.receiver_id
            ]
            if len(matched) != 1:
                raise ValueError("通知消费输入与原来源不一致")
            self.notifications.recipients.require(connection, context, matched[0])
            self.notifications.source_revalidate(connection, context, {
                "source_kind": matched[0].kind.value,
                "source_run_id": matched[0].run_id,
                "source_resource_id": matched[0].resource_id,
            })
            fields = source.model_dump(mode="json")
            key = parameter_digest(fields)
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                {"key": f"{context.environment_id}:{context.organization_id}:{key}"},
            )
            prior = connection.execute(text(
                "SELECT run_id,step_id,job_id FROM personal.notification_consumption "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND source_kind=:kind AND event_id=:event AND source_resource_id=:resource "
                "AND source_version=:version AND receiver_id=:receiver"
            ), {
                "environment": context.environment_id, "organization": context.organization_id,
                "kind": source.source_kind.value, "event": source.event_id,
                "resource": source.source_resource_id, "version": int(source.source_version),
                "receiver": source.receiver_id,
            }).one_or_none()
            if prior is not None:
                return prior.run_id, prior.step_id, prior.job_id
            request = CreateRunRequest(
                application_id=self.application_id, manifest_id=self.manifest_id,
                input=RunInput3(text="", resource_ids=[], variables=fields),
                purpose=context.purpose, deadline_at=datetime.now(UTC) + timedelta(minutes=15),
            )
            run, job_id = self.runs.create_scheduled_in_transaction(
                connection, context, request, "notification:" + key, QUEUE, NODE
            )
            step_id = connection.scalar(text(
                "SELECT step_id FROM runtime.job WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run AND job_id=:job"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "run": run.run_id, "job": job_id})
            if step_id is None:
                raise LookupError("通知消费缺少原步骤")
            connection.execute(text(
                "INSERT INTO personal.notification_consumption "
                "(environment_id,organization_id,event_id,receiver_id,source_resource_id,"
                "run_id,step_id,job_id,source_kind,source_version,state,error,created_at,"
                "updated_at) "
                "VALUES (:environment,:organization,:event,:receiver,:resource,:run,:step,:job,"
                ":kind,:version,'QUEUED',NULL,statement_timestamp(),statement_timestamp())"
            ), {
                "environment": context.environment_id, "organization": context.organization_id,
                "event": source.event_id,
                "receiver": source.receiver_id,
                "resource": source.source_resource_id, "run": run.run_id, "step": step_id,
                "job": job_id, "kind": source.source_kind.value,
                "version": int(source.source_version),
            })
            return run.run_id, step_id, job_id

    def run_once(self, context: TrustedExecutionContext, owner: UUID) -> bool:
        lease = self.claim_next(context, owner, 60)
        if lease is None:
            return False
        self.finish_claimed(context, lease)
        return True

    def claim_next(
        self, context: TrustedExecutionContext, owner: UUID, lease_seconds: int
    ) -> JobLease | None:
        if context.action != "notification.consume":
            raise PermissionError("当前身份没有通知消费权限")
        with self.runs.engine.begin() as connection:
            self.notifications.require_current(connection, context)
            pending = connection.execute(text(
                "SELECT c.* FROM personal.notification_consumption c JOIN runtime.job j "
                "USING(environment_id,organization_id,run_id,step_id,job_id) "
                "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                "AND r.executor_id=:executor AND c.state='QUEUED' "
                "AND j.status='Ready' AND j.fence=0 "
                "ORDER BY c.created_at,c.event_id LIMIT 1"
            ), {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "executor": context.executor_id,
            }).mappings().one_or_none()
        if pending is None:
            return None
        scope = RunScope(context.environment_id, context.organization_id, pending["run_id"])
        lease = self.runs.claim_step(scope, QUEUE, owner, lease_seconds)
        if lease is None:
            return None
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            self.notifications.require_current(connection, context)
            updated = connection.execute(text(
                "UPDATE personal.notification_consumption "
                "SET state='RUNNING',updated_at=statement_timestamp() "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND run_id=:run AND step_id=:step AND job_id=:job "
                "AND state='QUEUED' RETURNING event_id"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "run": lease.run_id, "step": lease.step_id, "job": lease.job_id}).scalar_one()
            if updated != pending["event_id"]:
                raise ValueError("通知消费任务与原事件不一致")
        return lease

    def finish_claimed(self, context: TrustedExecutionContext, lease: JobLease) -> None:
        if (context.environment_id, context.organization_id) != (
            lease.environment_id, lease.organization_id
        ):
            raise PermissionError("通知消费租约与当前范围不一致")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            row = connection.execute(text(
                "SELECT c.* FROM personal.notification_consumption c JOIN runtime.run r "
                "USING(environment_id,organization_id,run_id) "
                "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                "AND c.run_id=:run AND c.step_id=:step AND c.job_id=:job "
                "AND c.state='RUNNING' AND r.executor_id=:executor FOR UPDATE OF c"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "run": lease.run_id, "step": lease.step_id, "job": lease.job_id,
                "executor": context.executor_id}).mappings().one()
            message_ids = self.notifications.consume_event(
                context, "runtime" if row["source_kind"] == "WAIT" else "cases", row["event_id"],
                row["receiver_id"], source_resource_id=row["source_resource_id"],
                source_version=str(row["source_version"]), connection=connection,
            )
            result = NotificationConsumptionResult.model_validate({
                "schema_version": "1.0.0", "environment_id": context.environment_id,
                "organization_id": context.organization_id, "source_kind": row["source_kind"],
                "event_id": row["event_id"], "source_resource_id": row["source_resource_id"],
                "source_version": str(row["source_version"]), "receiver_id": row["receiver_id"],
                "run_id": lease.run_id, "step_id": lease.step_id, "job_id": lease.job_id,
                "state": "SUCCEEDED", "notification_ids": message_ids, "error": None,
            })
            result_ref = uuid4()
            self.runs.results.save(
                connection, scope, result_ref=result_ref, resource_type="step_output",
                object_id=lease.step_id, version=1, schema_id=RESULT_REF, schema_version="1.0.0",
                content=result.model_dump(mode="json"),
            )
            connection.execute(text(
                "UPDATE personal.notification_consumption SET state='SUCCEEDED',error=NULL,"
                "updated_at=statement_timestamp() WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run AND step_id=:step "
                "AND job_id=:job AND state='RUNNING'"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "run": lease.run_id, "step": lease.step_id, "job": lease.job_id})
            self.runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)

    def mark_expired_unknown(self, context: TrustedExecutionContext) -> int:
        if context.action != "notification.consume":
            raise PermissionError("当前身份没有通知消费权限")
        with self.runs.engine.begin() as connection:
            self.notifications.require_current(connection, context)
            expired = connection.execute(text(
                "SELECT c.run_id,c.step_id,c.job_id,j.fence "
                "FROM personal.notification_consumption c JOIN runtime.job j "
                "USING(environment_id,organization_id,run_id,step_id,job_id) "
                "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                "AND r.executor_id=:executor AND c.state='RUNNING' AND j.status='Leased' "
                "AND j.lease_until<=statement_timestamp() ORDER BY c.run_id,c.job_id"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "executor": context.executor_id})
            count = 0
            for row in expired.mappings():
                scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
                self.runs.stream.locked_run(connection, scope)
                connection.execute(text(
                    "SELECT job_id FROM runtime.job WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run AND job_id=:job FOR UPDATE"
                ), {"environment": context.environment_id, "organization": context.organization_id,
                    "run": row["run_id"], "job": row["job_id"]}).scalar_one()
                changed = connection.execute(text(
                    "UPDATE personal.notification_consumption SET state='UNKNOWN',"
                    "updated_at=statement_timestamp() "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND run_id=:run AND step_id=:step AND job_id=:job AND state='RUNNING' "
                    "AND EXISTS (SELECT 1 FROM runtime.job j WHERE j.environment_id=:environment "
                    "AND j.organization_id=:organization AND j.run_id=:run AND j.step_id=:step "
                    "AND j.job_id=:job AND j.fence=:fence AND j.status='Leased' "
                    "AND j.lease_until<=statement_timestamp()) RETURNING job_id"
                ), {
                    "environment": context.environment_id, "organization": context.organization_id,
                    "run": row["run_id"], "step": row["step_id"],
                    "job": row["job_id"], "fence": row["fence"],
                }).scalar_one_or_none()
                count += int(changed is not None)
            return count

    def read_original(
        self, context: TrustedExecutionContext, job_id: UUID
    ) -> tuple[str, NotificationConsumptionResult | None]:
        if context.action != "notification.consume":
            raise PermissionError("当前身份没有通知消费权限")
        with self.runs.engine.begin() as connection:
            connection.execute(text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ), {"environment": str(context.environment_id),
                "organization": str(context.organization_id)})
            row = connection.execute(text(
                "SELECT c.*,s.result_ref FROM personal.notification_consumption c "
                "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                "JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id) "
                "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                "AND c.job_id=:job AND r.executor_id=:executor"
            ), {"environment": context.environment_id, "organization": context.organization_id,
                "job": job_id, "executor": context.executor_id}).mappings().one_or_none()
            if row is None:
                raise LookupError("当前范围没有对应的原通知消费作业")
            self.notifications.recipients.lock(connection, context, row["receiver_id"])
            self.notifications.require_current(connection, context)
            candidates = (
                runtime_wait_sources(connection, context, row["event_id"], row["receiver_id"])
                if row["source_kind"] == "WAIT"
                else case_handoff_sources(connection, context, row["event_id"])
            )
            matches = [source for source in candidates
                       if source.resource_id == row["source_resource_id"]
                       and int(source.resource_version) == row["source_version"]
                       and source.receiver_id == row["receiver_id"]]
            if len(matches) != 1:
                raise LookupError("原通知消费来源当前不可读取")
            self.notifications.recipients.require(connection, context, matches[0])
            self.notifications.source_revalidate(connection, context, {
                "source_kind": matches[0].kind.value, "source_run_id": matches[0].run_id,
                "source_resource_id": matches[0].resource_id,
            })
            if row["result_ref"] is None:
                return str(row["state"]), None
            scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
            stored = self.runs.results.read(connection, scope, UUID(str(row["result_ref"])))
            if str(stored.schema_id) != RESULT_REF or stored.schema_version != "1.0.0":
                raise ValueError("原通知消费结果Schema不一致")
            result = NotificationConsumptionResult.model_validate(stored.content)
            if (
                (result.environment_id, result.organization_id, result.run_id, result.step_id,
                 result.job_id, result.event_id, result.receiver_id, result.source_resource_id,
                 result.source_version, result.source_kind.value)
                != (context.environment_id, context.organization_id, row["run_id"], row["step_id"],
                    job_id, row["event_id"], row["receiver_id"], row["source_resource_id"],
                    str(row["source_version"]), row["source_kind"])
            ):
                raise ValueError("原通知消费结果与作业范围不一致")
            return str(row["state"]), result
