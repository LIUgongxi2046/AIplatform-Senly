from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.agent.verification import ModelVerificationEvidence, verify_model_evidence
from senly.contracts.capability_models import CapabilityVerificationResult, ModelVerificationInput
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.models import TrustedExecutionContext
from senly.metering.models import HistoricalAttribution
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.cp01 import GatewayRequest, GatewayResult, ModelGateway
from senly.model_gateway.provider import ProviderReply
from senly.model_gateway.tokenizer import TextCapacityLimits, serialize_model_input
from senly.model_gateway.verification_assets import read_verification_assets
from senly.model_gateway.verification_authority import (
    VerificationAuthorityStore,
    VerificationAuthorization,
)
from senly.model_gateway.verification_guard import VerificationGuard
from senly.runtime.lifecycle import TERMINAL_STATES
from senly.runtime.queue import JobLease
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService

VERIFICATION_RESULT_SCHEMA = "urn:senly:lld:capabilities:1.0.0#/$defs/CapabilityVerificationResult"


class VerificationWorker:
    def __init__(
        self,
        gateway: ModelGateway,
        guard: VerificationGuard,
        results: ResultStore,
        runs: RunService,
    ) -> None:
        if gateway.verification_guard is not guard:
            raise ValueError("模型验证准备与发送需要同一授权守卫")
        self.gateway = gateway
        self.guard = guard
        self.results = results
        self.runs = runs

    def invoke(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        verification_id: UUID,
    ) -> None:
        result = self.gateway.invoke_verification(
            context, lease, request, verification,
            lambda connection: self.guard.prepare(
                connection, context, lease, request, verification, verification_id,
            ),
        )
        if result is None:
            return
        self._record(context, lease, request, verification, verification_id, result)

    def _record(
        self,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: GatewayRequest,
        verification: ModelVerificationInput,
        verification_id: UUID,
        result: GatewayResult,
    ) -> None:
        send_unknown = result.call.send_state.value == "SendUnknown"
        if result.call.response_ref is None and not send_unknown:
            raise ValueError("模型验证调用缺少原供应方回执")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        with self.gateway.engine.begin() as connection:
            self.gateway.registry.set_scope(connection, scope.environment_id, scope.organization_id)
            run = self.runs.stream.locked_run(connection, scope)
            if run["status"] in TERMINAL_STATES:
                return
            self.gateway.authorize(connection, context, request.selection.model_id, "model.verify")
            bound = self.gateway.bindings.bind_verification(connection, lease, request.selection)
            self.guard(connection, context, lease, request, verification, bound)
            previous = connection.execute(
                text(
                    "SELECT document,required_checks FROM model_gateway.verification "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND verification_id=:verification AND run_id=:run AND model_id=:model"
                ),
                {
                    "environment": scope.environment_id,
                    "organization": scope.organization_id,
                    "verification": verification_id,
                    "run": scope.run_id,
                    "model": request.selection.model_id,
                },
            ).one()
            pending = CapabilityVerificationResult.model_validate(previous.document)
            reply = None
            if result.call.response_ref is not None:
                response = connection.execute(
                    text(
                        "SELECT document FROM model_gateway.response "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND response_ref=:response AND call_id=:call"
                    ),
                    {
                        "environment": scope.environment_id,
                        "organization": scope.organization_id,
                        "response": UUID(result.call.response_ref),
                        "call": result.call.call_id,
                    },
                ).scalar_one()
                reply = ProviderReply.model_validate(response)
                if (reply.call_id, reply.model_version, reply.provider_request_id) != (
                    result.call.call_id, result.call.configuration.model_version,
                    result.call.provider_request_id,
                ):
                    raise ValueError("供应方回执与原模型调用不一致")
            required_checks = tuple(item.check_id for item in pending.checks if item.required)
            if frozenset(required_checks) != frozenset(previous.required_checks):
                raise ValueError("原模型验证的必需核查项目不一致")
            report = verify_model_evidence(
                ModelVerificationEvidence(
                    call_id=result.call.call_id,
                    verification_id=verification_id,
                    profile_ref=verification.profile_ref,
                    receipt_status=None if reply is None else reply.status,
                    receipt_evidence_ref=None if reply is None else reply.evidence_ref,
                    usage_state=result.call.usage_state,
                    actual_amount=(
                        None if result.call.actual_amount is None
                        else Decimal(result.call.actual_amount)
                    ),
                    required_check_ids=required_checks,
                ),
                deadline=min(lease.lease_until, run["deadline_at"]),
            )
            status = report.status
            error = None
            if status == "Failed":
                error = ErrorEnvelope(
                    code="MODEL_VERIFICATION_NOT_COMPLETED",
                    request_id=result.call.request_id,
                    message="供应方回执未完成模型验证",
                    recovery_action=RecoveryAction.READ_CURRENT,
                    retryable=False,
                    related_refs=[str(result.call.call_id)],
                )
            if status == "Unknown":
                error = ErrorEnvelope(
                    code=("MODEL_CALL_SEND_UNKNOWN" if send_unknown
                          else "MODEL_VERIFICATION_EVIDENCE_UNAVAILABLE"),
                    request_id=result.call.request_id,
                    message=("原模型请求回执未知" if send_unknown
                             else "原供应方回执尚缺必需核查证据"),
                    recovery_action=RecoveryAction.RECONCILE_ORIGINAL,
                    retryable=False,
                    related_refs=[str(result.call.call_id)],
                )
            error_document = None if error is None else error.model_dump(mode="json")
            result_ref = uuid4()
            checked_at = datetime.now(UTC).isoformat()
            completed = CapabilityVerificationResult.model_validate(
                {
                    **pending.model_dump(mode="json"),
                    "call_ids": [str(result.call.call_id)],
                    "status": status,
                    "result_ref": str(result_ref),
                    "error": error_document,
                    "checks": [
                        {
                            **check.model_dump(mode="json"),
                            "status": report.checks[check.check_id].status,
                            "checked_at": checked_at,
                            "evidence_refs": [str(report.checks[check.check_id].evidence_ref)],
                            "error": (
                                error_document
                                if report.checks[check.check_id].status in {"Failed", "Unknown"}
                                else None
                            ),
                        }
                        for check in pending.checks
                    ],
                }
            )
            self.results.save(
                connection,
                scope,
                result_ref=result_ref,
                resource_type="step_output",
                object_id=lease.step_id,
                version=1,
                schema_id=VERIFICATION_RESULT_SCHEMA,
                schema_version="1.0.0",
                content=completed.model_dump(mode="json"),
            )
            self.gateway.registry.record_verification(
                context, completed, frozenset(previous.required_checks), connection=connection
            )
            version = int(run["version"])
            if error is None:
                self.runs.commit_step_in_transaction(connection, lease, result_ref, version)
            else:
                self.runs.fail_step_in_transaction(connection, lease, version, error)


