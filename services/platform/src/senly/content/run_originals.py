from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.identity.models import TrustedExecutionContext

from .errors import ContentFailure
from .sources import verify_source_authority

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class RunOriginalPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_policy_id: UUID
    retention_policy_id: UUID
    max_total_bytes: Annotated[int, Field(gt=0)]


class RunOriginalBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    resource_id: UUID
    resource_version: Annotated[int, Field(gt=0)]
    object_id: UUID
    media_type: str
    byte_length: Annotated[int, Field(gt=0)]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    license_ref: UUID
    source_id: UUID
    source_version: str
    acl_version: Annotated[int, Field(gt=0)]


@dataclass(frozen=True)
class ResolvedRunOriginal:
    binding: RunOriginalBinding
    object_key: str


@dataclass(frozen=True)
class PreparedRunOriginal:
    binding: RunOriginalBinding
    body: str


class RunOriginals:
    def __init__(
        self,
        storage: S3Client,
        bucket: str,
        authorize: Callable[
            [Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
        ],
    ) -> None:
        self.storage = storage
        self.bucket = bucket
        self.authorize = authorize

    def resolve(
        self, connection: Connection, context: TrustedExecutionContext,
        policy: RunOriginalPolicy, resource_ids: Sequence[UUID],
    ) -> tuple[ResolvedRunOriginal, ...]:
        if not connection.in_transaction():
            raise ValueError("读取 Run 原件登记需要当前事务")
        if len(set(resource_ids)) != len(resource_ids):
            raise ValueError("Run 原件编号重复")
        if not resource_ids:
            return ()
        connection.execute(
            text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key,0))"),
            {"key": f"content-policy:{context.environment_id}:{context.organization_id}:"
                    f"{policy.source_policy_id}"},
        )
        originals = tuple(
            self._resolve(connection, context, policy, resource_id) for resource_id in resource_ids
        )
        if sum(item.binding.byte_length for item in originals) > policy.max_total_bytes:
            raise ContentFailure(422, "RUN_ORIGINAL_LIMIT", "Run 原件超过应用发布的容量限制")
        return originals

    def _resolve(
        self, connection: Connection, context: TrustedExecutionContext,
        policy: RunOriginalPolicy, resource_id: UUID,
    ) -> ResolvedRunOriginal:
        current = self.authorize(connection, context, resource_id, "asset_content.read")
        if (
            current.environment_id, current.organization_id, current.initiator_id,
            current.executor_id, current.purpose, current.resource_id, current.action,
        ) != (
            context.environment_id, context.organization_id, context.initiator_id,
            context.executor_id, context.purpose, resource_id, "asset_content.read",
        ):
            raise PermissionError("读取原件所用的授权与当前 Run 的身份或用途不一致")
        row = connection.execute(text("""
            SELECT * FROM content.lock_run_original(
                :environment, :organization, :document, :policy, :retention, :purpose
            )
        """), {
            "environment": current.environment_id, "organization": current.organization_id,
            "document": resource_id, "policy": policy.source_policy_id,
            "retention": policy.retention_policy_id, "purpose": current.purpose,
        }).mappings().one_or_none()
        if row is None:
            raise ContentFailure(403, "RUN_ORIGINAL_UNAVAILABLE", "当前 Run 原件或来源政策不可用")
        verify_source_authority(connection, current, row)
        if row["media_type"] not in {"text/markdown", "text/plain"}:
            raise ContentFailure(422, "RUN_ORIGINAL_MEDIA_UNAVAILABLE", "Run 原件需要媒体处理服务")
        binding = RunOriginalBinding.model_validate({
            name: row[name] for name in RunOriginalBinding.model_fields
        })
        return ResolvedRunOriginal(binding, row["object_key"])

    def read_text(self, original: ResolvedRunOriginal) -> PreparedRunOriginal:
        binding = original.binding
        output = self.storage.get_object(Bucket=self.bucket, Key=original.object_key)
        body = output["Body"]
        try:
            if output["ContentLength"] != binding.byte_length or (
                output["ContentType"] != binding.media_type
            ):
                raise ContentFailure(422, "RUN_ORIGINAL_OBJECT_CHANGED", "Run 原件对象属性不一致")
            content = body.read(binding.byte_length + 1)
        finally:
            body.close()
        prepared = PreparedRunOriginal(binding, content.decode("utf-8"))
        verify_prepared_original(prepared)
        return prepared


def verify_prepared_original(prepared: PreparedRunOriginal) -> None:
    body = prepared.body.encode("utf-8")
    if (
        len(body) != prepared.binding.byte_length
        or hashlib.sha256(body).hexdigest() != prepared.binding.checksum
    ):
        raise ContentFailure(422, "RUN_ORIGINAL_DIGEST_CHANGED", "Run 原件正文与固定摘要不一致")
