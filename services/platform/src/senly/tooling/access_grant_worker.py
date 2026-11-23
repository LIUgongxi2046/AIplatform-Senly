from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import insert, text
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import (
    AccessGrantVerificationRunInput,
    CapabilityRef,
    CapabilityVerificationCheck,
    CapabilityVerificationResult,
    GrantStatus,
    ResourceKind1,
    Status,
    VerificationState,
)
from senly.contracts.core_models import Kind
from senly.contracts.signing import parameter_digest
from senly.identity.errors import IdentityFailure
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope
from senly.tooling.access_grant_authority import SourceAccess
from senly.tooling.access_grant_verification import VERIFY_QUEUE, VERIFY_RESULT_SCHEMA
from senly.tooling.access_grants import AccessGrantService


class AccessGrantVerificationWorker:
    def __init__(self, grants: AccessGrantService) -> None:
        if grants.verification is None:
            raise ValueError("访问授权核查 Worker 需要当前发布的核查任务服务")
        self.grants = grants
        self.runs = grants.verification.runs
        self.application_id = grants.verification.application_id
        self.manifest_id = grants.verification.manifest_id

    def require_worker(self, connection: Connection, access: SourceAccess) -> None:
        record = self.grants.authority.require_current(connection, access, "verify")
        if record.principal.kind != Kind.SERVICE or access.identity.transport != "BEARER":
            raise IdentityFailure(403, "ACCESS_VERIFY_WORKER_REQUIRED", "核查需要当前受托服务身份")

    def run_once(self, access: SourceAccess, owner: UUID) -> bool:
        context = access.context
        with self.grants.engine.begin() as connection:
            self.grants.set_scope(connection, access)
            self.require_worker(connection, access)
            pending = connection.scalar(text(
                "SELECT r.run_id FROM tooling.access_grant_verification_request q "
                "JOIN runtime.run r ON (r.environment_id,r.organization_id,r.run_id)="
                "(q.runtime_environment_id,q.runtime_organization_id,q.run_id) "
                "JOIN runtime.job j ON "
                "(j.environment_id,j.organization_id,j.run_id,j.step_id,j.job_id)="
                "(q.runtime_environment_id,q.runtime_organization_id,q.run_id,q.step_id,q.job_id) "
                "WHERE r.environment_id=:environment AND r.organization_id=:organization "
                "AND r.application_id=:application AND r.manifest_id=:manifest "
                "AND r.status='Running' AND r.deadline_at>statement_timestamp() "
                "AND r.purpose=:purpose AND j.queue=:queue "
                "AND ((j.status='Ready' AND j.available_at<=statement_timestamp()) "
                "OR (j.status='Leased' AND j.lease_until<=statement_timestamp())) "
                "ORDER BY j.available_at,j.job_id LIMIT 1"
            ), {
                "environment": context.environment_id, "organization": context.organization_id,
                "application": self.application_id, "manifest": self.manifest_id,
                "purpose": context.purpose, "queue": VERIFY_QUEUE,
            })
        if pending is None:
            return False
        scope = RunScope(context.environment_id, context.organization_id, pending)
        lease = self.runs.claim_step(scope, VERIFY_QUEUE, owner, 60)
        if lease is None:
            return False
        with self.grants.engine.begin() as connection:
            self.grants.set_scope(connection, access)
            self.complete(connection, access, scope, lease)
        return True

    def complete(
        self, connection: Connection, access: SourceAccess, scope: RunScope, lease: JobLease
    ) -> None:
        grants = self.grants
        context = access.context
        if (scope.environment_id, scope.organization_id, scope.run_id) != (
            lease.environment_id, lease.organization_id, lease.run_id,
        ) or (scope.environment_id, scope.organization_id) != (
            context.environment_id, context.organization_id,
        ):
            raise PermissionError("当前核查身份、运行及租约范围不一致")
        self.require_worker(connection, access)
        self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
        run = self.runs.stream.locked_run(connection, scope)
        if (run["application_id"], run["manifest_id"], run["purpose"]) != (
            self.application_id, self.manifest_id, context.purpose,
        ):
            raise PermissionError("核查运行不属于当前发布及用途")
        binding = connection.execute(text(
            "SELECT grant_id,request_version,profile_ref,scope_ref,requested_by "
            "FROM tooling.access_grant_verification_request "
            "WHERE runtime_environment_id=:environment_id "
            "AND runtime_organization_id=:organization_id AND run_id=:run_id "
            "AND step_id=:step_id AND job_id=:job_id"
        ), {**scope.parameters(), "step_id": lease.step_id, "job_id": lease.job_id}).one()
        inputs = AccessGrantVerificationRunInput.model_validate(run["input"]["variables"])
        current = grants.store.read(
            connection, scope.environment_id, scope.organization_id, binding.grant_id, lock=True
        )
        if (
            current is None
            or int(inputs.grant_version) != binding.request_version
            or binding.request_version != int(inputs.verification.request_version) + 1
            or run["executor_id"] != binding.requested_by
            or current.grant_id != inputs.verification.grant_id
            or binding.profile_ref != inputs.verification.profile_ref
            or binding.scope_ref != inputs.verification.scope_ref
            or current.approved_scope_ref != binding.scope_ref
            or current.approved_expires_at != inputs.approved_expires_at
            or current.decision_ref != inputs.approval_ref
            or current.policy_version is None
            or current.policy_version.root != inputs.policy_version
            or parameter_digest(current.definition.model_dump(mode="json"))
            != inputs.definition_digest
        ):
            raise IdentityFailure(409, "ACCESS_VERIFY_APPROVAL_CHANGED", "原批准或核查申请已经变化")
        if (
            current.status == GrantStatus.Revoked
            and current.verification_state == VerificationState.NOT_RUN
            and current.verification_ref is None
            and int(current.version) == binding.request_version + 1
            and current.revocation_ref is not None
        ):
            revocation = connection.scalar(text(
                "SELECT event_id FROM governance.audit_event "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND event_id=:event_id AND object_ref=:object_ref "
                "AND object_version=:version AND event_type='access_grant.revoke'"
            ), {
                **scope.parameters(), "event_id": current.revocation_ref,
                "object_ref": f"access-grant:{current.grant_id}", "version": int(current.version),
            })
            if revocation is None:
                raise IdentityFailure(409, "ACCESS_VERIFY_REVOCATION_MISSING", "缺少原撤销依据")
            stopped_at = datetime.now(UTC)
            self.runs.reject_leased_run_in_transaction(connection, lease, lease.run_version)
            grants.append_audit(
                connection, access, current, "verification_stopped", stopped_at,
                grants.retention_policy(access, stopped_at), (f"audit:{revocation}",),
                run_id=scope.run_id, step_id=lease.step_id,
            )
            return
        if (
            current.status != GrantStatus.Approved
            or current.verification_state != VerificationState.Pending
            or current.verification_ref is not None
            or current.version != inputs.grant_version
        ):
            raise IdentityFailure(409, "ACCESS_VERIFY_APPROVAL_CHANGED", "当前授权不能继续核查")
        sources = grants.authority.revalidate(
            connection, access, "verify", current.definition, current.requested_by
        )
        profile = grants.authority.read_verification_profile(
            connection, access, current.definition, inputs.verification.profile_ref
        )
        if (
            context.executor_id in {
                current.requested_by, current.decided_by, binding.requested_by,
                sources.consumer_principal_id,
            }
            or not sources.target.available
            or sources.policy.role.policy_version != inputs.policy_version
            or profile.revision.revision != inputs.profile_version
            or profile.content.checksum != inputs.profile_digest
        ):
            raise IdentityFailure(409, "ACCESS_VERIFY_SOURCE_CHANGED", "核查来源或独立服务资格无效")
        checked_at = datetime.now(UTC)
        if checked_at >= inputs.approved_expires_at:
            raise IdentityFailure(409, "ACCESS_VERIFY_APPROVAL_CHANGED", "原批准有效期已经结束")
        verification_ref, source_check_ref = uuid4(), uuid4()
        connection.execute(insert(grants.store.verification).values(
            environment_id=str(scope.environment_id), organization_id=str(scope.organization_id),
            grant_id=current.grant_id, verification_ref=verification_ref,
            request_version=binding.request_version, source_check_ref=source_check_ref,
            profile_ref=binding.profile_ref, profile_version=int(inputs.profile_version),
            profile_digest=inputs.profile_digest, source_identity_id=context.executor_id,
            source_kind=sources.target.resource_kind.value,
            source_resource_id=sources.target.resource_id,
            source_resource_version=int(sources.target.revision), scope_ref=binding.scope_ref,
            definition_digest=inputs.definition_digest,
            approved_policy_version=int(inputs.policy_version),
            approved_expires_at=inputs.approved_expires_at, verified_at=checked_at,
            expires_at=inputs.approved_expires_at,
        ))
        verified = current.model_copy(update={
            "version": str(int(current.version) + 1), "updated_at": checked_at,
            "verification_state": VerificationState.Passed, "verification_ref": verification_ref,
        })
        grants.store.append(
            connection, verified, context.executor_id, "verification_recorded", str(lease.job_id),
            inputs.definition_digest, checked_at, current.version,
        )
        evidence = (
            f"asset-revision:{binding.profile_ref}", f"access-grant-decision:{inputs.approval_ref}",
            f"asset-revision:{sources.policy.permission_set_revision}",
            f"asset-revision:{sources.policy.separation.policy_ref}",
            f"asset-revision:{sources.quota.asset_revision_id}",
            f"service-identity:{current.definition.consumer.consumer_id}",
        )
        grants.append_audit(
            connection, access, verified, "verification_recorded", checked_at,
            grants.retention_policy(access, checked_at), evidence, event_id=source_check_ref,
            run_id=scope.run_id, step_id=lease.step_id,
        )
        result = CapabilityVerificationResult(
            environment_id=scope.environment_id, organization_id=scope.organization_id,
            verification_id=verification_ref, resource_kind=ResourceKind1.ACCESS_GRANT,
            resource_id=current.grant_id, revision=current.version, profile_ref=binding.profile_ref,
            run_id=scope.run_id, call_ids=[], status=VerificationState.Passed,
            checks=[CapabilityVerificationCheck(
                check_id="current-access-authority", required=True, status=Status.Passed,
                checked_at=checked_at,
                evidence_refs=[CapabilityRef(root=f"audit:{source_check_ref}")],
                reason_ref=None, error=None,
            )], result_ref=str(verification_ref), error=None,
        )
        self.runs.results.save(
            connection, scope, result_ref=verification_ref, resource_type="step_output",
            object_id=lease.step_id, version=1, schema_id=VERIFY_RESULT_SCHEMA,
            schema_version="1.0.0", content=result.model_dump(mode="json"),
        )
        self.runs.commit_step_in_transaction(connection, lease, verification_ref, lease.run_version)
