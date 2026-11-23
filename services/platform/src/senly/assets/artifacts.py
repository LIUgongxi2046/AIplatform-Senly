from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from senly.contracts.asset_models import (
    ArtifactCreateInput,
    ArtifactDefinition,
    ArtifactSourceBinding,
    ArtifactView,
    AssetStatus,
    ReviewState,
    ValidationState,
)
from senly.contracts.catalog_models import (
    AssetRevisionPublishInput,
    AssetValidationInput,
    AssetValidationView,
    CatalogReviewInput,
    Check,
)
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext

from . import records, tables
from .errors import AssetFailure
from .revisions import parameters, require_authority, within

ARTIFACT_SCHEMA = "urn:senly:lld:assets:1.0.0#/$defs/ArtifactDefinition"

type SourceResolver = Callable[
    [Connection, TrustedExecutionContext, UUID, list[UUID]], list[ArtifactSourceBinding]
]


class ArtifactService:
    def __init__(
        self,
        engine: Engine,
        schemas: SchemaRegistry,
        source_resolver: SourceResolver | None = None,
    ) -> None:
        self.engine = engine
        self.schemas = schemas
        self.source_resolver = source_resolver

    def _object(
        self, connection: Connection, context: TrustedExecutionContext, object_id: UUID
    ) -> Any:
        row = (
            connection.execute(
                text(
                    "SELECT object_id,media_type,checksum FROM content.object_content "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND object_id=:object_id"
                ),
                {
                    "environment_id": context.environment_id,
                    "organization_id": context.organization_id,
                    "object_id": object_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AssetFailure(404, "ARTIFACT_OBJECT_UNAVAILABLE", "当前范围没有对应成果文件")
        return row

    def _artifact(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        artifact_id: UUID,
        version: str | None,
    ) -> Any:
        query = select(tables.artifact_version).where(
            within(tables.artifact_version, context),
            tables.artifact_version.c.artifact_id == artifact_id,
        )
        if version is None:
            query = query.order_by(tables.artifact_version.c.artifact_version.desc()).limit(1)
        else:
            query = query.where(tables.artifact_version.c.artifact_version == int(version))
        row = connection.execute(query).mappings().one_or_none()
        if row is None:
            raise AssetFailure(404, "ARTIFACT_UNAVAILABLE", "当前范围没有对应成果版本")
        return row

    def _view(
        self, connection: Connection, context: TrustedExecutionContext, row: Any
    ) -> ArtifactView:
        revision = records.revision_row(connection, context, row["asset_revision_id"])
        state = records.read_artifact_state(connection, context, row["asset_revision_id"])
        return ArtifactView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            artifact_id=row["artifact_id"],
            version=str(revision["version"]),
            created_at=row["created_at"],
            created_by=row["created_by"],
            updated_at=revision["updated_at"],
            owner_id=row["owner_id"],
            artifact_version=str(row["artifact_version"]),
            asset_revision_id=row["asset_revision_id"],
            status=AssetStatus(revision["status"]),
            purpose=row["purpose"],
            object_ref=row["object_ref"],
            source_run_id=row["source_run_id"],
            template_ref=row["template_ref"],
            source_refs=row["source_refs"],
            media_type=row["media_type"],
            checksum=row["checksum"],
            retention_policy_id=row["retention_policy_id"],
            license_ref=row["license_ref"],
            validation_state=ValidationState(state.validation_state),
            review_state=ReviewState(state.review_state),
            review_ref=state.review_ref,
            export_result_ref=None,
            delivery_result_ref=None,
        )

    def create(
        self, context: TrustedExecutionContext, body: ArtifactCreateInput, key: str
    ) -> ArtifactView:
        require_authority(context, context.organization_id, "artifact.create")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection, context, "artifact.create", key, body.model_dump(mode="json")
            )
            if original is not None:
                row = self._artifact(connection, context, original, body.artifact_version)
                return self._view(connection, context, row)
            obj = self._object(connection, context, body.object_ref)
            if self.source_resolver is None and body.source_refs:
                raise AssetFailure(
                    503, "ARTIFACT_SOURCE_AUTHORITY_UNAVAILABLE", "成果来源授权服务尚未接入"
                )
            bindings = (
                []
                if self.source_resolver is None
                else self.source_resolver(
                    connection, context, body.source_run_id, body.source_refs
                )
            )
            artifact_id = body.artifact_id or uuid4()
            version = int(body.artifact_version)
            definition = ArtifactDefinition(
                artifact_id=artifact_id,
                artifact_version=str(version),
                object_ref=body.object_ref,
                source_run_id=body.source_run_id,
                template_ref=body.template_ref,
                source_refs=body.source_refs,
                source_bindings=bindings,
                purpose=body.purpose,
                retention_policy_id=body.retention_policy_id,
                license_ref=body.license_ref,
                media_type=obj["media_type"],
                checksum=obj["checksum"],
            )
            records.validate_definition(self.schemas, ARTIFACT_SCHEMA, definition)
            content_id, checksum = records.create_content(
                connection,
                context,
                "ARTIFACT",
                "1.0.0",
                ARTIFACT_SCHEMA,
                definition.model_dump(mode="json"),
            )
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=artifact_id,
                revision=version,
                kind="ARTIFACT",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            connection.execute(
                insert(tables.artifact_version).values(
                    **parameters(context),
                    artifact_id=artifact_id,
                    artifact_version=version,
                    asset_revision_id=revision_id,
                    object_ref=body.object_ref,
                    checksum=obj["checksum"],
                    media_type=obj["media_type"],
                    source_run_id=body.source_run_id,
                    template_ref=body.template_ref,
                    source_refs=[str(item) for item in body.source_refs],
                    purpose=body.purpose,
                    retention_policy_id=body.retention_policy_id,
                    license_ref=body.license_ref,
                    owner_id=context.executor_id,
                    created_at=datetime.now(UTC),
                    created_by=context.executor_id,
                )
            )
            records.record_artifact_state(
                connection,
                context,
                revision_id,
                records.ArtifactState(
                    validation_state="Pending", review_state="Draft", review_ref=None
                ),
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                records.AssetMetadata(
                    name=body.purpose,
                    owner_id=context.executor_id,
                    import_ref=None,
                    files=[],
                    template=None,
                    result=None,
                ),
            )
            records.remember(connection, context, "artifact.create", key, digest, artifact_id)
            return self._view(
                connection,
                context,
                self._artifact(connection, context, artifact_id, str(version)),
            )

    def get(
        self, context: TrustedExecutionContext, artifact_id: UUID, version: str | None
    ) -> ArtifactView:
        require_authority(context, artifact_id, "artifact.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = self._artifact(connection, context, artifact_id, version)
            return self._view(connection, context, row)

    def list(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        source_run_id: UUID | None,
        query: str | None,
        limit: int,
    ) -> list[ArtifactView]:
        require_authority(context, context.organization_id, "artifact.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            statement = select(tables.artifact_version).where(
                within(tables.artifact_version, context)
            )
            if source_run_id is not None:
                statement = statement.where(
                    tables.artifact_version.c.source_run_id == source_run_id
                )
            rows = list(
                connection.execute(
                    statement.order_by(tables.artifact_version.c.created_at.desc())
                ).mappings()
            )
            latest: dict[UUID, Any] = {}
            for row in rows:
                latest.setdefault(row["artifact_id"], row)
            values: list[ArtifactView] = []
            for row in latest.values():
                view = self._view(connection, context, row)
                if status is not None and view.status.value != status:
                    continue
                if query is not None and query.casefold() not in view.purpose.casefold():
                    continue
                values.append(view)
            return values[:limit]

    def validate(
        self,
        context: TrustedExecutionContext,
        artifact_id: UUID,
        body: AssetValidationInput,
        expected: str,
        key: str,
    ) -> AssetValidationView:
        require_authority(context, artifact_id, "artifact.validate")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = self._artifact(connection, context, artifact_id, None)
            revision = records.revision_row(
                connection, context, row["asset_revision_id"], lock=True
            )
            if str(revision["version"]) != expected or str(revision["revision"]) != body.revision:
                raise AssetFailure(409, "ASSET_VERSION_CONFLICT", "当前成果版本已经变化")
            digest, original = records.command(
                connection,
                context,
                f"artifact.validate:{artifact_id}",
                key,
                body.model_dump(mode="json"),
            )
            if original is not None:
                validation = (
                    connection.execute(
                        select(tables.validation).where(
                            within(tables.validation, context),
                            tables.validation.c.validation_id == original,
                        )
                    )
                    .mappings()
                    .one()
                )
                return AssetValidationView.model_validate(dict(validation))
            content = records.content_row(connection, context, revision["content_ref"])
            self.schemas.validate_reference(ARTIFACT_SCHEMA, content["content"])
            result = AssetValidationView(
                **parameters(context),
                validation_id=uuid4(),
                asset_revision_id=revision["asset_revision_id"],
                checksum=revision["checksum"],
                checks=[
                    Check(name)
                    for name in (
                        "JSON_SCHEMA",
                        "CONTENT_DIGEST",
                        "OBJECT_BINDING",
                        "SOURCE_BINDING",
                    )
                ],
                dependency_versions=body.dependency_versions,
                passed=True,
                created_at=datetime.now(UTC),
                created_by=context.executor_id,
            )
            connection.execute(
                insert(tables.validation).values(
                    **result.model_dump(mode="python", exclude={"checks", "dependency_versions"}),
                    checks=result.model_dump(mode="json")["checks"],
                    dependency_versions=[
                        item.model_dump(mode="json") for item in body.dependency_versions
                    ],
                )
            )
            connection.execute(
                update(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.asset_revision_id == revision["asset_revision_id"],
                )
                .values(
                    evaluation_ref=result.validation_id,
                    version=revision["version"] + 1,
                    updated_at=result.created_at,
                )
            )
            current_state = records.read_artifact_state(
                connection, context, revision["asset_revision_id"]
            )
            records.record_artifact_state(
                connection,
                context,
                revision["asset_revision_id"],
                records.ArtifactState(
                    validation_state="Passed",
                    review_state=current_state.review_state,
                    review_ref=current_state.review_ref,
                ),
            )
            records.remember(
                connection,
                context,
                f"artifact.validate:{artifact_id}",
                key,
                digest,
                result.validation_id,
            )
            return result

    def review(
        self,
        context: TrustedExecutionContext,
        artifact_id: UUID,
        body: CatalogReviewInput,
        expected: str,
        key: str,
    ) -> ArtifactView:
        require_authority(context, artifact_id, "artifact.review")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = self._artifact(connection, context, artifact_id, None)
            revision = records.revision_row(
                connection, context, row["asset_revision_id"], lock=True
            )
            if str(revision["version"]) != expected or str(revision["revision"]) != body.revision:
                raise AssetFailure(409, "ASSET_VERSION_CONFLICT", "当前成果版本已经变化")
            if revision["evaluation_ref"] != body.evaluation_ref:
                raise AssetFailure(409, "ASSET_VALIDATION_MISMATCH", "审核引用的校验结果不一致")
            state = records.read_artifact_state(connection, context, revision["asset_revision_id"])
            if state.validation_state != "Passed":
                raise AssetFailure(409, "ARTIFACT_VALIDATION_REQUIRED", "成果未通过格式校验")
            digest, original = records.command(
                connection,
                context,
                f"artifact.review:{artifact_id}",
                key,
                body.model_dump(mode="json"),
            )
            if original is not None:
                return self._view(connection, context, row)
            decision_id = uuid4()
            review_state = "Approved" if body.decision.value == "APPROVE" else "Rejected"
            now = datetime.now(UTC)
            connection.execute(
                insert(tables.decision).values(
                    **parameters(context),
                    decision_id=decision_id,
                    asset_revision_id=revision["asset_revision_id"],
                    operation="asset_revision.review",
                    actor_id=context.executor_id,
                    expected_version=revision["version"],
                    reason=body.reason,
                    evidence_refs=[ref.root for ref in body.evidence_refs],
                    evaluation_ref=body.evaluation_ref,
                    dependency_versions=[],
                    details=body.model_dump(mode="json"),
                    created_at=now,
                )
            )
            connection.execute(
                update(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.asset_revision_id == revision["asset_revision_id"],
                )
                .values(
                    status="ReviewPending" if review_state == "Approved" else "Draft",
                    review_state=review_state,
                    review_ref=decision_id,
                    version=revision["version"] + 1,
                    updated_at=now,
                )
            )
            records.record_artifact_state(
                connection,
                context,
                revision["asset_revision_id"],
                records.ArtifactState(
                    validation_state="Passed", review_state=review_state, review_ref=decision_id
                ),
            )
            records.remember(
                connection,
                context,
                f"artifact.review:{artifact_id}",
                key,
                digest,
                revision["asset_revision_id"],
            )
            return self._view(connection, context, row)

    def publish(
        self,
        context: TrustedExecutionContext,
        artifact_id: UUID,
        body: AssetRevisionPublishInput,
        expected: str,
        key: str,
    ) -> ArtifactView:
        require_authority(context, artifact_id, "artifact.publish")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = self._artifact(connection, context, artifact_id, None)
            revision = records.revision_row(
                connection, context, row["asset_revision_id"], lock=True
            )
            if str(revision["version"]) != expected or str(revision["revision"]) != body.revision:
                raise AssetFailure(409, "ASSET_VERSION_CONFLICT", "当前成果版本已经变化")
            if revision["review_state"] != "Approved" or revision["review_ref"] != body.review_ref:
                raise AssetFailure(409, "ASSET_REVIEW_REQUIRED", "成果交付需要当前版本的有效审核")
            if revision["evaluation_ref"] != body.evaluation_ref:
                raise AssetFailure(409, "ASSET_VALIDATION_MISMATCH", "发布引用的校验结果不一致")
            state = records.read_artifact_state(connection, context, revision["asset_revision_id"])
            if state.validation_state != "Passed":
                raise AssetFailure(409, "ARTIFACT_VALIDATION_REQUIRED", "成果未通过格式校验")
            digest, original = records.command(
                connection,
                context,
                f"artifact.publish:{artifact_id}",
                key,
                body.model_dump(mode="json"),
            )
            if original is not None:
                return self._view(connection, context, row)
            decision_id = uuid4()
            now = datetime.now(UTC)
            connection.execute(
                insert(tables.decision).values(
                    **parameters(context),
                    decision_id=decision_id,
                    asset_revision_id=revision["asset_revision_id"],
                    operation="asset_revision.publish",
                    actor_id=context.executor_id,
                    expected_version=revision["version"],
                    reason=body.reason,
                    evidence_refs=[],
                    evaluation_ref=body.evaluation_ref,
                    dependency_versions=[
                        item.model_dump(mode="json") for item in body.dependency_versions
                    ],
                    details=body.model_dump(mode="json"),
                    created_at=now,
                )
            )
            connection.execute(
                update(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.asset_revision_id == revision["asset_revision_id"],
                )
                .values(
                    status="Published",
                    manifest_ref=decision_id,
                    version=revision["version"] + 1,
                    updated_at=now,
                )
            )
            records.remember(
                connection,
                context,
                f"artifact.publish:{artifact_id}",
                key,
                digest,
                revision["asset_revision_id"],
            )
            return self._view(connection, context, row)

    def at_version(
        self, context: TrustedExecutionContext, artifact_id: UUID, version: str
    ) -> ArtifactView:
        require_authority(context, artifact_id, "artifact.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = self._artifact(connection, context, artifact_id, version)
            return self._view(connection, context, row)

    def deliverable_revision(
        self, context: TrustedExecutionContext, artifact_id: UUID, version: str
    ) -> UUID:
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = self._artifact(connection, context, artifact_id, version)
            self.ensure_deliverable(connection, context, artifact_id, version)
            return row["asset_revision_id"]

    def ensure_deliverable(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        artifact_id: UUID,
        version: str,
    ) -> None:
        row = self._artifact(connection, context, artifact_id, version)
        revision = records.revision_row(connection, context, row["asset_revision_id"])
        state = records.read_artifact_state(connection, context, row["asset_revision_id"])
        if (
            revision["status"] != "Published"
            or state.validation_state != "Passed"
            or state.review_state != "Approved"
        ):
            raise AssetFailure(409, "ARTIFACT_NOT_DELIVERABLE", "成果未完成校验与审核，不能交付")
