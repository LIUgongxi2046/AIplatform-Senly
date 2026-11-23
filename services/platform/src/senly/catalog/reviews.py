from uuid import UUID, uuid4

from senly.contracts.catalog_models import CatalogReviewInput
from senly.contracts.quality_models import (
    DatasetPurpose,
    EvaluationConfigurationSnapshot,
    EvaluationExecutionReport,
)
from senly.identity.models import TrustedExecutionContext
from senly.quality.evaluation import EvaluationService
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import request_digest
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from .drafts import CatalogFailure


def checked_evaluation(
    evaluations: EvaluationService, connection: Connection, context: TrustedExecutionContext,
    evaluation_id: UUID, application_id: UUID, revision: int, manifest_id: UUID | None,
    *, require_pass: bool,
) -> tuple[RowMapping, RowMapping, UUID, EvaluationExecutionReport]:
    evaluations.require_current(connection, context, evaluation_id, "evaluation.read")
    evaluation = evaluations.read_record(connection, context, evaluation_id)
    snapshot, candidate = evaluations.read_fixed(connection, context, evaluation)
    if (
        (candidate["application_id"], candidate["revision"]) != (application_id, revision)
        or (manifest_id is not None and manifest_id != snapshot.manifest_id)
    ):
        raise CatalogFailure(409, "CATALOG_REVIEW_EVALUATION_MISMATCH", "评估未关联当前待审候选")
    if (snapshot.dataset_definition.purpose is not DatasetPurpose.INDEPENDENT_ACCEPTANCE
        or "workflow_execution" not in evaluation["dependency_snapshot"]):
        raise CatalogFailure(
            409, "CATALOG_REVIEW_INDEPENDENT_EVALUATION_REQUIRED", "签核需要独立工作流评估",
        )
    evidence = evaluations.completed(connection, context, evaluation, candidate)
    if evidence is None:
        raise CatalogFailure(409, "CATALOG_REVIEW_EVALUATION_PENDING", "评估尚未完成")
    result_ref, report = evidence
    if require_pass:
        _require_passing_evaluation(snapshot, report)
    return evaluation, candidate, result_ref, report


def _require_passing_evaluation(
    snapshot: EvaluationConfigurationSnapshot, report: EvaluationExecutionReport,
) -> None:
    summary = report.summary
    if (
        report.verdict.value != "Passed" or not summary.all_required_passed
        or not summary.evidence_complete
        or summary.original_denominator != snapshot.original_denominator
        or any(count != "0" for count in (
            summary.not_run_count, summary.pending_count, summary.blocked_count,
            summary.not_applicable_count,
        ))
    ):
        raise CatalogFailure(409, "CATALOG_REVIEW_EVALUATION_FAILED", "评估未通过发布要求")


class ApplicationReviews:
    def __init__(self, evaluations: EvaluationService) -> None:
        self.evaluations = evaluations

    def record(
        self, context: TrustedExecutionContext, application_id: UUID,
        body: CatalogReviewInput, expected: int, key: str,
    ) -> int:
        if (
            (context.resource_id, context.action) != (application_id, "application.review")
            or context.initiator_id != context.executor_id or context.delegation_id is not None
        ):
            raise PermissionError("应用签核需要获准员工本人执行")
        if expected != int(body.revision):
            raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "申请签核的版本与请求版本不一致")
        scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
        values = {
            **scope.parameters(), "application_id": application_id, "revision": expected,
            "reviewer": context.executor_id, "purpose": context.purpose, "key": key,
        }
        document = body.model_dump(mode="json")
        digest = request_digest({
            "application_id": str(application_id), "purpose": context.purpose,
            "review": document,
        })
        evaluations = self.evaluations
        with evaluations.runs.engine.begin() as connection:
            set_scope(connection, scope)
            current = evaluations.require_current(
                connection, context, application_id, "application.review",
            )
            if current.model_copy(update={"checked_at": context.checked_at}) != context:
                raise CatalogFailure(409, "CATALOG_AUTHORITY_CHANGED", "当前签核权限已经变化")
            evaluations.require_current(connection, context, application_id, "application.read")
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"), {
                "scope": f"application-review:{scope.environment_id}:{scope.organization_id}:"
                         f"{context.executor_id}:{key}",
            })
            replay = connection.execute(text("""
                SELECT request_digest,evaluation_result_ref FROM catalog.application_review
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND reviewer_id=:reviewer AND request_key=:key
            """), values).one_or_none()
            if replay is not None and replay.request_digest != digest:
                raise CatalogFailure(409, "IDEMPOTENCY_CONFLICT", "原签核请求对应不同内容")

            if replay is None:
                submitted = connection.execute(text("""
                    SELECT * FROM catalog.lock_application_review_candidate(
                        :application_id,:revision,:purpose)
                """), values).one_or_none()
                if submitted is None:
                    raise CatalogFailure(
                        409, "CATALOG_REVIEW_CANDIDATE_CHANGED", "当前版本没有待审候选",
                    )
                if context.executor_id in {submitted.submitted_by, submitted.owner_id,
                                           submitted.created_by}:
                    raise CatalogFailure(
                        409, "CATALOG_REVIEW_NOT_INDEPENDENT", "应用需要独立员工签核",
                    )
            else:
                submitted = None

            evaluation_id = body.evaluation_ref
            evaluation, _, result_ref, report = checked_evaluation(
                evaluations, connection, context, evaluation_id, application_id, expected,
                submitted.manifest_id if submitted is not None else None,
                require_pass=body.decision.value == "APPROVE",
            )
            if context.executor_id in {
                evaluation["initiator_id"], evaluation["executor_id"], report.executor_id,
            }:
                raise CatalogFailure(
                    409, "CATALOG_REVIEW_NOT_INDEPENDENT", "评估需要独立员工签核",
                )
            if replay is not None:
                if replay.evaluation_result_ref != result_ref:
                    raise CatalogFailure(
                        409, "CATALOG_REVIEW_EVIDENCE_CHANGED", "原签核回执与当前评估不一致",
                    )
                return expected

            review_id = connection.scalar(text("""
                INSERT INTO catalog.application_review(environment_id,organization_id,
                    application_id,revision,review_id,reviewer_id,evaluation_id,
                    evaluation_result_ref,decision,reason,evidence_refs,request_key,request_digest)
                VALUES(:environment_id,:organization_id,:application_id,:revision,:review_id,
                    :reviewer,:evaluation_id,:result_ref,:decision,:reason,:evidence,:key,:digest)
                ON CONFLICT (environment_id,organization_id,application_id,revision) DO NOTHING
                RETURNING review_id
            """).bindparams(bindparam("evidence", type_=JSONB)), {
                **values, "review_id": uuid4(), "evaluation_id": evaluation_id,
                "result_ref": result_ref, "decision": body.decision.value, "reason": body.reason,
                "evidence": document["evidence_refs"], "digest": digest,
            })
            if review_id is None:
                raise CatalogFailure(409, "CATALOG_REVIEW_EXISTS", "候选版本已经保存签核决定")
            return expected
