from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid5

from pydantic import JsonValue
from senly.assets.errors import AssetFailure
from senly.contracts.core_models import Kind
from senly.contracts.models import CreateRunRequest, RunInput1
from senly.contracts.quality_models import (
    EvaluationResponseKind,
    EvaluationSampleResult,
    EvaluationSchemaRule,
    EvaluationWorkflowExpectation,
    EvaluationWorkflowObservation,
    EvaluationWorkflowRule,
    EvaluatorKind,
    GoldenTaskSample,
    QualityRef,
    VerificationItemState,
    VerificationSummary,
)
from senly.contracts.quality_models import RunState as WorkflowRunState
from senly.contracts.signing import parameter_digest
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    ServiceDelegation,
    TrustedExecutionContext,
)
from senly.identity.service import IdentityService
from senly.runtime.results import RunScope, set_scope
from senly.runtime.schema_debug import SchemaDebug, application_schema_issues
from senly.runtime.service import EVALUATION_QUEUE
from sqlalchemy import Uuid, bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

from .evaluation import RULE_KINDS, EvaluationService
from .receipts import (
    EVALUATION_OBSERVATION,
    EVALUATION_RECEIPT,
    EVALUATION_REPORT,
    register_evaluation_receipt,
)

WAITING_SAMPLES = """
    SELECT 1 FROM runtime.run child
    WHERE child.environment_id=r.environment_id AND child.organization_id=r.organization_id
      AND child.parent_run_id=r.run_id AND child.status='WaitingHuman'
      AND child.admission->'evaluation_sample'->>'evaluation_id'=e.evaluation_id::text
"""


