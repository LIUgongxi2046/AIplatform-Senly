from typing import Any
from uuid import UUID, uuid4

from senly.assets.revisions import AssetService
from senly.contracts.capability_models import ModelStatus
from senly.contracts.catalog_models import CatalogPublishInput
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.cp01 import ModelGateway
from senly.ontology.governance_store import lock_graph, release_blocked
from senly.quality.evaluation import EvaluationService
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import request_digest
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from .drafts import CatalogFailure
from .reviews import checked_evaluation


def verify_release_dependencies(
    connection: Connection,
    assets: AssetService,
    context: TrustedExecutionContext,
    definition: dict[str, Any],
    dependencies: list[dict[str, str]],
    model_gateway: ModelGateway | None = None,
) -> None:
    model_bindings: dict[str, str] = {}
    policy = definition.get("inference_policy")
    if isinstance(policy, dict):
        for key in ("primary_model", "standby_model"):
            item = policy.get(key)
            if isinstance(item, dict) and item.get("resource_id") and item.get("version"):
                model_bindings[str(item["resource_id"])] = str(item["version"])

    asset_dependencies: list[dict[str, str]] = []
    for dependency in dependencies:
        rid = str(dependency["resource_id"])
        ver = str(dependency["version"])
        if rid in model_bindings:
            if model_bindings[rid] != ver:
                raise CatalogFailure(409, "CATALOG_DEPENDENCIES_CHANGED", "发布模型依赖版本不一致")
            model_id = UUID(rid)
            model_ctx = assets.authorize(connection, context, model_id, "model.read")
            if model_gateway is not None:
                view = model_gateway.registry.get(model_ctx, model_id, ver)
                if view.status is not ModelStatus.Enabled:
                    raise CatalogFailure(
                        409, "CATALOG_MODEL_UNAVAILABLE", "发布依赖的模型当前未启用",
                    )
        else:
            asset_dependencies.append(dependency)

    assets.require_published_dependencies(connection, context, asset_dependencies)