class VerificationScheduler:
    def __init__(
        self,
        worker: VerificationWorker,
        runs: RunService,
        authorities: VerificationAuthorityStore,
        service_context: Callable[[Connection, VerificationAuthorization], TrustedExecutionContext],
        attribution: Callable[
            [Connection, TrustedExecutionContext, JobLease], HistoricalAttribution
        ],
        *,
        queue: str,
        manifest_id: UUID,
        node_key: str,
        lease_seconds: int,
    ) -> None:
        if lease_seconds < 1:
            raise ValueError("模型验证执行资格期限必须为正数")
        self.worker = worker
        self.runs = runs
        self.authorities = authorities
        self.service_context = service_context
        self.attribution = attribution
        self.queue = queue
        self.manifest_id = manifest_id
        self.node_key = node_key
        self.lease_seconds = lease_seconds

    def reconcile_cancelled(
        self, environment_id: UUID, organization_id: UUID,
        reconcile: Callable[[UUID, UUID, UUID, str], None],
    ) -> bool:
        gateway = self.worker.gateway
        with gateway.engine.begin() as connection:
            gateway.registry.set_scope(connection, environment_id, organization_id)
            candidate = connection.execute(
                text(
                    "SELECT a.run_id,a.verification_id,a.model_id,a.purpose "
                    "FROM model_gateway.verification_authority a "
                    "JOIN model_gateway.verification v "
                    "USING(environment_id,organization_id,run_id,"
                    "verification_id,model_id,revision) "
                    "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                    "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                    "AND r.manifest_id=:manifest AND r.status='Cancelled' "
                    "AND v.document->>'status'='Pending' "
                    "ORDER BY r.finished_at,a.run_id LIMIT 1"
                ),
                {"environment": environment_id, "organization": organization_id,
                 "manifest": self.manifest_id},
            ).one_or_none()
        if candidate is None:
            return False
        reconcile(
            candidate.run_id, candidate.verification_id, candidate.model_id, candidate.purpose,
        )
        return True

    def _recover_sending(self, environment_id: UUID, organization_id: UUID, owner: UUID) -> bool:
        gateway = self.worker.gateway
        with gateway.engine.begin() as connection:
            gateway.registry.set_scope(connection, environment_id, organization_id)
            pending = connection.execute(
                text(
                    "SELECT a.verification_id,a.run_id,c.call_id FROM "
                    "model_gateway.verification_authority a JOIN runtime.job j USING "
                    "(environment_id,organization_id,run_id,step_id,job_id) "
                    "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                    "JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id) "
                    "JOIN metering.model_call c USING(environment_id,organization_id,run_id,"
                    "step_id) "
                    "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                    "AND j.queue=:queue AND r.manifest_id=:manifest AND s.node_key=:node "
                    "AND r.status='Running' AND j.status='Leased' "
                    "AND j.lease_until<statement_timestamp() "
                    "AND c.send_state IN ('Sending','SendUnknown') "
                    "AND c.model_id=a.model_id AND c.model_revision=a.revision "
                    "AND c.invocation_key='model-verification:'||a.verification_id::text "
                    "ORDER BY j.available_at,j.job_id,c.call_id LIMIT 1"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "queue": self.queue,
                    "manifest": self.manifest_id,
                    "node": self.node_key,
                },
            ).one_or_none()
        if pending is None:
            return False
        scope = RunScope(environment_id, organization_id, pending.run_id)
        lease = self.runs.claim_step(scope, self.queue, owner, self.lease_seconds)
        if lease is None:
            return False
        with gateway.engine.begin() as connection:
            gateway.registry.set_scope(connection, environment_id, organization_id)
            run = self.runs.stream.locked_run(connection, scope)
            if run["status"] in TERMINAL_STATES:
                return True
            proof = self.authorities.read(connection, lease, pending.verification_id)
            context = self.service_context(connection, proof)
            verification = ModelVerificationInput(
                revision=proof.revision,
                profile_ref=proof.profile_ref,
                input_ref=proof.input_ref,
                scope_ref=proof.scope_ref,
                budget_scope_id=proof.budget_scope_id,
            )
            self.worker.guard.authority_guard(
                connection, context, lease, verification, pending.verification_id
            )
            gateway.bindings.queue.validate_current(connection, lease)
            call = gateway.meter.call(connection, scope, pending.call_id)
            if call["send_state"] not in {"Sending", "SendUnknown"}:
                return True
            if call["send_state"] == "Sending":
                gateway.meter.mark_send_unknown(
                    connection, scope, pending.call_id, int(call["version"])
                )
            row = connection.execute(
                text(
                    "SELECT document,required_checks FROM model_gateway.verification "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND run_id=:run AND verification_id=:verification AND model_id=:model"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "run": lease.run_id,
                    "verification": pending.verification_id,
                    "model": proof.model_id,
                },
            ).one()
            original = CapabilityVerificationResult.model_validate(row.document)
            if original.status.value != "Pending":
                raise ValueError("回执恢复需要原待验证记录")
            error = ErrorEnvelope(
                code="MODEL_CALL_SEND_UNKNOWN",
                request_id=call["trace_id"],
                message="原模型请求回执未知",
                recovery_action=RecoveryAction.RECONCILE_ORIGINAL,
                retryable=False,
                related_refs=[str(pending.call_id)],
            )
            result_ref = uuid4()
            unknown = CapabilityVerificationResult.model_validate(
                {
                    **original.model_dump(mode="json"),
                    "status": "Unknown",
                    "call_ids": [str(pending.call_id)],
                    "result_ref": str(result_ref),
                    "error": error.model_dump(mode="json"),
                    "checks": [
                        {
                            **check.model_dump(mode="json"),
                            "status": "Unknown",
                            "checked_at": datetime.now(UTC).isoformat(),
                            "evidence_refs": [str(pending.call_id)],
                            "error": error.model_dump(mode="json"),
                        }
                        for check in original.checks
                    ],
                }
            )
            self.worker.results.save(
                connection, scope, result_ref=result_ref, resource_type="step_output",
                object_id=lease.step_id, version=1, schema_id=VERIFICATION_RESULT_SCHEMA,
                schema_version="1.0.0", content=unknown.model_dump(mode="json"),
            )
            gateway.registry.record_verification(
                context, unknown, frozenset(row.required_checks), connection=connection
            )
            self.runs.fail_step_in_transaction(connection, lease, int(run["version"]), error)
        return True

    def run_once(self, environment_id: UUID, organization_id: UUID, owner: UUID) -> bool:
        if self._recover_sending(environment_id, organization_id, owner):
            return True
        gateway = self.worker.gateway
        with gateway.engine.begin() as connection:
            gateway.registry.set_scope(connection, environment_id, organization_id)
            pending = connection.execute(
                text(
                    "SELECT a.verification_id,a.run_id FROM model_gateway.verification_authority a "
                    "JOIN runtime.job j USING(environment_id,organization_id,run_id,"
                    "step_id,job_id) "
                    "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                    "JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id) "
                    "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                    "AND j.queue=:queue AND r.manifest_id=:manifest AND s.node_key=:node "
                    "AND r.status='Running' AND (j.status='Ready' OR "
                    "(j.status='Leased' AND j.lease_until<statement_timestamp())) "
                    "AND NOT EXISTS (SELECT 1 FROM metering.model_call c "
                    "WHERE c.environment_id=a.environment_id "
                    "AND c.organization_id=a.organization_id "
                    "AND c.run_id=a.run_id AND c.step_id=a.step_id "
                    "AND c.send_state IN ('Sending','SendUnknown')) "
                    "ORDER BY j.available_at,j.job_id LIMIT 1"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "queue": self.queue,
                    "manifest": self.manifest_id,
                    "node": self.node_key,
                },
            ).one_or_none()
        if pending is None:
            return False
        scope = RunScope(environment_id, organization_id, pending.run_id)
        lease = self.runs.claim_step(scope, self.queue, owner, self.lease_seconds)
        if lease is None:
            return False
        with gateway.engine.begin() as connection:
            gateway.registry.set_scope(connection, environment_id, organization_id)
            if self.runs.stream.locked_run(connection, scope)["status"] in TERMINAL_STATES:
                return True
            proof = self.authorities.read(connection, lease, pending.verification_id)
            context = self.service_context(connection, proof)
            verification = ModelVerificationInput(
                revision=proof.revision,
                profile_ref=proof.profile_ref,
                input_ref=proof.input_ref,
                scope_ref=proof.scope_ref,
                budget_scope_id=proof.budget_scope_id,
            )
            self.worker.guard.authority_guard(
                connection, context, lease, verification, pending.verification_id
            )
            gateway.bindings.queue.validate_current(connection, lease)
            model = gateway.registry.current(
                connection, environment_id, organization_id, proof.model_id
            )
            assets = read_verification_assets(
                connection,
                self.worker.guard.assets,
                lambda current, revision: self.worker.guard.asset_authority(
                    current, context, revision
                ),
                context,
                model,
                verification,
            )
            application_id = connection.execute(
                text(
                    "SELECT application_id FROM runtime.run WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "run": lease.run_id,
                },
            ).scalar_one()
            payload = assets.input.input
            request = GatewayRequest.model_validate(
                {
                    "selection": ModelSelection(
                        manifest_id=self.manifest_id,
                        node_key=self.node_key,
                        capability=assets.profile.capability,
                        model_id=proof.model_id,
                        revision=proof.revision,
                    ),
                    "application_id": application_id,
                    "purpose": proof.purpose,
                    "invocation_key": f"model-verification:{proof.verification_id}",
                    "input": payload,
                    "serialized_input": serialize_model_input(payload),
                    "max_output_tokens": assets.profile.max_output_tokens,
                    "capacity": TextCapacityLimits.model_validate(
                        assets.profile.capacity.model_dump()
                    ),
                    "budget_scope_id": proof.budget_scope_id,
                    "currency": assets.profile.pricing.currency,
                    "reservation_amount": Decimal(assets.profile.reservation_amount),
                    "attribution": self.attribution(connection, context, lease),
                }
            )
        self.worker.invoke(context, lease, request, verification, pending.verification_id)
        return True