class EvaluationWorker:
    def __init__(self, evaluations: EvaluationService, identity: IdentityService) -> None:
        self.evaluations = evaluations
        self.runs = evaluations.runs
        self.identity = identity
        register_evaluation_receipt(self.runs.results)

    def dispatch_once(self, authenticated: AuthenticatedIdentity, owner: UUID) -> bool:
        actor = self.identity.read_current(authenticated)
        ownership = actor.service_ownership
        if (authenticated.transport != "BEARER" or actor.principal.kind is not Kind.SERVICE
            or ownership is None):
            raise PermissionError("评估调度需要已登记的服务身份")
        scope = RunScope(actor.environment_id, ownership.organization_id, UUID(int=0))
        scope_key = (scope.environment_id, scope.organization_id, ownership.purpose)
        now = datetime.now(UTC)
        grants = {
            grant.resource_id for grant in actor.grants
            if (grant.environment_id, grant.organization_id, grant.purpose) == scope_key
            and grant.action == "evaluation.execute"
            and grant.revoked_at is None and grant.valid_from <= now < grant.valid_until
        }
        delegations: dict[UUID, list[ServiceDelegation]] = defaultdict(list)
        for delegation in actor.delegations:
            if (
                (delegation.environment_id, delegation.organization_id, delegation.purpose)
                != scope_key or delegation.revoked_at is not None
                or not delegation.valid_from <= now < delegation.valid_until
                or "evaluation.execute" not in delegation.actions
            ):
                continue
            for evaluation_id in grants.intersection(delegation.resource_ids):
                delegations[evaluation_id].append(delegation)
        if not delegations:
            return False

        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            ready = connection.execute(text(f"""
                SELECT e.evaluation_id,e.initiator_id,e.executor_id
                FROM quality.evaluation e
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
                JOIN assets.revision rule ON (rule.environment_id,rule.organization_id,
                    rule.asset_revision_id)=(e.environment_id,e.organization_id,
                    CAST(e.snapshot->'evaluator_definition'->>'rule_version_ref' AS uuid))
                WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
                  AND e.purpose=:purpose AND e.evaluation_id IN :evaluation_ids
                  AND e.snapshot->'evaluator_definition'->>'evaluator_kind'='RULE'
                  AND rule.kind IN ('EVALUATION_SCHEMA_RULE','EVALUATION_WORKFLOW_RULE')
                  AND rule.status='Published'
                  AND r.status='Running' AND r.deadline_at>statement_timestamp()
                  AND NOT EXISTS ({WAITING_SAMPLES})
                  AND j.queue=:queue AND (
                    (j.status='Ready' AND s.status='Ready'
                        AND j.available_at<=statement_timestamp())
                    OR (j.status='Leased' AND s.status='Running'
                        AND j.lease_until<=statement_timestamp())
                  )
                ORDER BY j.available_at,j.job_id
            """).bindparams(bindparam("evaluation_ids", expanding=True, type_=Uuid())), {
                **scope.parameters(), "purpose": ownership.purpose,
                "evaluation_ids": list(delegations), "queue": EVALUATION_QUEUE,
            }).all()
        for candidate in ready:
            if candidate.executor_id == actor.principal.principal_id:
                continue
            for delegation in delegations[candidate.evaluation_id]:
                if delegation.initiator_id != candidate.initiator_id:
                    continue
                decision = self.identity.check_authorization(actor, AccessRequest(
                    environment_id=scope.environment_id, organization_id=scope.organization_id,
                    resource_id=candidate.evaluation_id, action="evaluation.execute",
                    purpose=ownership.purpose, delegation_id=delegation.delegation_id,
                ), self.identity.store.read_identity)
                if isinstance(decision, TrustedExecutionContext) and self.run_once(
                    decision, authenticated, owner,
                ):
                    return True
        return False

    def run_once(
        self, context: TrustedExecutionContext, authenticated: AuthenticatedIdentity, owner: UUID,
    ) -> bool:
        actor = self.identity.read_current(authenticated)
        if (
            authenticated.transport != "BEARER" or actor.principal.kind is not Kind.SERVICE
            or actor.principal.principal_id != context.executor_id or context.delegation_id is None
            or context.delegation_approval_ref is None or context.action != "evaluation.execute"
        ):
            raise PermissionError("评估执行需要已委托的独立服务身份")
        evaluation_id = context.resource_id
        with self.runs.engine.begin() as connection:
            set_scope(connection, RunScope(
                context.environment_id, context.organization_id, UUID(int=0),
            ))
            auth = self.evaluations.require_current(
                connection, context, evaluation_id, "evaluation.execute",
            )
            if auth.model_copy(update={"checked_at": context.checked_at}) != context:
                raise PermissionError("评估执行授权已经变化")
            row = self.evaluations.read_record(connection, context, evaluation_id)
            if (row["initiator_id"] != context.initiator_id
                or row["executor_id"] == context.executor_id
            ):
                raise PermissionError("评估需要原发起人委托的独立执行者")
            if row["run_status"] != "Running" or row["deadline_at"] <= datetime.now(UTC):
                return False
            evaluation_authority = self.evaluations.require_current(
                connection, context, row["manifest_id"], "evaluation.run",
            )
            snapshot, candidate = self.evaluations.read_fixed(connection, context, row)
            evaluator = snapshot.evaluator_definition
            if (evaluator.evaluator_kind is not EvaluatorKind.RULE
                or evaluator.rule_version_ref is None
            ):
                return False
            rule = self.evaluations.read_published_asset(
                connection, context, evaluator.rule_version_ref, RULE_KINDS,
            )
            samples = [GoldenTaskSample.model_validate(item) for item in row["fixed_samples"]]
            workflow = None
            definition = (
                EvaluationWorkflowRule.model_validate(rule.content.content)
                if rule.revision.kind == "EVALUATION_WORKFLOW_RULE"
                else EvaluationSchemaRule.model_validate(rule.content.content)
            )
            expected = {item.sample_id: item for item in definition.expectations}
            if (
                set(expected) != {sample.sample_id for sample in samples}
                or len(expected) != len(definition.expectations)
                or definition.project_id != snapshot.project_id
            ):
                raise AssetFailure(409, "EVALUATION_RULE_SCOPE_CHANGED", "规则未覆盖原项目全部样本")
            assets = self.evaluations.assets
            application_schema = self.evaluations.read_input_schema(connection, context, candidate)
            scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
            authorities: tuple[TrustedExecutionContext, ...] = ()
            if isinstance(definition, EvaluationWorkflowRule):
                plan, output_asset = self.evaluations.read_workflow(
                    connection, context, snapshot.manifest_id, candidate,
                )
                parent_context = self.evaluations.require_current(
                    connection, context, scope.run_id, "run.read",
                )
                workflow = (SchemaDebug(self.runs), plan, output_asset, parent_context)
                if plan.review_node_id is not None:
                    ready = connection.execute(text(f"""
                        SELECT r.run_id FROM runtime.run r JOIN quality.evaluation e
                          USING(environment_id,organization_id,run_id)
                        WHERE r.environment_id=:environment_id
                          AND r.organization_id=:organization_id
                          AND r.run_id=:run_id AND r.status='Running'
                          AND NOT EXISTS ({WAITING_SAMPLES})
                        FOR UPDATE OF r SKIP LOCKED
                    """), scope.parameters())
                    if ready.scalar_one_or_none() is None:
                        return False
                    required_reads = [
                        (candidate["application_id"], "application.read"),
                        (snapshot.project_id, "project.read"),
                        (application_schema.content_id, "asset_content.read"),
                        (output_asset.content_id, "asset_content.read"),
                        (snapshot.dataset_version, "asset_revision.read"),
                        (snapshot.evaluator_version, "asset_revision.read"),
                        (snapshot.dataset_definition.source_set_ref, "asset_revision.read"),
                        (rule.revision.asset_revision_id, "asset_revision.read"),
                    ]
                    if plan.shared_content_ref is not None:
                        required_reads.extend((
                            (plan.revision_ref, "asset_revision.read"),
                            (plan.shared_content_ref, "asset_content.read"),
                        ))
                    authorities = (auth, evaluation_authority, parent_context, *(
                        self.evaluations.require_current(connection, context, resource, action)
                        for resource, action in required_reads
                    ))
            inputs = [self.evaluations.read_sample_input(
                connection, context, sample.input_ref,
            ) for sample in samples]
            lease = self.runs.claim_step(
                scope, EVALUATION_QUEUE, owner, 60, connection=connection, job_id=row["job_id"],
            )
            if lease is None:
                return False
            run = self.runs.stream.locked_run(connection, scope)
            if (
                lease.step_id != row["step_id"] or run["manifest_id"] != snapshot.manifest_id
                or run["admission"]["evaluation_id"] != str(evaluation_id)
                or run["admission"]["evaluation_snapshot_sha256"] != snapshot.snapshot_sha256
            ):
                raise PermissionError("评估租约与原作业或快照不一致")
            results: list[EvaluationSampleResult] = []
            observations: dict[str, JsonValue] = {}
            for sample, source in zip(samples, inputs, strict=True):
                reference = uuid5(evaluation_id, f"observation/{sample.sample_id}")
                expectation = expected[sample.sample_id]
                response = EvaluationResponseKind.ANSWER
                observation: dict[str, JsonValue]
                if isinstance(expectation, EvaluationWorkflowExpectation):
                    if workflow is None:
                        raise ValueError("输出评估缺少原工作流及来源")
                    executor, plan, output_asset, parent_context = workflow
                    sample_authorities = authorities
                    if authorities:
                        sample_authorities = (*authorities, self.evaluations.require_current(
                            connection, context, source.content_id, "asset_content.read",
                        ))
                    execution = executor.execute_evaluation_sample(
                        connection, context, lease, parent_context, CreateRunRequest(
                            application_id=candidate["application_id"],
                            manifest_id=snapshot.manifest_id, parent_run_id=scope.run_id,
                            session_id=uuid5(scope.run_id, f"quality-session/{sample.sample_id}"),
                            purpose=context.purpose, deadline_at=row["deadline_at"],
                            input=RunInput1.model_validate(source.content["input"]),
                        ), snapshot.project_id, sample.sample_id, plan, application_schema,
                        output_asset, candidate["configuration_checksum"], sample_authorities,
                        source,
                    )
                    if execution is None:
                        continue
                    child_id, child_result, state, observed = execution
                    if observed.workflow is None:
                        raise ValueError("样本运行缺少工作流结果")
                    actual = observed.workflow.output
                    actual_digest = parameter_digest(actual) if actual is not None else None
                    expected_digest = parameter_digest(expectation.output)
                    passed = state == "Succeeded" and actual_digest == expected_digest
                    if state == "Rejected":
                        response = EvaluationResponseKind.REFUSAL
                    elif state != "Succeeded":
                        response = EvaluationResponseKind.UNKNOWN
                    observation = EvaluationWorkflowObservation(
                        sample_id=sample.sample_id, input_ref=source.content_id,
                        input_checksum=source.checksum, case_run_id=child_id,
                        case_result_ref=child_result, run_state=WorkflowRunState(state),
                        expected_sha256=expected_digest, output_sha256=actual_digest,
                    ).model_dump(mode="json")
                else:
                    issues = application_schema_issues(
                        application_schema, source.content["input"]["variables"],
                    )
                    valid = not issues
                    passed = valid == expectation.valid
                    issue_documents: list[JsonValue] = [
                        item.model_dump(mode="json") for item in issues[:50]
                    ]
                    observation = {
                        "sample_id": str(sample.sample_id), "input_ref": str(source.content_id),
                        "input_checksum": source.checksum,
                        "schema_ref": str(application_schema.content_id),
                        "schema_checksum": application_schema.checksum,
                        "expected_valid": expectation.valid, "actual_valid": valid,
                        "issues": issue_documents, "truncated": len(issues) > 50,
                    }
                    assets.schemas.validate_reference(EVALUATION_OBSERVATION, observation)
                observations[str(reference)] = observation
                results.append(EvaluationSampleResult(
                    environment_id=scope.environment_id, organization_id=scope.organization_id,
                    evaluation_id=evaluation_id, sample=sample, result_version="1",
                    state=VerificationItemState.Passed if passed else VerificationItemState.Failed,
                    response_kind=response, evaluator_kind=EvaluatorKind.RULE,
                    score=float(passed), actual_result_ref=str(reference), reason_ref=reference,
                    evidence_refs=[QualityRef(root=str(reference))], call_ids=[],
                    evaluated_at=datetime.now(UTC), error=None,
                ))
            if len(results) != len(samples):
                self.runs.defer_evaluation_in_transaction(connection, lease)
                return True
            count = len(results)
            passed_count = sum(item.state is VerificationItemState.Passed for item in results)
            required = sum(item.sample.required for item in results)
            all_required = all(
                item.state is VerificationItemState.Passed
                for item in results if item.sample.required
            )
            threshold = Decimal(str(snapshot.dataset_definition.passing_threshold))
            passed = all_required and Decimal(passed_count) >= count * threshold
            summary = VerificationSummary(
                original_denominator=str(count), required_count=str(required),
                passed_count=str(passed_count), failed_count=str(count - passed_count),
                not_run_count="0", pending_count="0", blocked_count="0", not_applicable_count="0",
                all_required_passed=all_required, evidence_complete=True,
                passed_ratio=passed_count / count,
            )
            report: dict[str, JsonValue] = {
                "evaluation_id": str(evaluation_id), "snapshot_sha256": snapshot.snapshot_sha256,
                "rule_ref": str(evaluator.rule_version_ref), "rule_checksum": rule.content.checksum,
                "executor_id": str(context.executor_id),
                "delegation_id": str(context.delegation_id),
                "delegation_approval_ref": str(context.delegation_approval_ref),
                "completed_at": datetime.now(UTC).isoformat(),
                "verdict": "Passed" if passed else "Failed",
                "summary": summary.model_dump(mode="json"),
                "samples": [item.model_dump(mode="json") for item in results],
            }
            assets.schemas.validate_reference(EVALUATION_REPORT, report)
            reference = uuid5(evaluation_id, "execution-report")
            self.runs.verify_lease_in_transaction(connection, lease, lease.run_version)
            self.runs.results.save(
                connection, scope, result_ref=reference, resource_type="step_output",
                object_id=lease.step_id, version=lease.step_version + 1,
                schema_id=EVALUATION_RECEIPT, schema_version="1.0.0", content={
                    "evaluation_id": str(evaluation_id),
                    "snapshot_sha256": snapshot.snapshot_sha256,
                    "report_sha256": parameter_digest({
                        "report": report, "observations": observations,
                    }),
                },
            )
            connection.execute(text("""
                INSERT INTO quality.evaluation_result(environment_id,organization_id,
                    evaluation_id,result_ref,report,observations)
                VALUES(:environment_id,:organization_id,:evaluation_id,:result_ref,:report,:observations)
            """).bindparams(
                bindparam("report", type_=JSONB), bindparam("observations", type_=JSONB),
            ), {
                **scope.parameters(), "evaluation_id": evaluation_id, "result_ref": reference,
                "report": report, "observations": observations,
            })
            self.runs.commit_step_in_transaction(connection, lease, reference, lease.run_version)
            return True
