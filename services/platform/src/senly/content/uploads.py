from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, BinaryIO, cast
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from pydantic import AnyUrl
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.core_models import CreateUploadInput, CreateUploadResult
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.runtime.service import request_digest

from .errors import ContentFailure
from .sources import verify_source_authority

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


@dataclass(frozen=True)
class ContentActor:
    context: TrustedExecutionContext
    authenticated: AuthenticatedIdentity


type ActorAuthority = Callable[[], ContentActor]


class UploadService:
    def __init__(
        self,
        engine: Engine,
        storage: S3Client,
        bucket: str,
        policy_id: UUID,
        lifetime_seconds: int,
        public_origin: str,
        identity_store: PostgresIdentityStore,
        identity_authority: IdentityService,
    ) -> None:
        if not bucket or not 1 <= lifetime_seconds <= 3600:
            raise ValueError("对象存储或上传期限无效")
        retries = cast(dict[str, object], vars(storage.meta.config)["retries"])
        if retries.get("total_max_attempts") != 1:
            raise ValueError("上传对象存储需要关闭自动重试")
        origin = urlsplit(public_origin)
        if origin.scheme != "https" or not origin.netloc or origin.path not in {"", "/"}:
            raise ValueError("上传服务需要HTTPS来源")
        if origin.query or origin.fragment or origin.username or origin.password:
            raise ValueError("上传服务来源无效")
        self.engine = engine
        self.storage = storage
        self.bucket = bucket
        self.policy_id = policy_id
        self.lifetime_seconds = lifetime_seconds
        self.public_origin = public_origin.rstrip("/")
        self.identity_store = identity_store
        self.identity_authority = identity_authority

    def require_current(self, connection: Connection, actor: ContentActor) -> None:
        if not connection.in_transaction():
            raise ValueError("上传事务授权需要调用方当前事务")
        require_current_authorization(
            connection,
            self.identity_store,
            self.identity_authority,
            actor.context,
            actor.context.organization_id,
            actor.context.action,
            restricted_locks=True,
            authenticated_identity=actor.authenticated,
        )

    def create(self, actor: ContentActor, body: CreateUploadInput, key: str) -> CreateUploadResult:
        context = actor.context
        if (
            context.action != "content.create"
            or context.resource_id != context.organization_id
            or context.purpose != body.purpose
        ):
            raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有上传授权")
        if not 1 <= len(key) <= 128:
            raise ContentFailure(422, "CONTENT_INPUT_INVALID", "上传幂等键无效")
        digest = request_digest(body.model_dump(mode="json"))
        now = datetime.now(UTC)
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "policy": self.policy_id,
            "purpose": context.purpose,
            "key": key,
            "digest": digest,
        }
        lock_key = f"{context.environment_id}:{context.organization_id}:{context.executor_id}:{key}"
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id),
                },
            )
            self.require_current(connection, actor)
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": lock_key}
            )
            policy_lock = (
                f"content-policy:{context.environment_id}:{context.organization_id}:"
                f"{self.policy_id}"
            )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": policy_lock}
            )
            policy = (
                connection.execute(
                    text(
                        "SELECT * FROM content.source_policy WHERE environment_id=:environment "
                        "AND organization_id=:organization AND policy_id=:policy "
                        "ORDER BY version DESC LIMIT 1"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            if (
                policy is None
                or policy["revoked_at"] is not None
                or policy["purpose"] != context.purpose
                or policy["valid_from"] > now
                or policy["valid_until"] <= now
            ):
                raise ContentFailure(403, "SOURCE_POLICY_DENIED", "当前来源政策不可用")
            verify_source_authority(connection, context, policy)
            if (
                body.media_type not in policy["allowed_media_types"]
                or int(body.size) > policy["max_bytes"]
            ):
                raise ContentFailure(
                    422, "CONTENT_POLICY_INVALID", "文件类型或大小超出当前来源政策"
                )
            previous = (
                connection.execute(
                    text(
                        "SELECT c.request_digest,u.* FROM content.command c "
                        "JOIN content.upload_session u "
                        "USING(environment_id,organization_id,upload_id) "
                        "WHERE c.environment_id=:environment AND c.organization_id=:organization "
                        "AND c.principal_id=:principal AND c.operation='content.create' "
                        "AND c.idempotency_key=:key"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            if previous is not None:
                if previous["request_digest"] != digest:
                    raise ContentFailure(
                        409, "CONTENT_IDEMPOTENCY_CONFLICT", "上传幂等键对应不同输入"
                    )
                if previous["status"] != "Open" or previous["expires_at"] <= now:
                    raise ContentFailure(410, "UPLOAD_UNAVAILABLE", "上传会话当前不可写入")
                if (
                    previous["policy_id"] != self.policy_id
                    or previous["policy_version"] != policy["version"]
                ):
                    raise ContentFailure(403, "SOURCE_POLICY_CHANGED", "上传来源政策已变化")
                upload_id = previous["upload_id"]
                object_key = previous["object_key"]
                expires_at = previous["expires_at"]
            else:
                upload_id = uuid4()
                object_key = (
                    f"quarantine/{context.environment_id}/{context.organization_id}/{upload_id}"
                )
                expires_at = min(
                    now + timedelta(seconds=self.lifetime_seconds), policy["valid_until"]
                )
                connection.execute(
                    text(
                        "INSERT INTO content.upload_session(environment_id,organization_id,"
                        "upload_id,principal_id,purpose,policy_id,policy_version,name,media_type,"
                        "size_bytes,checksum,object_key,created_at,expires_at,status) VALUES "
                        "(:environment,:organization,:upload,:principal,:purpose,:policy,:version,"
                        ":name,:media,:size,:checksum,:object_key,:created,:expires,'Open')"
                    ),
                    {
                        **values,
                        "upload": upload_id,
                        "version": policy["version"],
                        "name": body.name,
                        "media": body.media_type,
                        "size": int(body.size),
                        "checksum": body.checksum,
                        "object_key": object_key,
                        "created": now,
                        "expires": expires_at,
                    },
                )
                connection.execute(
                    text(
                        "INSERT INTO content.command(environment_id,organization_id,principal_id,"
                        "operation,idempotency_key,request_digest,upload_id,created_at) VALUES "
                        "(:environment,:organization,:principal,'content.create',:key,:digest,"
                        ":upload,:created)"
                    ),
                    {**values, "upload": upload_id, "created": now},
                )
        if expires_at <= datetime.now(UTC):
            raise ContentFailure(410, "UPLOAD_EXPIRED", "上传会话已到期")
        url = f"{self.public_origin}/api/v1/uploads/{upload_id}/content"
        return CreateUploadResult(
            upload_id=upload_id,
            write_url=AnyUrl(url),
            expires_at=expires_at.astimezone(UTC),
        )

    def inspect_write(self, actor: ContentActor, upload_id: UUID) -> dict[str, Any]:
        return self.inspect_upload(actor, upload_id, "content.create", False)

    def inspect_upload(
        self,
        actor: ContentActor,
        upload_id: UUID,
        action: str,
        allow_completed: bool,
    ) -> dict[str, Any]:
        context = actor.context
        if action not in {"content.create", "content.complete"} or (
            allow_completed and action != "content.complete"
        ):
            raise ValueError("上传检查动作无效")
        if context.action != action or context.resource_id != context.organization_id:
            raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有上传授权")
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(context.environment_id),
                    "organization": str(context.organization_id),
                },
            )
            self.require_current(connection, actor)
            row = (
                connection.execute(
                    text(
                        "SELECT u.*,p.version AS current_policy_version,p.revoked_at,"
                        "p.valid_from,p.valid_until,p.purpose AS policy_purpose,"
                        "p.source_id,p.source_version,p.license_ref,p.retention_policy_id,"
                        "p.acl_version,p.max_pages "
                        "FROM content.upload_session u JOIN LATERAL "
                        "(SELECT * FROM content.source_policy WHERE "
                        "environment_id=u.environment_id AND organization_id=u.organization_id "
                        "AND policy_id=u.policy_id ORDER BY version DESC LIMIT 1) p ON true "
                        "WHERE u.environment_id=:environment AND u.organization_id=:organization "
                        "AND u.upload_id=:upload"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "upload": upload_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None or row["principal_id"] != context.executor_id:
                raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有上传授权")
            now = datetime.now(UTC)
            if not (
                (row["status"] == "Open" and row["expires_at"] > now)
                or (allow_completed and row["status"] == "Completed")
            ):
                raise ContentFailure(410, "UPLOAD_UNAVAILABLE", "上传会话当前不可写入")
            if (
                row["purpose"] != context.purpose
                or row["policy_purpose"] != context.purpose
                or row["policy_id"] != self.policy_id
                or row["policy_version"] != row["current_policy_version"]
                or row["revoked_at"] is not None
                or row["valid_from"] > now
                or row["valid_until"] <= now
            ):
                raise ContentFailure(403, "SOURCE_POLICY_DENIED", "当前来源政策不可用")
            verify_source_authority(connection, context, row)
            return dict(row)

    def lock_open_upload(
        self, connection: Connection, actor: ContentActor, upload_id: UUID
    ) -> None:
        context = actor.context
        if not connection.in_transaction():
            raise ValueError("上传检查需要调用方当前事务")
        if (
            context.action not in {"content.create", "content.complete"}
            or context.resource_id != context.organization_id
        ):
            raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有上传授权")
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        )
        self.require_current(connection, actor)
        policy_lock = (
            f"content-policy:{context.environment_id}:{context.organization_id}:{self.policy_id}"
        )
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": policy_lock}
        )
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "upload": upload_id,
            "principal": context.executor_id,
            "purpose": context.purpose,
            "policy": self.policy_id,
        }
        connection.execute(
            text(
                "SELECT upload_id FROM content.upload_session WHERE environment_id=:environment "
                "AND organization_id=:organization AND upload_id=:upload FOR UPDATE"
            ),
            values,
        ).one_or_none()
        policy = (
            connection.execute(
                text(
                    "SELECT p.* FROM content.upload_session u "
                    "JOIN content.source_policy p USING(environment_id,organization_id,policy_id) "
                    "WHERE u.environment_id=:environment AND u.organization_id=:organization "
                    "AND u.upload_id=:upload AND u.principal_id=:principal AND u.status='Open' "
                    "AND u.policy_id=:policy AND u.purpose=:purpose "
                    "AND u.expires_at>statement_timestamp() AND p.version=u.policy_version "
                    "AND p.revoked_at IS NULL AND p.valid_from<=statement_timestamp() "
                    "AND p.valid_until>statement_timestamp() AND p.purpose=:purpose "
                    "AND NOT EXISTS(SELECT 1 FROM content.source_policy newer "
                    "WHERE newer.environment_id=p.environment_id "
                    "AND newer.organization_id=p.organization_id AND newer.policy_id=p.policy_id "
                    "AND newer.version>p.version)"
                ),
                values,
            )
            .mappings()
            .one_or_none()
        )
        if policy is None:
            raise ContentFailure(403, "SOURCE_POLICY_DENIED", "当前来源政策不可用")
        verify_source_authority(connection, context, policy)

    def write(
        self,
        actor: ContentActor,
        upload_id: UUID,
        content: BinaryIO,
        reauthorize: ActorAuthority,
    ) -> None:
        context = actor.context
        session = self.inspect_write(actor, upload_id)
        digest = hashlib.sha256()
        size = 0
        while chunk := content.read(1024 * 1024):
            self.inspect_write(reauthorize(), upload_id)
            size += len(chunk)
            if size > session["size_bytes"]:
                raise ContentFailure(422, "CONTENT_SIZE_MISMATCH", "上传文件大小不一致")
            digest.update(chunk)
        if size != session["size_bytes"] or digest.hexdigest() != session["checksum"]:
            raise ContentFailure(422, "CONTENT_CHECKSUM_MISMATCH", "上传文件大小或摘要不一致")
        content.seek(0)
        self.inspect_write(reauthorize(), upload_id)
        object_key = f"{session['object_key']}/{uuid4()}"
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "upload": upload_id,
            "object_key": object_key,
            "checksum": session["checksum"],
            "size": session["size_bytes"],
        }
        with self.engine.begin() as connection:
            self.lock_open_upload(connection, actor, upload_id)
            reserved = connection.scalar(
                text(
                    "INSERT INTO content.upload_write(environment_id,organization_id,upload_id,"
                    "object_key,checksum,size_bytes,created_at,status) VALUES "
                    "(:environment,:organization,:upload,:object_key,:checksum,:size,"
                    "now(),'Sending') "
                    "ON CONFLICT(environment_id,organization_id,upload_id) DO NOTHING "
                    "RETURNING object_key"
                ),
                values,
            )
            if reserved is None:
                status = connection.scalar(
                    text(
                        "SELECT status FROM content.upload_write WHERE environment_id=:environment "
                        "AND organization_id=:organization AND upload_id=:upload"
                    ),
                    values,
                )
                if status == "Stored":
                    return
                raise ContentFailure(409, "UPLOAD_WRITE_UNKNOWN", "上传原请求需要核查")
        self.storage.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=content,
            ContentLength=session["size_bytes"],
            ContentType=session["media_type"],
        )
        self.reconcile(actor, upload_id, reauthorize)

    def reconcile(
        self,
        actor: ContentActor,
        upload_id: UUID,
        reauthorize: ActorAuthority,
    ) -> None:
        context = actor.context
        session = self.inspect_write(reauthorize(), upload_id)
        with self.engine.begin() as connection:
            self.lock_open_upload(connection, actor, upload_id)
            record = (
                connection.execute(
                    text(
                        "SELECT object_key,status FROM content.upload_write "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND upload_id=:upload"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "upload": upload_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if record is None:
                raise ContentFailure(409, "UPLOAD_WRITE_MISSING", "上传原请求不存在")
            if record["status"] == "Stored":
                return
            object_key = record["object_key"]
        head = self.storage.head_object(Bucket=self.bucket, Key=object_key)
        if (
            head["ContentLength"] != session["size_bytes"]
            or head["ContentType"] != session["media_type"]
        ):
            raise ContentFailure(422, "CONTENT_OBJECT_MISMATCH", "隔离对象属性不一致")
        stored_digest = hashlib.sha256()
        stored_size = 0
        stored = self.storage.get_object(Bucket=self.bucket, Key=object_key)["Body"]
        try:
            while chunk := stored.read(1024 * 1024):
                self.inspect_write(reauthorize(), upload_id)
                stored_size += len(chunk)
                stored_digest.update(chunk)
        finally:
            stored.close()
        if stored_size != session["size_bytes"] or stored_digest.hexdigest() != session["checksum"]:
            raise ContentFailure(422, "CONTENT_OBJECT_MISMATCH", "隔离对象内容不一致")
        self.inspect_write(reauthorize(), upload_id)
        with self.engine.begin() as connection:
            self.lock_open_upload(connection, actor, upload_id)
            status = connection.scalar(
                text(
                    "SELECT status FROM content.upload_write "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND upload_id=:upload AND object_key=:object_key"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "upload": upload_id,
                    "object_key": object_key,
                },
            )
            if status == "Stored":
                return
            if status != "Sending":
                raise ContentFailure(409, "UPLOAD_WRITE_UNKNOWN", "上传原请求需要核查")
            connection.execute(
                text(
                    "UPDATE content.upload_write SET status='Stored',stored_at=now() "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND upload_id=:upload AND object_key=:object_key"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "upload": upload_id,
                    "object_key": object_key,
                },
            )
