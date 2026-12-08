import hashlib
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

import rfc8785
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from sqlalchemy import and_, insert, or_, select, text, update
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.content.sources import verify_source_authority
from senly.contracts.capability_models import (
    ModelVerificationInputDefinition,
    ModelVerificationProfileDefinition,
)
from senly.contracts.catalog_models import (
    ApplicationSchemaDocument,
    AssetContentInput,
    AssetContentView,
    AssetRevisionContentView,
    AssetRevisionCreateInput,
    AssetRevisionPublishInput,
    AssetRevisionView,
    AssetValidationInput,
    AssetValidationView,
    CatalogDisableInput,
    CatalogReviewInput,
    CatalogSubmitInput,
    Check,
    ItemsModel,
)
from senly.contracts.data_models import RuleValidationProfile, RuleValidationSampleSet
from senly.contracts.quality_models import (
    DatasetPurpose,
    EvaluationDatasetDefinition,
    EvaluationSampleInput,
    EvaluationSampleSet,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import PageBinding
from senly.runtime.service import request_digest

from . import tables
from .errors import AssetFailure
from .model_verification import validate_model_verification_content
from .quota_policy import validate_access_quota_content
from .workflow import WORKFLOW_KIND, WORKFLOW_SCHEMA, validate_workflow

type AssetAuthority = Callable[
    [Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
]
type TransitionInput = (
    CatalogSubmitInput | CatalogReviewInput | AssetRevisionPublishInput | CatalogDisableInput
)

QUALITY_KIND_SCHEMAS = {
    "EVALUATION_DATASET": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationDatasetDefinition",
    "EVALUATOR": "urn:senly:lld:quality:1.0.0#/$defs/EvaluatorDefinition",
    "EVALUATION_SAMPLE_INPUT": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSampleInput",
    "EVALUATION_SAMPLE_SET": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSampleSet",
    "EVALUATION_SCHEMA_RULE": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSchemaRule",
    "EVALUATION_WORKFLOW_RULE": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationWorkflowRule",
    "EVALUATION_FEEDBACK_RULE": (
        "urn:senly:lld:quality:1.0.0#/$defs/EvaluationFeedbackRuleDefinition"
    ),
}

KIND_SCHEMAS = {
    **QUALITY_KIND_SCHEMAS,
    WORKFLOW_KIND: WORKFLOW_SCHEMA,
    "APPLICATION_SCHEMA": "urn:senly:lld:catalog:1.0.0#/$defs/ApplicationSchemaDocument",
    "ACCESS_QUOTA_POLICY": "urn:senly:lld:capabilities:1.0.0#/$defs/AccessQuotaPolicyDefinition",
    "ACCESS_GRANT_VERIFY_PROFILE": (
        "urn:senly:lld:capabilities:1.0.0#/$defs/AccessGrantVerificationProfile"
    ),
    "MODEL_VERIFICATION_PROFILE": (
        "urn:senly:lld:capabilities:1.0.0#/$defs/ModelVerificationProfileDefinition"
    ),
    "MODEL_VERIFICATION_INPUT": (
        "urn:senly:lld:capabilities:1.0.0#/$defs/ModelVerificationInputDefinition"
    ),
    "RULE_VALIDATION_PROFILE": "urn:senly:lld:data:1.0.0#/$defs/RuleValidationProfile",
    "RULE_VALIDATION_SAMPLE_SET": "urn:senly:lld:data:1.0.0#/$defs/RuleValidationSampleSet",
    "PERMISSION_SET": "urn:senly:lld:identity:1.0.0#/$defs/PermissionSetDefinition",
    "SEPARATION_POLICY": "urn:senly:lld:identity:1.0.0#/$defs/SeparationPolicyDefinition",
    "SKILL": "urn:senly:lld:assets:1.0.0#/$defs/SkillDefinition",
    "CONTEXT_PROFILE": "urn:senly:lld:assets:1.0.0#/$defs/ContextProfileDefinition",
    "ARTIFACT": "urn:senly:lld:assets:1.0.0#/$defs/ArtifactDefinition",
}


def parameters(context: TrustedExecutionContext) -> dict[str, UUID]:
    return {
        "environment_id": context.environment_id,
        "organization_id": context.organization_id,
    }


def scope(connection: Connection, context: TrustedExecutionContext) -> None:
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id', :environment_id, true), "
            "set_config('senly.organization_id', :organization_id, true), "
            "set_config('TimeZone', 'UTC', true)"
        ),
        {key: str(value) for key, value in parameters(context).items()},
    )


def within(table: Any, context: TrustedExecutionContext) -> Any:
    return and_(
        table.c.environment_id == context.environment_id,
        table.c.organization_id == context.organization_id,
    )


def require_authority(context: TrustedExecutionContext, resource: UUID, action: str) -> None:
    if context.resource_id != resource or context.action != action:
        raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "当前授权与资产及操作不一致")


