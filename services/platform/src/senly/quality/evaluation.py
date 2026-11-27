from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import JsonValue, TypeAdapter
from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService
from senly.assets.workflow import WORKFLOW_KIND
from senly.contracts.catalog_models import AssetContentView, AssetRevisionContentView
from senly.contracts.core_models import StartEvaluationInput, StartEvaluationResult
from senly.contracts.models import CreateRunRequest, RunInput3, RunState
from senly.contracts.quality_models import (
    EvaluationConfigurationSnapshot,
    EvaluationDatasetDefinition,
    EvaluationExecutionReport,
    EvaluationResponseKind,
    EvaluationSamplePage,
    EvaluationSampleResult,
    EvaluationSampleSet,
    EvaluationState,
    EvaluationVerdict,
    EvaluationView,
    EvaluationWorkflowRule,
    EvaluatorDefinition,
    EvaluatorKind,
    GoldenTaskSample,
    QualityErrorModel,
    RecoveryAction,
    VerificationItemState,
    VerificationReceiptState,
    VerificationReviewState,
    VerificationSummary,
)
from senly.contracts.signing import parameter_digest
from senly.contracts.workflow_models import ApplicationWorkflowView
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import EVALUATION_QUEUE, RunService, request_digest
from senly.runtime.workflow_debug import WorkflowDebugPlan
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, RowMapping

from .receipts import verify_evaluation_completion

_TIME = TypeAdapter(datetime)
RULE_KINDS = frozenset({"EVALUATION_SCHEMA_RULE", "EVALUATION_WORKFLOW_RULE"})


