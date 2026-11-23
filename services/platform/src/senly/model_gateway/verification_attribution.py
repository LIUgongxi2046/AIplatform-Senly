from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.identity.models import TrustedExecutionContext
from senly.metering.models import HistoricalAttribution
from senly.model_gateway.verification_authority import VerificationAuthorityStore
from senly.runtime.queue import JobLease


class VerificationAttribution:
    def __init__(self, authorities: VerificationAuthorityStore) -> None:
        self.authorities = authorities

    def __call__(
        self, connection: Connection, context: TrustedExecutionContext, lease: JobLease
    ) -> HistoricalAttribution:
        if not connection.in_transaction():
            raise ValueError("模型验证费用归属读取需要当前事务")
        verification_id = connection.execute(
            text(
                "SELECT verification_id FROM model_gateway.verification_authority "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND run_id=:run AND step_id=:step AND job_id=:job"
            ),
            {
                "environment": lease.environment_id,
                "organization": lease.organization_id,
                "run": lease.run_id,
                "step": lease.step_id,
                "job": lease.job_id,
            },
        ).scalar_one()
        proof = self.authorities.read(connection, lease, verification_id)
        selected = proof.session_scope
        if (
            selected is None
            or proof.authenticated_identity.transport != "SESSION"
            or context.environment_id != proof.environment_id
            or context.organization_id != proof.organization_id
            or context.initiator_id != proof.principal_id
            or context.purpose != proof.purpose
        ):
            raise PermissionError("模型验证费用归属与原身份及范围不一致")
        original = proof.execution_context
        return HistoricalAttribution(
            organization_snapshot_ref=proof.verification_id,
            initiator_id=proof.principal_id,
            principal_kind="EMPLOYEE",
            membership_id=selected.membership_id,
            position_id=selected.position_id,
            department_id=original.department_id,
            responsible_employee_id=original.responsible_employee_id,
            cost_center_id=original.cost_center_id,
            source_ref=proof.verification_id,
            source_version=proof.schema_version,
            captured_at=original.checked_at,
        )
