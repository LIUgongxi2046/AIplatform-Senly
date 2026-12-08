from uuid import UUID

from pydantic import ConfigDict
from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from senly.assets import tables
from senly.assets.revisions import AssetService, within
from senly.contracts.catalog_models import AssetContentInput, AssetRevisionCreateInput
from senly.contracts.governance_upgrade_models import (
    CandidateReviewInput,
    Decision,
    GoldenSampleCandidate,
)
from senly.contracts.quality_models import (
    EvaluationDatasetDefinition,
    EvaluationSampleInput,
    EvaluationSampleSet,
    GoldenTaskSample,
)
from senly.contracts.versions import require_version_match
from senly.identity.models import TrustedExecutionContext

from .errors import reject
from .privacy import sanitize
from .store import candidates, locked, scope_filter, scoped_transaction, view


class CandidateDecisionInput(CandidateReviewInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reviewed_input_ref: UUID | None = None


def _next_revision(connection: Connection, context: TrustedExecutionContext, asset_id: UUID) -> str:
    latest = connection.scalar(select(tables.revision.c.revision).where(
        within(tables.revision, context), tables.revision.c.asset_id == asset_id,
    ).order_by(tables.revision.c.revision.desc()).limit(1))
    return str((latest or 0) + 1)


def decide_candidate(
    assets: AssetService, context: TrustedExecutionContext, candidate_id: UUID,
    version: str, body: CandidateDecisionInput, key: str,
) -> GoldenSampleCandidate:
    require_version_match(version, body.expected_version)
    if sanitize(body.expected_behavior) != body.expected_behavior:
        reject(422, "CANDIDATE_BEHAVIOR_SENSITIVE", "期望行为包含应去除的敏感内容")
    with scoped_transaction(assets.engine, context) as connection:
        row = locked(connection, candidates, candidates.c.candidate_id, candidate_id, context)
        require_version_match(version, row["version"])
        if row["status"] != "SanitizedCandidate" or not row["sanitized_confirmed"]:
            reject(409, "CANDIDATE_REVIEW_CONFLICT", "当前样本状态不可批复")

        def authorized(resource: UUID, action: str) -> TrustedExecutionContext:
            return assets.authorize(connection, context, resource, action)

        draft_revision = None
        if body.decision is Decision.ApprovedForDataset:
            if body.reviewed_input_ref is None:
                reject(422, "CANDIDATE_REVIEW_INPUT_REQUIRED", "需要已登记的脱敏评估输入")
            dataset_id, dataset_ref = row["target_dataset_id"], connection.scalar(
                select(tables.revision.c.asset_revision_id).where(
                    within(tables.revision, context),
                    tables.revision.c.asset_id == row["target_dataset_id"],
                    tables.revision.c.kind == "EVALUATION_DATASET",
                    tables.revision.c.status == "Published",
                ).order_by(tables.revision.c.revision.desc()).limit(1)
            )
            if dataset_ref is None:
                reject(422, "HARNESS_DATASET_UNAVAILABLE", "目标评估集缺少有效发布版本")
            dataset_source = assets.read_published_in_transaction(
                connection, authorized(dataset_ref, "asset_revision.read"),
                dataset_ref, "EVALUATION_DATASET",
            )
            dataset = EvaluationDatasetDefinition.model_validate(dataset_source.content.content)
            source = assets.get_content_in_transaction(
                connection, authorized(body.reviewed_input_ref, "asset_content.read"),
                body.reviewed_input_ref, expected_kind="EVALUATION_SAMPLE_INPUT",
            )
            sample = EvaluationSampleInput.model_validate(source.content)
            if (
                sample.project_id != dataset.project_id
                or sample.retention_policy_id != dataset.retention_policy_id
                or sample.input.text != row["sanitized_input_preview"]
                or sample.input.resource_ids
                or sample.input.variables
                or sanitize(sample.input.model_dump(mode="json"))
                != sample.input.model_dump(mode="json")
            ):
                reject(422, "CANDIDATE_REVIEW_INPUT_CHANGED", "输入需匹配脱敏预览及项目保留规则")
            sample_set_source = assets.read_published_in_transaction(
                connection, authorized(dataset.source_set_ref, "asset_revision.read"),
                dataset.source_set_ref, "EVALUATION_SAMPLE_SET",
            )
            sample_set = EvaluationSampleSet.model_validate(sample_set_source.content.content)
            new_sample = GoldenTaskSample(
                environment_id=context.environment_id, organization_id=context.organization_id,
                sample_id=candidate_id, source_ref=sample.source_ref,
                license_ref=sample.license_ref, source_version=sample.source_version,
                input_ref=body.reviewed_input_ref, expected_evidence_ids=[],
                expected_business_rule=body.expected_behavior, actor_scope=sample_set.scope_ref,
                risk_class="ONLINE_REVIEW", annotator_id=source.created_by,
                reviewer_id=context.executor_id, evaluation_version=dataset_ref,
                required=True, source_run_id=row["source_run_id"],
            )
            set_id = sample_set_source.revision.asset_id

            def create_draft(asset_id: UUID, kind: str, document: dict) -> tuple[UUID, str]:
                authorized(asset_id, "asset_revision.create")
                command = f"harness:{candidate_id}:{key[:24]}:{kind}"
                content = assets.register_content(
                    authorized(context.organization_id, "asset_content.create"),
                    AssetContentInput(kind=kind, schema_version="1.0.0", content=document),
                    command, connection=connection,
                )
                draft = assets.create(
                    authorized(context.organization_id, "asset_revision.create"),
                    AssetRevisionCreateInput(
                        asset_id=asset_id, kind=kind, schema_version="1.0.0",
                        content_ref=content.content_id,
                        revision=_next_revision(connection, context, asset_id),
                    ),
                    command, connection=connection,
                )
                return draft.asset_revision_id, draft.revision

            set_ref, _ = create_draft(
                set_id, "EVALUATION_SAMPLE_SET", sample_set.model_copy(update={
                    "samples": [*sample_set.samples, new_sample],
                }).model_dump(mode="json"),
            )
            _, draft_revision = create_draft(
                dataset_id, "EVALUATION_DATASET",
                dataset.model_copy(update={"source_set_ref": set_ref}).model_dump(mode="json"),
            )
        updated = connection.execute(update(candidates).where(
            scope_filter(candidates, context), candidates.c.candidate_id == candidate_id,
        ).values(
            status=body.decision.value, expected_behavior=body.expected_behavior,
            version=row["version"] + 1, reviewer_id=context.executor_id,
            target_draft_revision=draft_revision,
        ).returning(*candidates.c)).mappings().one()
        return view(GoldenSampleCandidate, updated)