class EvaluationService:
    def __init__(self, runs: RunService, assets: AssetService, deadline: timedelta) -> None:
        if deadline <= timedelta(0) or runs.engine is not assets.engine:
            raise ValueError("评估需要同一运行事务及有效期限")
        self.runs = runs
        self.assets = assets
        self.deadline = deadline

    def require_current(
        self, connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        current = self.assets.authorize(connection, context, resource, action)
        if (
            current.environment_id, current.organization_id, current.purpose, current.executor_id,
            current.initiator_id, current.resource_id, current.action,
        ) != (
            context.environment_id, context.organization_id, context.purpose, context.executor_id,
            context.initiator_id, resource, action,
        ):
            raise PermissionError("评估资源超出当前授权范围")
        return current

    def _candidate(
        self, connection: Connection, context: TrustedExecutionContext, manifest_id: UUID,
    ) -> RowMapping:
        row = connection.execute(text("""
            SELECT * FROM catalog.read_evaluation_candidate(:candidate,:purpose)
        """), {"candidate": manifest_id, "purpose": context.purpose}).mappings().one_or_none()
        if row is None:
            raise AssetFailure(404, "EVALUATION_CANDIDATE_UNAVAILABLE", "当前范围没有对应待审修订")
        self.require_current(connection, context, row["application_id"], "application.read")
        self.require_current(connection, context, row["project_id"], "project.read")
        if (
            request_digest(row["definition"]) != row["configuration_checksum"]
            or row["definition"]["dependency_versions"] != row["dependency_versions"]
        ):
            raise AssetFailure(409, "EVALUATION_CANDIDATE_CHANGED", "待审配置与原依赖记录不一致")
        return row

    def read_published_asset(
        self, connection: Connection, context: TrustedExecutionContext, ref: UUID,
        kind: str | frozenset[str],
    ) -> AssetRevisionContentView:
        actor = self.require_current(connection, context, ref, "asset_revision.read")
        return self.assets.read_published_in_transaction(connection, actor, ref, kind)

    def _inputs(
        self, connection: Connection, context: TrustedExecutionContext, body: StartEvaluationInput,
        candidate: RowMapping,
    ) -> tuple[
        EvaluationDatasetDefinition, EvaluatorDefinition, EvaluationSampleSet, dict[str, Any],
    ]:
        dataset = self.read_published_asset(
            connection, context, body.dataset_version, "EVALUATION_DATASET",
        )
        evaluator = self.read_published_asset(
            connection, context, body.evaluator_version, "EVALUATOR",
        )
        data = EvaluationDatasetDefinition.model_validate(dataset.content.content)
        method = EvaluatorDefinition.model_validate(evaluator.content.content)
        fixed = self.read_published_asset(
            connection, context, data.source_set_ref, "EVALUATION_SAMPLE_SET",
        )
        sample_set = EvaluationSampleSet.model_validate(fixed.content.content)
        if {data.project_id, method.project_id, sample_set.project_id} != {candidate["project_id"]}:
            raise AssetFailure(409, "EVALUATION_PROJECT_CHANGED", "评估输入与待审修订的项目不一致")
        dependencies = {
            "application_id": str(candidate["application_id"]),
            "revision": str(candidate["revision"]),
            "configuration_checksum": candidate["configuration_checksum"],
            "versions": candidate["dependency_versions"],
            "dataset_checksum": dataset.content.checksum,
            "evaluator_checksum": evaluator.content.checksum,
            "sample_set_checksum": fixed.content.checksum,
        }
        if method.evaluator_kind is EvaluatorKind.RULE and method.rule_version_ref is not None:
            is_workflow = connection.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM assets.revision WHERE environment_id=:environment_id
                    AND organization_id=:organization_id AND asset_revision_id=:revision_id
                    AND kind='EVALUATION_WORKFLOW_RULE')
            """), {"environment_id": context.environment_id,
                   "organization_id": context.organization_id,
                   "revision_id": method.rule_version_ref})
            if is_workflow:
                rule = self.read_published_asset(
                    connection, context, method.rule_version_ref, "EVALUATION_WORKFLOW_RULE",
                )
                definition = EvaluationWorkflowRule.model_validate(rule.content.content)
                expected = {item.sample_id for item in definition.expectations}
                if (
                    expected != {sample.sample_id for sample in sample_set.samples}
                    or len(expected) != len(definition.expectations)
                    or definition.project_id != data.project_id
                ):
                    raise AssetFailure(
                        409, "EVALUATION_RULE_SCOPE_CHANGED", "规则未覆盖原项目全部样本",
                    )
                plan, output = self.read_workflow(connection, context, body.manifest_id, candidate)
                input_asset = self.read_input_schema(connection, context, candidate)
                input_checksums: dict[str, str] = {}
                for sample in sample_set.samples:
                    source = self.read_sample_input(connection, context, sample.input_ref)
                    if source.content["input"]["resource_ids"]:
                        raise AssetFailure(
                            422, "EVALUATION_WORKFLOW_ORIGINALS_REQUIRED", "样本需要原件读取服务",
                        )
                    input_checksums[str(sample.sample_id)] = source.checksum
                dependencies["workflow_execution"] = {
                    "workflow_revision_ref": str(plan.revision_ref),
                    "workflow_sha256": plan.checksum,
                    "input_schema_sha256": input_asset.checksum,
                    "output_schema_sha256": output.checksum,
                    "rule_sha256": rule.content.checksum,
                    "sample_input_checksums": input_checksums,
                }
            elif candidate["definition"].get("workflow_revision_ref") is not None:
                plan, output = self.read_workflow(
                    connection, context, body.manifest_id, candidate, allow_model_nodes=True,
                )
                input_asset = self.read_input_schema(connection, context, candidate)
                dependencies["workflow_execution"] = {
                    "workflow_revision_ref": str(plan.revision_ref),
                    "workflow_sha256": plan.checksum,
                    "input_schema_sha256": input_asset.checksum,
                    "output_schema_sha256": output.checksum,
                }
        return data, method, sample_set, dependencies

    def read_workflow(
        self, connection: Connection, context: TrustedExecutionContext, manifest_id: UUID,
        candidate: RowMapping, *, allow_model_nodes: bool = False,
    ) -> tuple[WorkflowDebugPlan, AssetContentView]:
        source = connection.execute(text("""
            SELECT * FROM catalog.read_evaluation_workflow(:manifest,:purpose)
        """), {"manifest": manifest_id, "purpose": context.purpose}).one_or_none()
        mode = candidate["definition"]["kind"]
        if (source is None or source.graph is None or source.status == "Disabled"
            or mode not in {"Workflow", "Chatflow"}
            or parameter_digest(source.graph) != source.checksum):
            raise AssetFailure(409, "EVALUATION_WORKFLOW_UNAVAILABLE", "原候选版本的工作流不可用")
        shared = None
        if not source.owned:
            reference = self.read_published_asset(
                connection, context, source.asset_revision_id, WORKFLOW_KIND,
            )
            shared = reference.content.content_id
            self.require_current(connection, context, shared, "asset_content.read")
        plan = WorkflowDebugPlan.compile(ApplicationWorkflowView.model_validate({
            "application_id": candidate["application_id"], "application_revision": str(
                candidate["revision"],
            ), "mode": mode, "workflow_revision_ref": source.asset_revision_id,
            "asset_revision": str(source.asset_revision), "checksum": source.checksum,
            "workflow": source.graph,
        }), shared)
        if plan.model_node_ids and not allow_model_nodes:
            raise AssetFailure(422, "EVALUATION_WORKFLOW_ASYNC_REQUIRED", "工作流需要异步评估执行")
        output_ref = UUID(candidate["definition"]["output_schema_ref"])
        actor = self.require_current(connection, context, output_ref, "asset_content.read")
        output = self.assets.get_content_in_transaction(
            connection, actor, output_ref, expected_kind="APPLICATION_SCHEMA",
        )
        return plan, output

    def start(
        self, context: TrustedExecutionContext, body: StartEvaluationInput, key: str,
    ) -> StartEvaluationResult:
        if (context.resource_id, context.action) != (body.manifest_id, "evaluation.run"):
            raise PermissionError("当前授权不能启动此候选版本的评估")
        if not key.strip() or len(key) > 128:
            raise ValueError("评估请求标识无效")
        scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            current = self.require_current(connection, context, body.manifest_id, "evaluation.run")
            if current.model_copy(update={"checked_at": context.checked_at}) != context:
                raise PermissionError("评估授权已经变化")
            values = {**scope.parameters(), "initiator": context.initiator_id, "request_key": key}
            digest = request_digest({"purpose": context.purpose, **body.model_dump(mode="json")})
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {
                "key": f"evaluation:{scope.environment_id}:{scope.organization_id}:"
                       f"{context.initiator_id}:{key}",
            })
            original = connection.execute(text("""
                SELECT evaluation_id,run_id,request_digest FROM quality.evaluation
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND initiator_id=:initiator AND request_key=:request_key
            """), values).one_or_none()
            if original is not None and original.request_digest != digest:
                raise AssetFailure(409, "IDEMPOTENCY_CONFLICT", "原评估标识关联不同内容")
            candidate = self._candidate(connection, context, body.manifest_id)
            dataset, evaluator, sample_set, dependencies = self._inputs(
                connection, context, body, candidate,
            )
            if original is not None:
                return StartEvaluationResult(
                    evaluation_id=original.evaluation_id, run_id=original.run_id,
                )
            evaluation_id, timestamp = uuid4(), datetime.now(UTC)
            samples: list[JsonValue] = [item.model_dump(mode="json") for item in sample_set.samples]
            fields = {
                "environment_id": str(scope.environment_id),
                "organization_id": str(scope.organization_id),
                "evaluation_id": str(evaluation_id), "project_id": str(dataset.project_id),
                "manifest_id": str(body.manifest_id),
                "dataset_version": str(body.dataset_version),
                "dataset_definition": dataset.model_dump(mode="json"),
                "evaluator_version": str(body.evaluator_version),
                "evaluator_definition": evaluator.model_dump(mode="json"),
                "fixed_sample_set_ref": str(dataset.source_set_ref),
                "original_denominator": str(len(samples)),
                "dependency_snapshot_ref": str(uuid4()),
                "captured_at": _TIME.dump_python(timestamp, mode="json"),
            }
            checksum = parameter_digest({
                "snapshot": fields, "dependencies": dependencies, "samples": samples,
            })
            snapshot = EvaluationConfigurationSnapshot.model_validate({
                **fields, "snapshot_sha256": checksum,
            })
            run = self.runs.schedule_evaluation_in_transaction(
                connection, context, CreateRunRequest(
                    application_id=candidate["application_id"], manifest_id=body.manifest_id,
                    purpose=context.purpose, deadline_at=timestamp + self.deadline,
                    input=RunInput3(
                        text="", resource_ids=[], variables=body.model_dump(mode="json"),
                    ),
                ), evaluation_id, dataset.project_id, checksum,
            )
            if run.execution_state is not RunState.Running:
                raise ValueError("受理的评估运行缺少可执行作业")
            job = connection.execute(text("""
                SELECT step_id,job_id FROM runtime.job WHERE environment_id=:environment_id
                  AND organization_id=:organization_id AND run_id=:run_id AND queue=:queue
            """), {**values, "run_id": run.run_id, "queue": EVALUATION_QUEUE}).one()
            connection.execute(text("""
                INSERT INTO quality.evaluation(environment_id,organization_id,evaluation_id,
                    manifest_id,run_id,step_id,job_id,initiator_id,executor_id,purpose,request_key,
                    request_digest,snapshot,dependency_snapshot,fixed_samples)
                VALUES(:environment_id,:organization_id,:evaluation_id,:manifest_id,:run_id,
                    :step_id,:job_id,:initiator,:executor,:purpose,:request_key,:digest,:snapshot,
                    :dependencies,:samples)
            """).bindparams(
                bindparam("snapshot", type_=JSONB), bindparam("dependencies", type_=JSONB),
                bindparam("samples", type_=JSONB),
            ), {
                **values, "evaluation_id": evaluation_id, "manifest_id": body.manifest_id,
                "run_id": run.run_id, "step_id": job.step_id, "job_id": job.job_id,
                "executor": context.executor_id,
                "purpose": context.purpose, "digest": digest,
                "snapshot": snapshot.model_dump(mode="json"),
                "dependencies": dependencies, "samples": samples,
            })
            return StartEvaluationResult(evaluation_id=evaluation_id, run_id=run.run_id)

    def snapshot(
        self, context: TrustedExecutionContext, evaluation_id: UUID,
    ) -> EvaluationConfigurationSnapshot:
        if (context.resource_id, context.action) != (evaluation_id, "evaluation.read_snapshot"):
            raise PermissionError("当前授权不能读取此评估快照")
        scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
        with self.runs.engine.begin() as connection:
            set_scope(connection, scope)
            self.require_current(connection, context, evaluation_id, "evaluation.read_snapshot")
            row = self.read_record(connection, context, evaluation_id)
            snapshot, _ = self.read_fixed(connection, context, row)
            return snapshot

    @staticmethod
    def read_record(
        connection: Connection, context: TrustedExecutionContext, evaluation_id: UUID,
    ) -> RowMapping:
        row = connection.execute(text("""
            SELECT e.*,r.status AS run_status,r.deadline_at
            FROM quality.evaluation e JOIN runtime.run r
                USING(environment_id,organization_id,run_id)
            WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
              AND e.evaluation_id=:evaluation_id AND e.purpose=:purpose
        """), {"environment_id": context.environment_id, "organization_id": context.organization_id,
               "evaluation_id": evaluation_id, "purpose": context.purpose}).mappings().one_or_none()
        if row is None:
            raise AssetFailure(404, "EVALUATION_UNAVAILABLE", "当前范围没有对应评估记录")
        return row

    def read_fixed(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping,
    ) -> tuple[EvaluationConfigurationSnapshot, RowMapping]:
        snapshot = EvaluationConfigurationSnapshot.model_validate(row["snapshot"])
        candidate = self._candidate(connection, context, row["manifest_id"])
        _, _, _, dependencies = self._inputs(connection, context, StartEvaluationInput(
            manifest_id=row["manifest_id"], dataset_version=snapshot.dataset_version,
            evaluator_version=snapshot.evaluator_version,
        ), candidate)
        checksum = parameter_digest({
            "snapshot": snapshot.model_dump(mode="json", exclude={"snapshot_sha256"}),
            "dependencies": row["dependency_snapshot"], "samples": row["fixed_samples"],
        })
        if dependencies != row["dependency_snapshot"] or snapshot.snapshot_sha256 != checksum:
            raise AssetFailure(409, "EVALUATION_SNAPSHOT_CHANGED", "评估快照与原固定输入不一致")
        return snapshot, candidate

    def read_input_schema(
        self, connection: Connection, context: TrustedExecutionContext, candidate: RowMapping,
    ) -> AssetContentView:
        schema_ref = UUID(candidate["definition"]["input_schema_ref"])
        actor = self.require_current(connection, context, schema_ref, "asset_content.read")
        return self.assets.get_content_in_transaction(
            connection, actor, schema_ref, expected_kind="APPLICATION_SCHEMA",
        )

    def read_sample_input(
        self, connection: Connection, context: TrustedExecutionContext, ref: UUID,
    ) -> AssetContentView:
        return self.assets.get_content_in_transaction(
            connection, self.require_current(connection, context, ref, "asset_content.read"),
            ref, expected_kind="EVALUATION_SAMPLE_INPUT",
        )

    def get(self, context: TrustedExecutionContext, evaluation_id: UUID) -> EvaluationView:
        if (context.resource_id, context.action) != (evaluation_id, "evaluation.read"):
            raise PermissionError("当前授权不能读取此评估")
        with self.runs.engine.begin() as connection:
            scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
            set_scope(connection, scope)
            self.require_current(connection, context, evaluation_id, "evaluation.read")
            row = self.read_record(connection, context, evaluation_id)
            snapshot, candidate = self.read_fixed(connection, context, row)
            scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
            result = self.completed(connection, context, row, candidate)
            started_at: datetime | None = snapshot.captured_at
            finished_at = None
            result_ref = None
            verdict = EvaluationVerdict.NOT_RUN
            error = None
            state = EvaluationState.Running
            summary = VerificationSummary(
                original_denominator=snapshot.original_denominator,
                required_count=str(sum(item["required"] for item in row["fixed_samples"])),
                passed_count="0", failed_count="0", not_run_count=snapshot.original_denominator,
                pending_count="0", blocked_count="0", not_applicable_count="0",
                all_required_passed=False, evidence_complete=False, passed_ratio=None,
            )
            if result is not None:
                result_ref, report = result
                state = EvaluationState.Completed
                verdict = EvaluationVerdict(report.verdict.value)
                summary = report.summary
                finished_at = report.completed_at
            elif row["run_status"] != "Running":
                state = {
                    "Created": EvaluationState.Created, "Cancelled": EvaluationState.Cancelled,
                    "Unknown": EvaluationState.Unknown,
                }.get(row["run_status"], EvaluationState.Failed)
                if state is EvaluationState.Created:
                    started_at = None
                if state is EvaluationState.Failed:
                    error = QualityErrorModel(
                        code="EVALUATION_NOT_COMPLETED", request_id=evaluation_id,
                        message="评估缺少已提交的运行结果",
                        recovery_action=RecoveryAction.READ_CURRENT,
                        retryable=False, related_refs=[str(row["run_id"])],
                    )
            return EvaluationView(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=evaluation_id, version="2" if result_ref else "1", revision="1",
                owner_id=row["initiator_id"], source_ref=snapshot.manifest_id,
                created_by=row["executor_id"], created_at=snapshot.captured_at,
                updated_at=finished_at or snapshot.captured_at, kind="EVALUATION",
                project_id=snapshot.project_id, run_id=scope.run_id,
                configuration_snapshot_ref=evaluation_id, state=state, verdict=verdict,
                summary=summary, result_snapshot_ref=result_ref,
                review_state=VerificationReviewState.Pending, review_ref=None,
                receipt_state=VerificationReceiptState.Pending, receipt_ref=None,
                started_at=started_at, finished_at=finished_at, error=error,
            )

    def completed(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping,
        candidate: RowMapping,
    ) -> tuple[UUID, EvaluationExecutionReport] | None:
        scope = RunScope(context.environment_id, context.organization_id, row["run_id"])
        result = connection.execute(text("""
            SELECT q.result_ref,q.report,r.status
            FROM quality.evaluation_result q JOIN runtime.run r
                USING(environment_id,organization_id)
            WHERE q.environment_id=:environment_id AND q.organization_id=:organization_id
              AND q.evaluation_id=:evaluation_id AND r.run_id=:run_id
        """), {**scope.parameters(), "evaluation_id": row["evaluation_id"]}).one_or_none()
        if result is None:
            return None
        if result.status != "Succeeded" or not verify_evaluation_completion(connection, scope):
            raise AssetFailure(409, "EVALUATION_RESULT_CHANGED", "评估结果与运行回执不一致")
        report = EvaluationExecutionReport.model_validate(result.report)
        rule = self.read_published_asset(connection, context, report.rule_ref, RULE_KINDS)
        if rule.content.checksum != report.rule_checksum:
            raise AssetFailure(409, "EVALUATION_RULE_CHANGED", "评估规则摘要与原执行回执不一致")
        self.read_input_schema(connection, context, candidate)
        return result.result_ref, report

    def samples(
        self, context: TrustedExecutionContext, evaluation_id: UUID, cursors: CursorCodec,
        state: VerificationItemState | None, cursor: str | None, limit: int,
    ) -> EvaluationSamplePage:
        if (context.resource_id, context.action) != (evaluation_id, "evaluation.read_samples"):
            raise PermissionError("当前授权不能读取此评估的样本")
        with self.runs.engine.begin() as connection:
            scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
            set_scope(connection, scope)
            self.require_current(connection, context, evaluation_id, "evaluation.read_samples")
            row = self.read_record(connection, context, evaluation_id)
            snapshot, candidate = self.read_fixed(connection, context, row)
            filters = request_digest({
                "operation": "listEvaluationSamples", "evaluation_id": str(evaluation_id),
                "state": state.value if state is not None else None,
            })
            page = cursors.decode_page(cursor, context, filters) if cursor else None
            result = None
            if page is None or page.as_of != snapshot.captured_at:
                result = self.completed(connection, context, row, candidate)
            if result is not None:
                snapshot_ref, report = result
                captured_at, items = report.completed_at, report.samples
            else:
                snapshot_ref, captured_at = evaluation_id, snapshot.captured_at
                items = [EvaluationSampleResult(
                    environment_id=scope.environment_id, organization_id=scope.organization_id,
                    evaluation_id=evaluation_id, sample=GoldenTaskSample.model_validate(sample),
                    result_version="1", state=VerificationItemState.NOT_RUN,
                    response_kind=EvaluationResponseKind.NOT_RUN,
                    evaluator_kind=snapshot.evaluator_definition.evaluator_kind,
                    score=None, actual_result_ref=None, reason_ref=None, evidence_refs=[],
                    call_ids=[], evaluated_at=None, error=None,
                ) for sample in row["fixed_samples"]]
            if page is not None and page.as_of != captured_at:
                raise AssetFailure(409, "EVALUATION_SAMPLE_CURSOR_CHANGED", "原样本快照不可用")
            selected = [item for item in items if state is None or item.state is state]
            if page is not None:
                identifiers = [item.sample.sample_id for item in selected]
                if page.run_id not in identifiers:
                    raise AssetFailure(409, "EVALUATION_SAMPLE_CURSOR_CHANGED", "原样本位置不可用")
                selected = selected[identifiers.index(page.run_id) + 1:]
            next_cursor = None
            if len(selected) > limit:
                next_cursor = cursors.page(
                    context, filters, captured_at, selected[limit - 1].sample.sample_id,
                    captured_at,
                )
            return EvaluationSamplePage(
                items=selected[:limit], next_cursor=next_cursor,
                original_denominator=snapshot.original_denominator,
                result_snapshot_ref=snapshot_ref,
            )