class AssetService:
    def __init__(
        self,
        engine: Engine,
        schemas: SchemaRegistry,
        authorize: AssetAuthority,
        *,
        kind_schemas: Mapping[str, str] | None = None,
    ) -> None:
        self.engine = engine
        self.schemas = schemas
        self.authorize = authorize
        self.kind_schemas = {**KIND_SCHEMAS, **({} if kind_schemas is None else kind_schemas)}
        schemas.require_schema_references(self.kind_schemas.values())

    def _current(self, connection: Connection, context: TrustedExecutionContext) -> None:
        current = self.authorize(connection, context, context.resource_id, context.action)
        if current.model_copy(update={"checked_at": context.checked_at}) != context:
            raise AssetFailure(409, "ASSET_AUTHORITY_CHANGED", "当前资产授权已经变化")

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> None:
        scope(connection, context)
        self._current(connection, context)

    def _command(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        body: dict[str, Any],
    ) -> tuple[str, UUID | None]:
        if not 1 <= len(key) <= 128:
            raise AssetFailure(422, "INVALID_ASSET_INPUT", "请求标识长度需要在1至128之间")
        digest = request_digest({"purpose": context.purpose, "body": body})
        lock = [*map(str, parameters(context).values()), str(context.executor_id), operation, key]
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": "|".join(lock)},
        )
        existing = (
            connection.execute(
                select(tables.command).where(
                    within(tables.command, context),
                    tables.command.c.principal_id == context.executor_id,
                    tables.command.c.operation == operation,
                    tables.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing is None:
            return digest, None
        if existing["request_digest"] != digest:
            raise AssetFailure(409, "IDEMPOTENCY_CONFLICT", "原请求标识对应不同内容")
        return digest, existing["resource_id"]

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
        resource_id: UUID,
    ) -> None:
        connection.execute(
            insert(tables.command).values(
                **parameters(context),
                principal_id=context.executor_id,
                operation=operation,
                idempotency_key=key,
                request_digest=digest,
                resource_id=resource_id,
                created_at=datetime.now(UTC),
            )
        )

    def _content(
        self, connection: Connection, context: TrustedExecutionContext, content_id: UUID,
        *, expected_kind: str | None = None,
    ) -> AssetContentView:
        row = (
            connection.execute(
                select(tables.content).where(
                    within(tables.content, context), tables.content.c.content_id == content_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AssetFailure(404, "ASSET_CONTENT_UNAVAILABLE", "当前范围没有对应资产正文")
        result = AssetContentView.model_validate(dict(row))
        if expected_kind is not None and result.kind != expected_kind:
            raise AssetFailure(409, "ASSET_CONTENT_KIND_MISMATCH", "正文类别与引用要求不一致")
        checksum = hashlib.sha256(rfc8785.dumps(result.content)).hexdigest()
        if checksum != result.checksum:
            raise AssetFailure(409, "ASSET_CONTENT_CHANGED", "资产正文摘要与登记版本不一致")
        if result.kind in QUALITY_KIND_SCHEMAS and result.content["project_id"] is not None:
            self._require_quality_project(connection, context, UUID(result.content["project_id"]))
        if result.kind == "EVALUATION_SAMPLE_INPUT":
            self._verify_sample_source(
                connection, context, EvaluationSampleInput.model_validate(result.content),
            )
        if result.kind == "EVALUATION_SAMPLE_SET":
            self._verify_evaluation_samples(
                connection, context, EvaluationSampleSet.model_validate(result.content),
            )
        return result

    @staticmethod
    def _verify_sample_source(
        connection: Connection, context: TrustedExecutionContext, sample: EvaluationSampleInput,
    ) -> None:
        authority = connection.execute(text("""
            SELECT acl_version FROM content.source_current
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND source_id=:source_id AND source_version=:source_version AND active FOR SHARE
        """), {
            **parameters(context), "source_id": sample.source_ref,
            "source_version": sample.source_version,
        }).scalar_one_or_none()
        if authority is None:
            raise AssetFailure(403, "QUALITY_SAMPLE_SOURCE_DENIED", "评估输入的来源版本当前不可用")
        verify_source_authority(connection, context, {
            "source_id": sample.source_ref, "source_version": sample.source_version,
            "acl_version": authority, "license_ref": sample.license_ref,
            "retention_policy_id": sample.retention_policy_id,
        })

    def _verify_evaluation_samples(
        self, connection: Connection, context: TrustedExecutionContext,
        sample_set: EvaluationSampleSet,
    ) -> None:
        if len({item.sample_id for item in sample_set.samples}) != len(sample_set.samples):
            raise AssetFailure(422, "QUALITY_SAMPLE_DUPLICATE", "固定集合包含重复样本编号")
        for sample in sample_set.samples:
            if (sample.environment_id, sample.organization_id) != (
                context.environment_id, context.organization_id,
            ):
                raise AssetFailure(403, "QUALITY_SAMPLE_SCOPE_DENIED", "样本超出当前环境或组织")
            if (
                sample_set.purpose is DatasetPurpose.INDEPENDENT_ACCEPTANCE
                and sample.annotator_id == sample.reviewer_id
            ):
                raise AssetFailure(
                    422, "QUALITY_SAMPLE_REVIEW_REQUIRED", "独立验收样本需要独立复核人",
                )
            authority = self._dependency_authority(
                connection, context, sample.input_ref, "asset_content.read",
            )
            source = self._content(
                connection, authority, sample.input_ref, expected_kind="EVALUATION_SAMPLE_INPUT",
            )
            original = EvaluationSampleInput.model_validate(source.content)
            if (
                original.project_id, original.source_ref, original.source_version,
                original.license_ref, original.retention_policy_id,
            ) != (
                sample_set.project_id, sample.source_ref, sample.source_version, sample.license_ref,
                sample_set.retention_policy_id,
            ):
                raise AssetFailure(
                    409, "QUALITY_SAMPLE_INPUT_CHANGED", "样本与原输入或来源许可不一致",
                )

    def _require_quality_project(
        self, connection: Connection, context: TrustedExecutionContext, project_id: UUID,
    ) -> None:
        current = self.authorize(connection, context, project_id, "project.read")
        require_authority(current, project_id, "project.read")
        if (
            current.environment_id, current.organization_id, current.purpose,
            current.executor_id, current.initiator_id,
        ) != (
            context.environment_id, context.organization_id, context.purpose,
            context.executor_id, context.initiator_id,
        ):
            raise AssetFailure(403, "QUALITY_PROJECT_DENIED", "评估资产超出当前项目授权")
        exists = connection.execute(
            text("SELECT assets.quality_project_exists(:project,:purpose)"),
            {"project": project_id, "purpose": context.purpose},
        ).scalar_one()
        if not exists:
            raise AssetFailure(404, "QUALITY_PROJECT_UNAVAILABLE", "当前用途没有对应评估项目")

    def register_content(
        self, context: TrustedExecutionContext, body: AssetContentInput, key: str,
        *, connection: Connection | None = None,
    ) -> AssetContentView:
        require_authority(context, context.organization_id, "asset_content.create")
        if body.schema_version != "1.0.0" or body.kind not in self.kind_schemas:
            raise AssetFailure(422, "UNREGISTERED_ASSET_SCHEMA", "资产类别或Schema版本尚未登记")
        schema_ref = self.kind_schemas[body.kind]
        error = self.schemas.reference_error(schema_ref, body.content)
        if error is not None:
            path = list(error.absolute_path)
            if (
                body.kind == WORKFLOW_KIND and error.validator == "enum" and len(path) == 3
                and path[0] == "nodes" and path[2] == "kind" and isinstance(path[1], int)
            ):
                raise AssetFailure(
                    422, "WORKFLOW_NODE_UNREGISTERED", f"节点列表第 {path[1] + 1} 项的类型未登记",
                )
            raise AssetFailure(422, "INVALID_ASSET_INPUT", "资产内容不满足登记的Schema")
        if body.kind == WORKFLOW_KIND:
            validate_workflow(body.content, complete=False)
        if body.kind == "APPLICATION_SCHEMA":
            schema = ApplicationSchemaDocument.model_validate(body.content).schema_
            meta_schema = cast(dict[str, Any], Draft202012Validator.META_SCHEMA)
            if isinstance(schema, dict) and schema.get("$schema", meta_schema["$id"]) != (
                meta_schema["$id"]
            ):
                raise AssetFailure(
                    422, "APPLICATION_SCHEMA_DIALECT", "应用需要 JSON Schema 2020-12",
                )
            validator = cast(Validator, Draft202012Validator(meta_schema))
            if not validator.is_valid(schema):
                raise AssetFailure(422, "APPLICATION_SCHEMA_INVALID", "应用 Schema 定义无效")
        encoded = rfc8785.dumps(body.content)
        if len(encoded) > 2 * 1024 * 1024:
            raise AssetFailure(413, "ASSET_CONTENT_TOO_LARGE", "资产正文超过当前接口容量")
        if connection is not None and not connection.in_transaction():
            raise ValueError("登记资产需要调用方当前事务")
        with self.engine.begin() if connection is None else nullcontext(connection) as connection:
            self._scope(connection, context)
            if body.kind in QUALITY_KIND_SCHEMAS and body.content["project_id"] is not None:
                self._require_quality_project(connection, context, UUID(body.content["project_id"]))
            digest, original = self._command(
                connection, context, "asset_content.create", key, body.model_dump(mode="json")
            )
            if original is not None:
                return self._content(connection, context, original)
            result = AssetContentView(
                **parameters(context),
                content_id=uuid4(),
                kind=body.kind,
                schema_version=body.schema_version,
                schema_ref=schema_ref,
                content=body.content,
                checksum=hashlib.sha256(encoded).hexdigest(),
                created_at=datetime.now(UTC),
                created_by=context.executor_id,
            )
            connection.execute(insert(tables.content).values(**result.model_dump()))
            self._remember(
                connection, context, "asset_content.create", key, digest, result.content_id
            )
            return self._content(connection, context, result.content_id)

    def get_content(self, context: TrustedExecutionContext, content_id: UUID) -> AssetContentView:
        with self.engine.begin() as connection:
            return self.get_content_in_transaction(connection, context, content_id)

    def get_content_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext, content_id: UUID,
        *, expected_kind: str | None = None,
    ) -> AssetContentView:
        if not connection.in_transaction():
            raise ValueError("资产正文读取需要调用方当前事务")
        require_authority(context, content_id, "asset_content.read")
        self._scope(connection, context)
        return self._content(connection, context, content_id, expected_kind=expected_kind)

    def _revision(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        revision_id: UUID,
        *,
        lock: bool = False,
    ) -> RowMapping:
        query = select(tables.revision).where(
            within(tables.revision, context), tables.revision.c.asset_revision_id == revision_id
        )
        if lock:
            query = query.with_for_update()
        row = connection.execute(query).mappings().one_or_none()
        if row is None:
            raise AssetFailure(404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有对应资产版本")
        if row["kind"] in QUALITY_KIND_SCHEMAS and row["project_id"] is not None:
            self._require_quality_project(connection, context, row["project_id"])
        return row

    def _view(self, row: RowMapping) -> AssetRevisionView:
        values = dict(row)
        values.pop("project_id")
        values["revision"] = str(row["revision"])
        values["version"] = str(row["version"])
        return AssetRevisionView.model_validate(values)

    def revision_view(self, row: RowMapping) -> AssetRevisionView:
        return self._view(row)

    def create(
        self, context: TrustedExecutionContext, body: AssetRevisionCreateInput, key: str,
        *, connection: Connection | None = None,
    ) -> AssetRevisionView:
        require_authority(context, context.organization_id, "asset_revision.create")
        if connection is not None and not connection.in_transaction():
            raise ValueError("创建修订需要调用方当前事务")
        with self.engine.begin() if connection is None else nullcontext(connection) as connection:
            self._scope(connection, context)
            digest, original = self._command(
                connection, context, "asset_revision.create", key, body.model_dump(mode="json")
            )
            if original is not None:
                return self._view(self._revision(connection, context, original))
            source = self._content(connection, context, body.content_ref)
            if source.kind != body.kind or source.schema_version != body.schema_version:
                raise AssetFailure(422, "ASSET_CONTENT_KIND_MISMATCH", "正文类别或版本与资产不一致")
            project_id = (
                UUID(source.content["project_id"])
                if source.kind in QUALITY_KIND_SCHEMAS and source.content["project_id"] is not None
                else None
            )
            asset_id = uuid4() if body.asset_id is None else body.asset_id
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": "|".join([*map(str, parameters(context).values()), str(asset_id)])},
            )
            previous = (
                connection.execute(
                    select(tables.revision)
                    .where(within(tables.revision, context), tables.revision.c.asset_id == asset_id)
                    .order_by(tables.revision.c.revision.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            expected_revision = 1 if previous is None else previous["revision"] + 1
            if int(body.revision) != expected_revision or (
                previous is not None and previous["kind"] != body.kind
            ):
                raise AssetFailure(409, "ASSET_REVISION_CONFLICT", "资产类别或下一版本不一致")
            if previous is not None and previous["kind"] == WORKFLOW_KIND and (
                previous["project_id"] is not None
            ):
                raise AssetFailure(409, "ASSET_SCOPE_CONFLICT", "项目工作流由应用草稿入口写入")
            if (
                source.kind in QUALITY_KIND_SCHEMAS and previous is not None
                and previous["project_id"] != project_id
            ):
                raise AssetFailure(409, "ASSET_SCOPE_CONFLICT", "资产修订必须保留原项目范围")
            now = datetime.now(UTC)
            revision_id = uuid4()
            connection.execute(
                insert(tables.revision).values(
                    **parameters(context),
                    asset_revision_id=revision_id,
                    asset_id=asset_id,
                    revision=int(body.revision),
                    project_id=project_id,
                    kind=body.kind,
                    schema_version=body.schema_version,
                    content_ref=body.content_ref,
                    checksum=source.checksum,
                    status="Draft",
                    review_state="Draft",
                    version=1,
                    created_at=now,
                    created_by=context.executor_id,
                    updated_at=now,
                )
            )
            self._remember(connection, context, "asset_revision.create", key, digest, revision_id)
            return self._view(self._revision(connection, context, revision_id))

    def get(self, context: TrustedExecutionContext, revision_id: UUID) -> AssetRevisionView:
        require_authority(context, revision_id, "asset_revision.read")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            return self._view(self._revision(connection, context, revision_id))

    def list_rows(
        self,
        context: TrustedExecutionContext,
        resource: str,
        filters: dict[str, Any],
        limit: int,
        as_of: datetime,
        page: PageBinding | None,
    ) -> list[RowMapping]:
        options = {
            "content": (tables.content, tables.content.c.content_id, "asset_content.read"),
            "revision": (
                tables.revision,
                tables.revision.c.asset_revision_id,
                "asset_revision.read",
            ),
        }
        table, identifier, action = options[resource]
        require_authority(context, context.organization_id, action)
        query = select(table).where(within(table, context), table.c.created_at <= as_of)
        for name, value in filters.items():
            if value is not None:
                query = query.where(table.c[name] == value)
        if page is not None:
            query = query.where(
                or_(
                    table.c.created_at < page.created_at,
                    and_(table.c.created_at == page.created_at, identifier < page.run_id),
                )
            )
        query = query.order_by(table.c.created_at.desc(), identifier.desc()).limit(limit + 1)
        with self.engine.begin() as connection:
            self._scope(connection, context)
            return list(connection.execute(query).mappings())

    def read_published(
        self, context: TrustedExecutionContext, revision_id: UUID, expected_kind: str
    ) -> AssetRevisionContentView:
        with self.engine.begin() as connection:
            scope(connection, context)
            return self.read_published_in_transaction(
                connection, context, revision_id, expected_kind
            )

    def read_published_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        revision_id: UUID,
        expected_kind: str | frozenset[str],
    ) -> AssetRevisionContentView:
        if not connection.in_transaction():
            raise ValueError("资产读取需要调用方当前事务")
        require_authority(context, revision_id, "asset_revision.read")
        current = connection.execute(
            text(
                "SELECT current_setting('senly.environment_id',true),"
                "current_setting('senly.organization_id',true)"
            )
        ).one()
        if current != (str(context.environment_id), str(context.organization_id)):
            raise AssetFailure(403, "ASSET_SCOPE_DENIED", "调用方事务范围与当前授权不一致")
        self._current(connection, context)
        row = (
            connection.execute(
                select(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.asset_revision_id == revision_id,
                )
                .with_for_update(read=True)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AssetFailure(404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有对应资产版本")
        kinds = {expected_kind} if isinstance(expected_kind, str) else expected_kind
        if row["status"] != "Published" or row["kind"] not in kinds:
            raise AssetFailure(409, "ASSET_NOT_PUBLISHED", "资产当前状态或类别不满足使用条件")
        source = self._content(connection, context, row["content_ref"])
        if source.checksum != row["checksum"] or source.kind != row["kind"]:
            raise AssetFailure(409, "ASSET_CONTENT_CHANGED", "资产正文与固定版本不一致")
        dependencies = self._evaluation(connection, context, row)["dependency_versions"]
        self.require_published_dependencies(connection, context, dependencies)
        self._bound_input_dependency(connection, context, source, dependencies)
        return AssetRevisionContentView(revision=self._view(row), content=source)

    def read_published_dependency_in_transaction(
        self, connection: Connection, context: TrustedExecutionContext,
        asset_id: UUID, version: str, expected_kind: str,
    ) -> AssetRevisionContentView:
        authority = self._dependency_authority(connection, context, asset_id, "asset_revision.read")
        revision_id = connection.execute(select(tables.revision.c.asset_revision_id).where(
            within(tables.revision, authority), tables.revision.c.asset_id == asset_id,
            tables.revision.c.revision == int(version),
        )).scalar_one_or_none()
        if revision_id is None:
            raise AssetFailure(404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有对应资产版本")
        current = self._dependency_authority(
            connection, context, revision_id, "asset_revision.read",
        )
        return self.read_published_in_transaction(connection, current, revision_id, expected_kind)

    def require_revision_dependency(
        self, connection: Connection, context: TrustedExecutionContext,
        revision: AssetRevisionView, dependency_id: UUID, version: str,
    ) -> None:
        current = self._dependency_authority(
            connection, context, revision.asset_revision_id, "asset_revision.read",
        )
        evaluation = self._evaluation(connection, current, revision.model_dump())
        if not any(
            UUID(item["resource_id"]) == dependency_id and str(item["version"]) == version
            for item in evaluation["dependency_versions"]
        ):
            raise AssetFailure(409, "ASSET_DEPENDENCY_MISMATCH", "发布资产未固定所需的依赖修订")

    def _bound_input_dependency(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        source: AssetContentView,
        dependencies: list[dict[str, Any]],
    ) -> None:
        if source.kind == "EVALUATION_DATASET":
            self._verify_dataset_sample_set(
                connection, context, EvaluationDatasetDefinition.model_validate(source.content),
                dependencies,
            )
            return
        if source.kind == "MODEL_VERIFICATION_PROFILE":
            profile = ModelVerificationProfileDefinition.model_validate(source.content)
            input_ref = profile.input_ref
            input_kind = "MODEL_VERIFICATION_INPUT"
            missing_dependency = "MODEL_INPUT_DEPENDENCY_REQUIRED"
        elif source.kind == "RULE_VALIDATION_PROFILE":
            profile = RuleValidationProfile.model_validate(source.content)
            input_ref = profile.sample_set_ref
            input_kind = "RULE_VALIDATION_SAMPLE_SET"
            missing_dependency = "RULE_SAMPLE_DEPENDENCY_REQUIRED"
        else:
            return
        authority = self._dependency_authority(
            connection, context, input_ref, "asset_revision.read"
        )
        published = self.read_published_in_transaction(connection, authority, input_ref, input_kind)
        if not any(
            item["resource_id"] == str(published.revision.asset_id)
            and str(item["version"]) == published.revision.revision
            for item in dependencies
        ):
            raise AssetFailure(
                409, missing_dependency, "验证配置没有固定输入资产版本"
            )
        if isinstance(profile, RuleValidationProfile):
            sample = RuleValidationSampleSet.model_validate(published.content.content)
            if (
                profile.sample_set_checksum != published.content.checksum
                or profile.rule_id != sample.rule_id
                or profile.rule_revision != sample.rule_revision
                or profile.scope_ref != sample.scope_ref
                or profile.purpose != sample.purpose
                or profile.purpose != context.purpose
            ):
                raise AssetFailure(
                    409, "RULE_SAMPLE_BINDING_CHANGED", "规则验证配置与原样本集合不一致"
                )
            self._rule_validation_target(connection, context, profile)
            return
        definition = ModelVerificationInputDefinition.model_validate(published.content.content)
        if (
            profile.input_checksum != published.content.checksum
            or profile.purpose != definition.purpose
            or profile.configuration.data_policy_ref != definition.data_policy_ref
            or profile.configuration.retention_policy_id != definition.retention_policy_id
        ):
            raise AssetFailure(409, "MODEL_INPUT_BINDING_CHANGED", "验证配置与输入摘要或政策不一致")

    def _verify_dataset_sample_set(
        self, connection: Connection, context: TrustedExecutionContext,
        dataset: EvaluationDatasetDefinition, dependencies: list[dict[str, Any]],
    ) -> None:
        authority = self._dependency_authority(
            connection, context, dataset.source_set_ref, "asset_revision.read",
        )
        published = self.read_published_in_transaction(
            connection, authority, dataset.source_set_ref, "EVALUATION_SAMPLE_SET",
        )
        if not any(
            item["resource_id"] == str(published.revision.asset_id)
            and str(item["version"]) == published.revision.revision for item in dependencies
        ):
            raise AssetFailure(409, "QUALITY_SAMPLE_SET_NOT_PINNED", "评估集需要固定原样本集合修订")
        sample_set = EvaluationSampleSet.model_validate(published.content.content)
        fields = {
            "project_id", "purpose", "scope_ref", "purpose_approval_ref", "retention_policy_id",
            "source_time_partition_ref", "leakage_check_ref",
        }
        if dataset.model_dump(include=fields) != sample_set.model_dump(include=fields):
            raise AssetFailure(
                409, "QUALITY_SAMPLE_SET_CHANGED", "评估集与原样本集合范围或政策不一致",
            )

    def _rule_validation_target(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        profile: RuleValidationProfile,
    ) -> None:
        self._dependency_authority(connection, context, profile.rule_id, "business_rule.read")
        definition = connection.scalar(
            text("""
                SELECT definition FROM ontology.rule_definition
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND rule_id=:rule_id AND version=:revision AND status<>'Disabled'
            """),
            {
                "environment_id": str(context.environment_id),
                "organization_id": str(context.organization_id),
                "rule_id": str(profile.rule_id),
                "revision": int(profile.rule_revision),
            },
        )
        if definition is None or parameter_digest(definition) != profile.definition_sha256:
            raise AssetFailure(409, "RULE_PROFILE_RULE_CHANGED", "规则版本或定义摘要已变更")

    def _dependency_authority(
        self, connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
    ) -> TrustedExecutionContext:
        authority = self.authorize(connection, context, resource, action)
        require_authority(authority, resource, action)
        if (
            parameters(authority) != parameters(context)
            or authority.purpose != context.purpose
            or authority.executor_id != context.executor_id
            or authority.initiator_id != context.initiator_id
        ):
            raise AssetFailure(403, "DEPENDENCY_SCOPE_DENIED", "依赖授权与当前范围及用途不一致")
        return authority

    def require_published_dependencies(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        dependencies: list[dict[str, Any]],
    ) -> None:
        if not self.published_dependencies_available(connection, context, dependencies):
            raise AssetFailure(409, "ASSET_DEPENDENCY_UNAVAILABLE", "固定依赖尚未发布或已经停用")

    def published_dependencies_available(
        self, connection: Connection, context: TrustedExecutionContext,
        dependencies: list[dict[str, Any]],
    ) -> bool:
        ids = [item["resource_id"] for item in dependencies]
        if len(ids) != len(set(ids)):
            raise AssetFailure(422, "DUPLICATE_ASSET_DEPENDENCY", "同一资产只能固定一个依赖版本")
        for dependency in dependencies:
            resource_id = UUID(str(dependency["resource_id"]))
            authority = self.authorize(connection, context, resource_id, "asset_revision.read")
            require_authority(authority, resource_id, "asset_revision.read")
            if (
                parameters(authority) != parameters(context)
                or authority.purpose != context.purpose
                or authority.executor_id != context.executor_id
                or authority.initiator_id != context.initiator_id
            ):
                raise AssetFailure(403, "DEPENDENCY_SCOPE_DENIED", "依赖授权与当前范围及用途不一致")
            row = (
                connection.execute(
                    select(tables.revision)
                    .where(
                        within(tables.revision, context),
                        tables.revision.c.asset_id == resource_id,
                        tables.revision.c.revision == int(dependency["version"]),
                    )
                    .with_for_update(read=True)
                )
                .mappings()
                .one_or_none()
            )
            if row is None or row["status"] != "Published":
                return False
        return True

    def _evaluation(
        self, connection: Connection, context: TrustedExecutionContext,
        row: RowMapping | dict[str, Any],
    ) -> RowMapping:
        result = (
            connection.execute(
                select(tables.validation).where(
                    within(tables.validation, context),
                    tables.validation.c.validation_id == row["evaluation_ref"],
                    tables.validation.c.asset_revision_id == row["asset_revision_id"],
                    tables.validation.c.checksum == row["checksum"],
                    tables.validation.c.passed.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if result is None:
            raise AssetFailure(409, "ASSET_VALIDATION_REQUIRED", "资产缺少当前正文的有效校验结果")
        return result

    def _expected(self, row: RowMapping, expected: str, revision: str) -> None:
        if str(row["version"]) != expected or str(row["revision"]) != revision:
            raise AssetFailure(409, "ASSET_VERSION_CONFLICT", "当前资产版本已经变化")

    def validate(
        self,
        context: TrustedExecutionContext,
        revision_id: UUID,
        body: AssetValidationInput,
        expected: str,
        key: str,
    ) -> AssetValidationView:
        require_authority(context, revision_id, "asset_revision.validate")
        operation = f"asset_revision.validate:{revision_id}"
        with self.engine.begin() as connection:
            self._scope(connection, context)
            digest, original = self._command(
                connection,
                context,
                operation,
                key,
                {"expected": expected, **body.model_dump(mode="json")},
            )
            if original is not None:
                row = (
                    connection.execute(
                        select(tables.validation).where(
                            within(tables.validation, context),
                            tables.validation.c.validation_id == original,
                        )
                    )
                    .mappings()
                    .one()
                )
                return AssetValidationView.model_validate(dict(row))
            row = self._revision(connection, context, revision_id, lock=True)
            self._expected(row, expected, body.revision)
            if row["status"] not in {"Draft", "ReviewPending"} or row["review_state"] == "Approved":
                raise AssetFailure(409, "ASSET_STATE_CONFLICT", "当前资产状态不能执行草稿校验")
            source = self._content(connection, context, row["content_ref"])
            self.schemas.validate_reference(source.schema_ref, source.content)
            dependencies = [item.model_dump(mode="json") for item in body.dependency_versions]
            self.require_published_dependencies(connection, context, dependencies)
            self._semantic_checks(source)
            self._bound_input_dependency(connection, context, source, dependencies)
            result = AssetValidationView(
                **parameters(context),
                validation_id=uuid4(),
                asset_revision_id=revision_id,
                checksum=source.checksum,
                checks=[
                    Check(name)
                    for name in (
                        "JSON_SCHEMA",
                        "CONTENT_DIGEST",
                        "SEMANTIC_RULES",
                        "CURRENT_DEPENDENCIES",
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
                    dependency_versions=dependencies,
                )
            )
            connection.execute(
                update(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.asset_revision_id == revision_id,
                )
                .values(
                    evaluation_ref=result.validation_id,
                    version=row["version"] + 1,
                    updated_at=result.created_at,
                )
            )
            self._remember(connection, context, operation, key, digest, result.validation_id)
            return result

    def _semantic_checks(self, source: AssetContentView) -> None:
        if source.kind == WORKFLOW_KIND:
            validate_workflow(source.content, complete=True)
        if source.kind == "ACCESS_QUOTA_POLICY":
            validate_access_quota_content(source)
        if source.kind in {"MODEL_VERIFICATION_PROFILE", "MODEL_VERIFICATION_INPUT"}:
            validate_model_verification_content(source)
        if source.kind == "PERMISSION_SET":
            entries = source.content["entries"]
            for entry in entries:
                start = datetime.fromisoformat(entry["valid_from"])
                end = datetime.fromisoformat(entry["expires_at"])
                if start >= end:
                    raise AssetFailure(422, "INVALID_PERMISSION_PERIOD", "权限条目的有效区间无效")
        if source.kind == "SEPARATION_POLICY":
            ids = [rule["rule_id"] for rule in source.content["rules"]]
            if len(ids) != len(set(ids)):
                raise AssetFailure(422, "DUPLICATE_SEPARATION_RULE", "职责规则编号存在重复")
        if source.kind == "CONTEXT_PROFILE" and (
            source.content["output_reserved_tokens"] >= source.content["max_context_tokens"]
        ):
            raise AssetFailure(422, "INVALID_CONTEXT_CAPACITY", "Context预留输出需要低于总容量")

    def transition(
        self,
        context: TrustedExecutionContext,
        revision_id: UUID,
        body: TransitionInput,
        expected: str,
        key: str,
    ) -> AssetRevisionView:
        operation = context.action
        require_authority(context, revision_id, operation)
        if operation not in {
            "asset_revision.submit",
            "asset_revision.review",
            "asset_revision.publish",
            "asset_revision.disable",
        }:
            raise AssetFailure(403, "ASSET_AUTHORITY_DENIED", "当前资产操作没有登记")
        with self.engine.begin() as connection:
            self._scope(connection, context)
            digest, original = self._command(
                connection,
                context,
                f"{operation}:{revision_id}",
                key,
                {"expected": expected, **body.model_dump(mode="json")},
            )
            if original is not None:
                return self._view(self._revision(connection, context, original))
            row = self._revision(connection, context, revision_id, lock=True)
            self._expected(row, expected, body.revision)
            decision_id = uuid4()
            values = self._transition_values(connection, context, row, body, decision_id)
            now = datetime.now(UTC)
            connection.execute(
                insert(tables.decision).values(
                    **parameters(context),
                    decision_id=decision_id,
                    asset_revision_id=revision_id,
                    operation=operation,
                    actor_id=context.executor_id,
                    expected_version=row["version"],
                    reason=body.reason,
                    evidence_refs=body.model_dump(mode="json").get("evidence_refs", []),
                    evaluation_ref=values.get("evaluation_ref", row["evaluation_ref"]),
                    dependency_versions=body.model_dump(mode="json").get("dependency_versions", []),
                    details=body.model_dump(mode="json"),
                    created_at=now,
                )
            )
            connection.execute(
                update(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.asset_revision_id == revision_id,
                )
                .values(**values, version=row["version"] + 1, updated_at=now)
            )
            self._remember(
                connection, context, f"{operation}:{revision_id}", key, digest, revision_id
            )
            return self._view(self._revision(connection, context, revision_id))

    def _transition_values(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        row: RowMapping,
        body: TransitionInput,
        decision_id: UUID,
    ) -> dict[str, Any]:
        if isinstance(body, CatalogDisableInput):
            if context.action != "asset_revision.disable" or row["status"] != "Published":
                raise AssetFailure(409, "ASSET_STATE_CONFLICT", "当前资产状态不能停用")
            if body.effective_at > datetime.now(UTC):
                raise AssetFailure(422, "ASSET_DISABLE_NOT_DUE", "资产停用需要达到计划生效时点")
            return {"status": "Disabled"}
        if isinstance(body, CatalogSubmitInput):
            if context.action != "asset_revision.submit" or row["status"] != "Draft":
                raise AssetFailure(409, "ASSET_STATE_CONFLICT", "当前资产状态不能提交审核")
            if body.evaluation_ref != row["evaluation_ref"]:
                raise AssetFailure(
                    409, "ASSET_VALIDATION_MISMATCH", "提交的校验引用与当前记录不一致"
                )
            dependencies = [item.model_dump(mode="json") for item in body.dependency_versions]
            self.require_published_dependencies(connection, context, dependencies)
            self._bound_input_dependency(
                connection,
                context,
                self._content(connection, context, row["content_ref"]),
                dependencies,
            )
            if row["kind"] == WORKFLOW_KIND or body.evaluation_ref is not None:
                self._same_dependencies(
                    body.dependency_versions, self._evaluation(connection, context, row)
                )
            return {"status": "ReviewPending", "review_state": "PendingReview"}
        evaluation = self._evaluation(connection, context, row)
        self.require_published_dependencies(connection, context, evaluation["dependency_versions"])
        self._bound_input_dependency(
            connection,
            context,
            self._content(connection, context, row["content_ref"]),
            evaluation["dependency_versions"],
        )
        if body.evaluation_ref != row["evaluation_ref"]:
            raise AssetFailure(
                409, "ASSET_VALIDATION_MISMATCH", "操作引用的校验结果与资产当前记录不一致"
            )
        if isinstance(body, CatalogReviewInput):
            if context.action != "asset_revision.review" or row["status"] != "ReviewPending":
                raise AssetFailure(409, "ASSET_STATE_CONFLICT", "当前资产状态不能执行审核")
            if body.decision.value == "REJECT":
                return {"status": "Draft", "review_state": "Rejected", "review_ref": decision_id}
            return {"review_state": "Approved", "review_ref": decision_id}
        if (
            context.action != "asset_revision.publish"
            or row["status"] != "ReviewPending"
            or row["review_state"] != "Approved"
            or body.review_ref != row["review_ref"]
        ):
            raise AssetFailure(409, "ASSET_REVIEW_REQUIRED", "资产发布缺少当前版本的有效审核")
        self._same_dependencies(body.dependency_versions, evaluation)
        return {"status": "Published", "manifest_ref": decision_id}

    def _same_dependencies(self, dependencies: list[ItemsModel], evaluation: RowMapping) -> None:
        requested = sorted((str(item.resource_id), item.version) for item in dependencies)
        checked = sorted(
            (item["resource_id"], item["version"]) for item in evaluation["dependency_versions"]
        )
        if requested != checked:
            raise AssetFailure(
                409, "ASSET_DEPENDENCIES_CHANGED", "操作的固定依赖与已校验版本不一致"
            )