class ApplicationReleases:
    def __init__(
        self, evaluations: EvaluationService, model_gateway: ModelGateway | None = None,
    ) -> None:
        self.evaluations = evaluations
        self.model_gateway = model_gateway

    def publish(
        self, context: TrustedExecutionContext, application_id: UUID, body: CatalogPublishInput,
        expected: int, key: str,
    ) -> UUID:
        if (
            (context.resource_id, context.action) != (application_id, "application.publish")
            or context.initiator_id != context.executor_id or context.delegation_id is not None
        ):
            raise PermissionError("应用发布需要获准员工本人执行")
        if body.application_id != application_id or int(body.revision) != expected:
            raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "发布范围或候选修订已经变化")
        scope = RunScope(context.environment_id, context.organization_id, UUID(int=0))
        document = body.model_dump(mode="json")
        digest = request_digest({"purpose": context.purpose, "publication": document})
        values = {
            **scope.parameters(), "application_id": application_id, "revision": expected,
            "publisher": context.executor_id, "key": key, "digest": digest,
            "purpose": context.purpose, "review_ref": body.review_ref,
            "evaluation_id": body.evaluation_id,
        }
        evaluations = self.evaluations
        with evaluations.runs.engine.begin() as connection:
            set_scope(connection, scope)
            current = evaluations.require_current(
                connection, context, application_id, "application.publish",
            )
            if current.model_copy(update={"checked_at": context.checked_at}) != context:
                raise CatalogFailure(409, "CATALOG_AUTHORITY_CHANGED", "当前发布权限已经变化")
            evaluations.require_current(connection, context, application_id, "application.read")
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {
                "key": f"application-publish:{scope.environment_id}:{scope.organization_id}:"
                       f"{context.executor_id}:{key}",
            })
            replay = connection.execute(text("""
                SELECT manifest_id,request_digest FROM catalog.release_manifest
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND published_by=:publisher AND request_key=:key
            """), values).one_or_none()
            if replay is not None and replay.request_digest != digest:
                raise CatalogFailure(409, "IDEMPOTENCY_CONFLICT", "原发布请求对应不同内容")

            candidate_id = None
            if replay is None:
                lock_graph(connection, context)
                if release_blocked(connection, context, "APPLICATION", application_id):
                    raise CatalogFailure(409, "REVALIDATION_REQUIRED", "应用上游变更需要通过复验")
                locked = connection.execute(text("""
                    SELECT manifest_id FROM catalog.lock_application_review_candidate(
                        :application_id,:revision,:purpose)
                """), values).one_or_none()
                if locked is None:
                    raise CatalogFailure(
                        409, "CATALOG_RELEASE_CANDIDATE_CHANGED", "发布候选已经变化",
                    )
                candidate_id = locked.manifest_id
            approved = connection.execute(text("""
                SELECT evaluation_result_ref FROM catalog.application_review
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND application_id=:application_id AND revision=:revision
                  AND review_id=:review_ref AND evaluation_id=:evaluation_id AND decision='APPROVE'
            """), values).one_or_none()
            if approved is None:
                raise CatalogFailure(409, "CATALOG_RELEASE_REVIEW_REQUIRED", "发布需要候选的原签核")
            evaluation, candidate, proof, _ = checked_evaluation(
                evaluations, connection, context, body.evaluation_id, application_id, expected,
                candidate_id, require_pass=True,
            )
            if proof != approved.evaluation_result_ref:
                raise CatalogFailure(
                    409, "CATALOG_RELEASE_EVIDENCE_CHANGED", "签核评估回执已经变化",
                )
            dependencies = candidate["dependency_versions"]
            if sorted(document["dependency_versions"], key=lambda item: item["resource_id"]) != (
                sorted(dependencies, key=lambda item: item["resource_id"])
            ):
                raise CatalogFailure(409, "CATALOG_DEPENDENCIES_CHANGED", "发布依赖与原候选不一致")
            verify_release_dependencies(
                connection,
                evaluations.assets,
                context,
                candidate["definition"],
                dependencies,
                model_gateway=self.model_gateway,
            )
            if replay is not None:
                return replay.manifest_id
            manifest_id = uuid4()
            published = connection.execute(text("""
                INSERT INTO catalog.release_manifest(environment_id,organization_id,application_id,
                    manifest_id,revision,dependency_versions,dependency_digest,
                    approved_evaluation_id,review_ref,definition,evaluation_dependencies,checksum,
                    published_by,reason,request_key,request_digest)
                VALUES(:environment_id,:organization_id,:application_id,:manifest_id,:revision,
                    :dependencies,:dependency_digest,:evaluation_id,:review_ref,:definition,
                    :evaluation_dependencies,:checksum,:publisher,:reason,:key,:digest)
                ON CONFLICT (environment_id,organization_id,application_id,revision) DO NOTHING
                RETURNING published_at
            """).bindparams(
                bindparam("dependencies", type_=JSONB), bindparam("definition", type_=JSONB),
                bindparam("evaluation_dependencies", type_=JSONB),
            ), {**values, "manifest_id": manifest_id, "reason": body.reason,
                "dependencies": dependencies, "definition": candidate["definition"],
                "dependency_digest": request_digest({"dependency_versions": dependencies}),
                "evaluation_dependencies": evaluation["dependency_snapshot"],
                "checksum": candidate["configuration_checksum"]}).scalar_one_or_none()
            if published is None:
                raise CatalogFailure(409, "CATALOG_RELEASE_EXISTS", "候选版本已经发布")
            connection.execute(text("""
                INSERT INTO catalog.release_pointer(environment_id,organization_id,application_id,
                    manifest_id,version,status,effective_at)
                SELECT :environment_id,:organization_id,:application_id,:manifest_id,
                       COALESCE(max(version),0)+1,'ACTIVE',:effective_at
                FROM catalog.release_pointer
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND application_id=:application_id
            """), {**values, "manifest_id": manifest_id, "effective_at": published})
            return manifest_id
