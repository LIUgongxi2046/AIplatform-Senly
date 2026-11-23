from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.core_models import Kind
from senly.contracts.data_models import (
    ActionDefinition,
    DataCheckResult,
    DataCheckState,
    DataErrorModel,
    DataRef,
    DataValidationResult,
    DataValidationState,
    RecoveryAction,
    RuleValidationWorkInput,
)
from senly.contracts.signing import parameter_digest
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope, set_scope

from .action_dependencies import current_action_dependencies
from .rule_validation import QUEUE, RESULT_SCHEMA, RuleValidationScheduler
from .service import OntologyService

VERIFY_ACTION = "business_rule.verify"


class RuleValidationWorker:
    def __init__(
        self, scheduler: RuleValidationScheduler, ontology: OntologyService,
        identity: IdentityService,
    ) -> None:
        self.scheduler = scheduler
        self.runs = scheduler.runs
        self.ontology = ontology
        self.identity = identity

    def _require_worker(
        self, connection: Connection, context: TrustedExecutionContext,
        authenticated: AuthenticatedIdentity,
    ) -> None:
        record = self.identity.read_current(authenticated)
        if (
            authenticated.transport != "BEARER" or record.principal.kind != Kind.SERVICE
            or record.principal.principal_id != context.executor_id
            or context.resource_id != context.organization_id or context.action != VERIFY_ACTION
        ):
            raise IdentityFailure(403, "RULE_VALIDATION_WORKER_REQUIRED", "规则核验需要服务身份")
        current = self.scheduler.assets.authorize(
            connection, context, context.organization_id, VERIFY_ACTION
        )
        if current.model_copy(update={"checked_at": context.checked_at}) != context:
            raise IdentityFailure(409, "RULE_VALIDATION_WORKER_CHANGED", "当前核验授权已变化")

    def run_once(
        self, context: TrustedExecutionContext, authenticated: AuthenticatedIdentity, owner: UUID
    ) -> bool:
        with self.runs.engine.begin() as connection:
            set_scope(connection, RunScope(
                context.environment_id, context.organization_id, UUID(int=0)
            ))
            self._require_worker(connection, context, authenticated)
            if self._expire_one(connection, context):
                return True
            pending = connection.scalar(text("""
                SELECT r.run_id FROM ontology.rule_validation_request q
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                WHERE r.environment_id=:env AND r.organization_id=:org
                  AND r.application_id=:app AND r.manifest_id=:manifest AND r.purpose=:purpose
                  AND r.status='Running' AND r.deadline_at>statement_timestamp() AND j.queue=:queue
                  AND ((j.status='Ready' AND j.available_at<=statement_timestamp())
                       OR (j.status='Leased' AND j.lease_until<=statement_timestamp()))
                ORDER BY j.available_at,j.job_id LIMIT 1
            """), {"env": context.environment_id, "org": context.organization_id,
                   "app": self.scheduler.application_id, "manifest": self.scheduler.manifest_id,
                   "purpose": context.purpose, "queue": QUEUE})
        if pending is None:
            return False
        scope = RunScope(context.environment_id, context.organization_id, pending)
        lease = self.runs.claim_step(scope, QUEUE, owner, 60)
        if lease is None:
            return False
        with self.runs.engine.begin() as connection:
            self.complete(connection, context, authenticated, lease)
        return True

    def _expire_one(self, connection: Connection, context: TrustedExecutionContext) -> bool:
        pending = connection.execute(text("""
            SELECT q.rule_id, q.revision, r.run_id, r.version, q.step_id
            FROM ontology.rule_validation_request q
            JOIN runtime.run r USING(environment_id,organization_id,run_id)
            JOIN ontology.rule_definition d
              ON d.environment_id=q.environment_id::text
             AND d.organization_id=q.organization_id::text
             AND d.rule_id=q.rule_id::text AND d.version=q.revision
            WHERE r.environment_id=:env AND r.organization_id=:org
              AND r.application_id=:app AND r.manifest_id=:manifest AND r.purpose=:purpose
              AND r.status IN ('Running','Expired') AND r.deadline_at<=statement_timestamp()
              AND d.status='Validating'
              AND NOT EXISTS (
                SELECT 1 FROM ontology.rule_validation_request later
                JOIN runtime.run newer USING(environment_id,organization_id,run_id)
                WHERE later.environment_id=q.environment_id
                  AND later.organization_id=q.organization_id
                  AND later.rule_id=q.rule_id AND later.revision=q.revision
                  AND (newer.created_at,newer.run_id)>(r.created_at,r.run_id)
              )
            ORDER BY r.deadline_at,r.run_id FOR UPDATE OF r SKIP LOCKED LIMIT 1
        """), {
            "env": context.environment_id, "org": context.organization_id,
            "app": self.scheduler.application_id, "manifest": self.scheduler.manifest_id,
            "purpose": context.purpose,
        }).one_or_none()
        if pending is None:
            return False
        scope = RunScope(context.environment_id, context.organization_id, pending.run_id)
        expired = self.runs.expire_in_transaction(connection, scope, pending.version)
        if expired.execution_state.value != "Expired":
            raise ValueError("当前规则核验的原运行未进入到期状态")
        connection.execute(text("""
            UPDATE ontology.rule_definition
            SET status='Failed',validation_state='FAILED',updated_at=statement_timestamp()
            WHERE environment_id=CAST(:environment_id AS text)
              AND organization_id=CAST(:organization_id AS text)
              AND rule_id=:rule AND version=:revision AND status='Validating'
            RETURNING rule_id
        """), {
            **scope.parameters(), "rule": str(pending.rule_id), "revision": pending.revision,
        }).scalar_one()
        self.ontology.audit_validation_expiry(
            connection, context, pending.rule_id, pending.revision, scope.run_id, pending.step_id,
        )
        return True

    def complete(
        self, connection: Connection, context: TrustedExecutionContext,
        authenticated: AuthenticatedIdentity, lease: JobLease,
    ) -> None:
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        if (scope.environment_id, scope.organization_id) != (
            context.environment_id, context.organization_id,
        ):
            raise PermissionError("规则验证任务与执行身份范围不一致")
        set_scope(connection, scope)
        self._require_worker(connection, context, authenticated)
        self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
        run = self.runs.stream.locked_run(connection, scope)
        if (run["application_id"], run["manifest_id"], run["purpose"]) != (
            self.scheduler.application_id, self.scheduler.manifest_id, context.purpose,
        ) or context.executor_id in {run["executor_id"], run["initiator_id"]}:
            raise PermissionError("规则验证需要当前发布范围内的独立执行身份")
        request = connection.execute(text("""
            SELECT operation_id,rule_id,revision,result FROM ontology.rule_validation_request
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND run_id=:run_id AND step_id=:step AND job_id=:job
        """), {**scope.parameters(), "step": lease.step_id, "job": lease.job_id}).one()
        work = RuleValidationWorkInput.model_validate(run["input"]["variables"])
        pending = DataValidationResult.model_validate(request.result)
        if (work.rule_id, int(work.request.revision), work.request.profile_id) != (
            request.rule_id, request.revision, pending.profile_id,
        ):
            raise ValueError("规则验证运行输入与原请求不一致")
        policy = self.scheduler.assets
        for ref, kind, revision, checksum in (
            (work.request.profile_id, "RULE_VALIDATION_PROFILE", work.profile_revision,
             work.profile_checksum),
            (work.request.sample_set_ref, "RULE_VALIDATION_SAMPLE_SET", work.sample_set_revision,
             work.sample_set_checksum),
        ):
            access = policy.authorize(connection, context, ref, "asset_revision.read")
            saved = policy.read_published_in_transaction(connection, access, ref, kind)
            if (saved.revision.revision, saved.content.checksum) != (revision, checksum):
                raise ValueError("已受理的规则验证资产内容发生变化")
        parameters = {"environment": str(scope.environment_id),
                      "organization": str(scope.organization_id), "rule": str(work.rule_id),
                      "revision": request.revision}
        definition = connection.scalar(text("""
            SELECT definition FROM ontology.rule_definition
            WHERE environment_id=:environment AND organization_id=:organization
              AND rule_id=:rule AND version=:revision AND status='Validating' FOR UPDATE
        """), parameters)
        if definition is None or parameter_digest(definition) != work.definition_sha256:
            raise ValueError("原规则修订已经变化")
        action = ActionDefinition.model_validate(definition)
        policy.authorize(connection, context, action.tool_binding.resource_id, "tool.read")
        policy.authorize(connection, context, action.source_id, "source_connection.read")
        checked_at = datetime.now(UTC)
        result_ref = uuid4()

        def error(code: str, message: str) -> DataErrorModel:
            return DataErrorModel(
                code=code, request_id=request.operation_id, message=message,
                recovery_action=RecoveryAction.READ_CURRENT, retryable=False, related_refs=[],
            )

        checks: list[DataCheckResult] = []
        for check in pending.checks:
            if check.check_key == "tool_binding":
                valid = current_action_dependencies(connection, parameters, action)
                checks.append(DataCheckResult(
                    check_key=check.check_key, required=True,
                    state=DataCheckState.Passed if valid else DataCheckState.Failed,
                    checked_at=checked_at,
                    evidence_refs=[DataRef(root=f"tool:{action.tool_binding.resource_id}:"
                                                f"{action.tool_binding.revision}")],
                    not_applicable_reason=None,
                    error=None if valid else error("RULE_TOOL_BINDING_CHANGED", "工具或来源失效"),
                ))
                continue
            code, message = {
                "source_state": ("RULE_SOURCE_EVIDENCE_UNAVAILABLE", "原样本状态证据不可读取"),
                "original_approval": ("RULE_APPROVAL_EVIDENCE_UNAVAILABLE", "原审批证据尚未接入"),
                "preconditions": ("RULE_PRECONDITION_UNAVAILABLE", "前置条件验证尚未接入"),
            }.get(check.check_key, ("RULE_CHECK_UNAVAILABLE", "当前验证检查尚未接入"))
            checks.append(check.model_copy(update={"error": error(code, message)}))
        result = pending.model_copy(update={
            "state": DataValidationState.Failed, "checks": checks, "validated_at": checked_at,
            "error": error("RULE_VALIDATION_EVIDENCE_INCOMPLETE", "业务验证缺少原始证据"),
        })
        self.runs.results.save(
            connection, scope, result_ref=result_ref, resource_type="step_output",
            object_id=lease.step_id, version=1, schema_id=RESULT_SCHEMA, schema_version="1.0.0",
            content=result.model_dump(mode="json"),
        )
        connection.execute(text("""
            INSERT INTO ontology.rule_validation_result
                (environment_id,organization_id,operation_id,run_id,step_id,result_ref)
            VALUES (:environment_id,:organization_id,:operation,:run_id,:step_id,:result_ref)
        """), {**scope.parameters(), "operation": request.operation_id,
               "step_id": lease.step_id, "result_ref": result_ref})
        connection.execute(text("""
            UPDATE ontology.rule_definition SET status='Failed',validation_state='FAILED',
                                                updated_at=:now
            WHERE environment_id=:environment AND organization_id=:organization
              AND rule_id=:rule AND version=:revision
        """), {**parameters, "now": checked_at})
        self.ontology.audit_validation_failure(
            connection, context, work.rule_id, request.revision, scope.run_id, lease.step_id,
            result_ref,
        )
        self.runs.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
