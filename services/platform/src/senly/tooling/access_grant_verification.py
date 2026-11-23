from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import (
    AccessGrantVerificationRunInput,
    AccessGrantView,
    GrantVerificationInput,
)
from senly.contracts.catalog_models import AssetRevisionContentView
from senly.contracts.models import Authority, BusinessState, CreateRunRequest, RunInput3
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import RunScope
from senly.runtime.service import RunService

VERIFY_QUEUE = "access-grant-verify"
VERIFY_INPUT_SCHEMA = "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantVerificationRunInput"
VERIFY_RESULT_SCHEMA = "urn:senly:lld:capabilities:1.0.0#/$defs/CapabilityVerificationResult"
VERIFY_COMPLETION = "urn:senly:access-grant:verification:completion"


class SimulatedAccessGrantVerificationManifest(SimulatedManifestProvider):
    def __init__(self, application_id: UUID, manifest_id: UUID) -> None:
        super().__init__({manifest_id: Admission(
            application_id=application_id,
            manifest_id=manifest_id,
            input_schema_ref=VERIFY_INPUT_SCHEMA,
            completion_rule_ref=VERIFY_COMPLETION,
            nodes=(NodeDefinition(VERIFY_QUEUE, queue=VERIFY_QUEUE),),
            business_state=BusinessState(
                authority=Authority.NOT_APPLICABLE, object_id=None, state=None, version=None,
                evidence_refs=[], not_applicable_reason="访问授权核查不产生业务交易",
            ),
        )})

    def admit(self, context: TrustedExecutionContext, request: CreateRunRequest) -> Admission:
        admission = self.admissions.get(request.manifest_id)
        if (
            admission is None
            or request.application_id != admission.application_id
            or context.resource_id != context.organization_id
            or context.action != "access_grant.verify"
            or context.purpose != request.purpose
            or request.input.resource_ids
            or request.input.source_event_id is not None
            or request.context_grant_id is not None
        ):
            raise PermissionError("当前发布与访问授权核查范围不一致")
        return admission

    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref != VERIFY_COMPLETION:
            return False
        return connection.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM tooling.access_grant_verification_request q "
            "JOIN tooling.access_grant_verification v USING "
            "(environment_id,organization_id,grant_id,request_version,profile_ref,scope_ref) "
            "JOIN runtime.step s ON (s.environment_id,s.organization_id,s.run_id,s.step_id)="
            "(q.runtime_environment_id,q.runtime_organization_id,q.run_id,q.step_id) "
            "JOIN runtime.result r ON (r.environment_id,r.organization_id,r.run_id,r.result_ref)="
            "(s.environment_id,s.organization_id,s.run_id,s.result_ref) "
            "WHERE s.environment_id=:environment_id AND s.organization_id=:organization_id "
            "AND s.run_id=:run_id AND s.status='Succeeded' AND r.object_id=s.step_id "
            "AND r.result_ref=v.verification_ref AND r.resource_type='step_output' "
            "AND r.schema_id=:schema_id AND r.content->>'status'='Passed')"
        ), {**scope.parameters(), "schema_id": VERIFY_RESULT_SCHEMA}) is True


@dataclass(frozen=True)
class AccessGrantVerificationScheduler:
    runs: RunService
    application_id: UUID
    manifest_id: UUID

    def schedule(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        grant: AccessGrantView,
        command: GrantVerificationInput,
        profile: AssetRevisionContentView,
        requested_at: datetime,
    ) -> tuple[UUID, UUID, UUID]:
        expiry = grant.approved_expires_at
        if expiry is None or grant.decision_ref is None or grant.policy_version is None:
            raise ValueError("访问授权核查需要有效的原批准记录")
        inputs = AccessGrantVerificationRunInput(
            verification=command,
            grant_version=grant.version,
            profile_version=profile.revision.revision,
            profile_digest=profile.content.checksum,
            definition_digest=parameter_digest(grant.definition.model_dump(mode="json")),
            policy_version=grant.policy_version.root,
            approval_ref=grant.decision_ref,
            approved_expires_at=expiry,
        )
        request = CreateRunRequest(
            application_id=self.application_id,
            manifest_id=self.manifest_id,
            input=RunInput3(text="", resource_ids=[], variables=inputs.model_dump(mode="json")),
            purpose=context.purpose,
            deadline_at=min(expiry, requested_at + timedelta(minutes=5)),
        )
        run, job_id = self.runs.create_scheduled_in_transaction(
            connection, context, request, f"access-grant-verify:{grant.grant_id}:{grant.version}",
            VERIFY_QUEUE, VERIFY_QUEUE,
        )
        step_id = connection.execute(
            text(
                "SELECT step_id FROM runtime.job WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run_id AND job_id=:job_id"
            ),
            {"environment": run.environment_id, "organization": run.organization_id,
             "run_id": run.run_id, "job_id": job_id},
        ).scalar_one()
        return run.run_id, step_id, job_id
