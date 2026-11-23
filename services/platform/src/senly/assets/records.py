import hashlib
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

import rfc8785
from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter
from sqlalchemy import insert, select, text
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.asset_models import AssetPackageFile, AssetPackageFileDescriptor
from senly.identity.models import TrustedExecutionContext
from senly.runtime.service import request_digest

from . import tables
from .errors import AssetFailure
from .revisions import parameters, scope, within


class AssetMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record: Literal["ASSET_METADATA"] = "ASSET_METADATA"
    name: str
    owner_id: UUID
    import_ref: UUID | None
    files: list[AssetPackageFile]
    template: str | None
    result: str | None


class ArtifactState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record: Literal["ARTIFACT_STATE"] = "ARTIFACT_STATE"
    validation_state: Literal["Pending", "Passed", "Failed", "Unknown"]
    review_state: Literal["Draft", "PendingReview", "Approved", "Rejected"]
    review_ref: UUID | None


METADATA_OPERATION = "asset_revision.review"
SKILL_FILE_INVENTORY = TypeAdapter(list[AssetPackageFileDescriptor])


def command(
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


def remember(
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


def record_metadata(
    connection: Connection,
    context: TrustedExecutionContext,
    revision_id: UUID,
    metadata: AssetMetadata,
) -> None:
    connection.execute(
        insert(tables.decision).values(
            **parameters(context),
            decision_id=uuid4(),
            asset_revision_id=revision_id,
            operation=METADATA_OPERATION,
            actor_id=context.executor_id,
            expected_version=1,
            reason="资产登记元数据",
            evidence_refs=[],
            evaluation_ref=None,
            dependency_versions=[],
            details=metadata.model_dump(mode="json"),
            created_at=datetime.now(UTC),
        )
    )


def read_metadata(
    connection: Connection, context: TrustedExecutionContext, revision_id: UUID
) -> AssetMetadata:
    row = (
        connection.execute(
            select(tables.decision)
            .where(
                within(tables.decision, context),
                tables.decision.c.asset_revision_id == revision_id,
                tables.decision.c.details["record"].astext == "ASSET_METADATA",
            )
            .order_by(tables.decision.c.created_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise AssetFailure(409, "ASSET_METADATA_MISSING", "资产缺少登记的说明与负责人")
    return AssetMetadata.model_validate(row["details"])


def _read_skill_package(
    connection: Connection,
    context: TrustedExecutionContext,
    revision_id: UUID,
    path: str | None,
) -> JsonValue:
    return connection.scalar(
        text("""
            SELECT assets.read_published_skill_package(
                :environment_id, :organization_id, :revision_id, :path
            )
        """),
        {**parameters(context), "revision_id": revision_id, "path": path},
    )


def read_published_skill_inventory(
    connection: Connection, context: TrustedExecutionContext, revision_id: UUID,
) -> list[AssetPackageFileDescriptor]:
    data = _read_skill_package(connection, context, revision_id, None)
    if data is None:
        raise AssetFailure(409, "ASSET_METADATA_MISSING", "已发布 Skill 缺少文件清单")
    return SKILL_FILE_INVENTORY.validate_python(data)


def read_published_skill_file(
    connection: Connection, context: TrustedExecutionContext, revision_id: UUID, path: str,
) -> AssetPackageFile:
    data = _read_skill_package(connection, context, revision_id, path)
    if data is None:
        raise AssetFailure(409, "ASSET_METADATA_MISSING", "已发布 Skill 缺少清单所列文件")
    return AssetPackageFile.model_validate(data)


def record_artifact_state(
    connection: Connection,
    context: TrustedExecutionContext,
    revision_id: UUID,
    state: ArtifactState,
) -> None:
    connection.execute(
        insert(tables.decision).values(
            **parameters(context),
            decision_id=uuid4(),
            asset_revision_id=revision_id,
            operation=METADATA_OPERATION,
            actor_id=context.executor_id,
            expected_version=1,
            reason="成果状态",
            evidence_refs=[],
            evaluation_ref=None,
            dependency_versions=[],
            details=state.model_dump(mode="json"),
            created_at=datetime.now(UTC),
        )
    )


def read_artifact_state(
    connection: Connection, context: TrustedExecutionContext, revision_id: UUID
) -> ArtifactState:
    row = (
        connection.execute(
            select(tables.decision)
            .where(
                within(tables.decision, context),
                tables.decision.c.asset_revision_id == revision_id,
                tables.decision.c.details["record"].astext == "ARTIFACT_STATE",
            )
            .order_by(tables.decision.c.created_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return ArtifactState(
            validation_state="Pending", review_state="Draft", review_ref=None
        )
    return ArtifactState.model_validate(row["details"])


def content_row(
    connection: Connection, context: TrustedExecutionContext, content_id: UUID
) -> RowMapping:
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
    return row


def revision_row(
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
    return row


def latest_revision(
    connection: Connection, context: TrustedExecutionContext, asset_id: UUID, *, lock: bool = False,
) -> RowMapping:
    statement = (
        select(tables.revision)
        .where(within(tables.revision, context), tables.revision.c.asset_id == asset_id)
        .order_by(tables.revision.c.revision.desc())
        .limit(1)
    )
    if lock:
        statement = statement.with_for_update()
    row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        raise AssetFailure(404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有对应资产版本")
    return row


def find_revision(
    connection: Connection,
    context: TrustedExecutionContext,
    asset_id: UUID,
    revision: str | None,
    *,
    share: bool = False,
) -> RowMapping:
    if revision is None:
        return latest_revision(connection, context, asset_id)
    statement = select(tables.revision).where(
        within(tables.revision, context),
        tables.revision.c.asset_id == asset_id,
        tables.revision.c.revision == int(revision),
    )
    if share:
        statement = statement.with_for_update(read=True)
    row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        raise AssetFailure(404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有对应资产版本")
    return row


def definition_row(
    connection: Connection, context: TrustedExecutionContext, row: RowMapping
) -> Any:
    content = content_row(connection, context, row["content_ref"])
    return content["content"]


def create_content(
    connection: Connection,
    context: TrustedExecutionContext,
    kind: str,
    schema_version: str,
    schema_ref: str,
    body: dict[str, Any],
) -> tuple[UUID, str]:
    encoded = rfc8785.dumps(body)
    if len(encoded) > 2 * 1024 * 1024:
        raise AssetFailure(413, "ASSET_CONTENT_TOO_LARGE", "资产正文超过当前接口容量")
    content_id = uuid4()
    checksum = hashlib.sha256(encoded).hexdigest()
    connection.execute(
        insert(tables.content).values(
            **parameters(context),
            content_id=content_id,
            kind=kind,
            schema_version=schema_version,
            schema_ref=schema_ref,
            content=body,
            checksum=checksum,
            created_at=datetime.now(UTC),
            created_by=context.executor_id,
        )
    )
    return content_id, checksum


def insert_revision(
    connection: Connection,
    context: TrustedExecutionContext,
    *,
    asset_id: UUID,
    revision: int,
    kind: str,
    schema_version: str,
    content_id: UUID,
    checksum: str,
    status: str = "Draft",
    review_state: str = "Draft",
    review_ref: UUID | None = None,
    evaluation_ref: UUID | None = None,
    manifest_ref: UUID | None = None,
) -> UUID:
    revision_id = uuid4()
    now = datetime.now(UTC)
    connection.execute(
        insert(tables.revision).values(
            **parameters(context),
            asset_revision_id=revision_id,
            asset_id=asset_id,
            revision=revision,
            project_id=None,
            kind=kind,
            schema_version=schema_version,
            content_ref=content_id,
            checksum=checksum,
            status=status,
            review_state=review_state,
            review_ref=review_ref,
            evaluation_ref=evaluation_ref,
            manifest_ref=manifest_ref,
            version=1,
            created_at=now,
            created_by=context.executor_id,
            updated_at=now,
        )
    )
    return revision_id


def validate_definition(
    schemas: Any, reference: str, definition: BaseModel | dict[str, Any]
) -> None:
    payload = (
        definition.model_dump(mode="json") if isinstance(definition, BaseModel) else definition
    )
    if not schemas.is_valid_reference(reference, payload):
        raise AssetFailure(422, "INVALID_ASSET_INPUT", "资产内容不满足登记的Schema")


def set_scope(connection: Connection, context: TrustedExecutionContext) -> None:
    scope(connection, context)


def package_files(files: Sequence[AssetPackageFile]) -> list[AssetPackageFile]:
    return list(files)
