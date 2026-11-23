import hashlib
import os
from collections.abc import Callable, Mapping
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryFile
from typing import Any, BinaryIO
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.core_models import CompleteUploadInput, CompleteUploadResult
from senly.contracts.models import CreateRunRequest, RunInput2
from senly.runtime.service import RunService, request_digest

from .documents import authorize_parse_document
from .errors import ContentFailure
from .inspection import FormatInspector, inspect_content
from .uploads import ActorAuthority, ContentActor, UploadService

type PolicyFormatInspector = Callable[[BinaryIO, str, int, UUID, int], None]


class UploadCompletionService:
    def __init__(
        self,
        uploads: UploadService,
        runs: RunService,
        application_id: UUID,
        manifest_id: UUID,
        queue: str,
        node_key: str,
        run_lifetime_seconds: int,
        scratch_directory: Path,
        inspectors: Mapping[str, FormatInspector],
        policy_inspectors: Mapping[str, PolicyFormatInspector],
    ) -> None:
        if not queue or not node_key or run_lifetime_seconds < 1:
            raise ValueError("解析发布配置无效")
        self.uploads = uploads
        self.runs = runs
        self.application_id = application_id
        self.manifest_id = manifest_id
        self.queue = queue
        self.node_key = node_key
        self.run_lifetime_seconds = run_lifetime_seconds
        self.scratch = scratch_directory.resolve(strict=True)
        if (
            not self.scratch.is_dir()
            or self.scratch.is_relative_to(Path("/tmp"))
            or self.scratch.is_relative_to(Path("/private/tmp"))
            or self.scratch.stat().st_uid != os.getuid()
            or self.scratch.stat().st_mode & 0o077
        ):
            raise ValueError("上传完成临时目录无效")
        self.inspectors = dict(inspectors)
        self.policy_inspectors = dict(policy_inspectors)
        if self.inspectors.keys() & self.policy_inspectors.keys():
            raise ValueError("文件检查器重复登记")

    @staticmethod
    def _same_actor(original: ContentActor, current: ContentActor) -> None:
        before, after = original.context, current.context
        if (
            before.environment_id != after.environment_id
            or before.organization_id != after.organization_id
            or before.initiator_id != after.initiator_id
            or before.executor_id != after.executor_id
            or before.purpose != after.purpose
        ):
            raise ContentFailure(403, "CONTENT_DENIED", "当前主体或用途发生变化")

    def _current(
        self, original: ContentActor, upload_id: UUID, authorize: ActorAuthority
    ) -> dict[str, Any]:
        current = authorize()
        self._same_actor(original, current)
        return self.uploads.inspect_upload(current, upload_id, "content.complete", True)

    def _read_object(
        self,
        original: ContentActor,
        upload_id: UUID,
        authorize: ActorAuthority,
        key: str,
        expected: dict[str, Any],
        destination: BinaryIO,
    ) -> None:
        head = self.uploads.storage.head_object(Bucket=self.uploads.bucket, Key=key)
        if (
            head["ContentLength"] != expected["size_bytes"]
            or head["ContentType"] != expected["media_type"]
        ):
            raise ContentFailure(422, "CONTENT_OBJECT_MISMATCH", "对象属性不一致")
        body = self.uploads.storage.get_object(Bucket=self.uploads.bucket, Key=key)["Body"]
        digest = hashlib.sha256()
        size = 0
        try:
            while chunk := body.read(1024 * 1024):
                self._current(original, upload_id, authorize)
                size += len(chunk)
                if size > expected["size_bytes"]:
                    raise ContentFailure(422, "CONTENT_OBJECT_MISMATCH", "对象大小不一致")
                digest.update(chunk)
                destination.write(chunk)
        finally:
            body.close()
        if size != expected["size_bytes"] or digest.hexdigest() != expected["checksum"]:
            raise ContentFailure(422, "CONTENT_OBJECT_MISMATCH", "对象内容摘要不一致")
        destination.seek(0)

    def _reservation(
        self,
        actor: ContentActor,
        upload_id: UUID,
        key: str,
        digest: str,
    ) -> tuple[dict[str, Any], bool]:
        context = actor.context
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "upload": upload_id,
            "key": key,
            "digest": digest,
        }
        lock = f"content-complete:{context.environment_id}:{context.organization_id}:{key}"
        with self.uploads.engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": lock}
            )
            self.uploads.lock_open_upload(connection, actor, upload_id)
            previous = (
                connection.execute(
                    text(
                        "SELECT request_digest,upload_id FROM content.command "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND principal_id=:principal AND operation='content.complete' "
                        "AND idempotency_key=:key"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            if previous is not None and (
                previous["request_digest"] != digest or previous["upload_id"] != upload_id
            ):
                raise ContentFailure(409, "CONTENT_IDEMPOTENCY_CONFLICT", "完成请求输入不一致")
            promotion = (
                connection.execute(
                    text(
                        "SELECT * FROM content.promotion WHERE environment_id=:environment "
                        "AND organization_id=:organization AND upload_id=:upload"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            if promotion is not None:
                if previous is None:
                    raise ContentFailure(409, "CONTENT_IDEMPOTENCY_CONFLICT", "完成请求已经登记")
                return dict(promotion), False
            if previous is not None:
                raise ValueError("完成请求缺少原对象登记")
            original = connection.scalar(
                text(
                    "SELECT object_key FROM content.upload_write WHERE environment_id=:environment "
                    "AND organization_id=:organization AND upload_id=:upload AND status='Stored'"
                ),
                values,
            )
            if original is None:
                raise ContentFailure(409, "UPLOAD_WRITE_MISSING", "隔离对象尚未核验")
            object_id, document_id = uuid4(), uuid4()
            object_key = f"original/{context.environment_id}/{context.organization_id}/{object_id}"
            connection.execute(
                text(
                    "INSERT INTO content.promotion(environment_id,organization_id,upload_id,"
                    "object_id,document_id,object_key,status,created_at) VALUES "
                    "(:environment,:organization,:upload,:object,:document,:object_key,'Sending',now())"
                ),
                {**values, "object": object_id, "document": document_id, "object_key": object_key},
            )
            connection.execute(
                text(
                    "INSERT INTO content.command(environment_id,organization_id,principal_id,"
                    "operation,idempotency_key,request_digest,upload_id,created_at) VALUES "
                    "(:environment,:organization,:principal,'content.complete',:key,:digest,"
                    ":upload,now())"
                ),
                values,
            )
            return {
                "object_id": object_id,
                "document_id": document_id,
                "object_key": object_key,
            }, True

    def _completed(
        self,
        connection: Connection,
        actor: ContentActor,
        upload_id: UUID,
        key: str,
        digest: str,
    ) -> CompleteUploadResult | None:
        context = actor.context
        self.uploads.require_current(connection, actor)
        row = (
            connection.execute(
                text(
                    "SELECT u.status,u.document_id,u.document_version,u.job_id,c.request_digest "
                    "FROM content.upload_session u LEFT JOIN content.command c "
                    "ON c.environment_id=u.environment_id AND c.organization_id=u.organization_id "
                    "AND c.upload_id=u.upload_id AND c.principal_id=:principal "
                    "AND c.operation='content.complete' AND c.idempotency_key=:key "
                    "WHERE u.environment_id=:environment AND u.organization_id=:organization "
                    "AND u.upload_id=:upload"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "principal": context.executor_id,
                    "upload": upload_id,
                    "key": key,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None or row["status"] != "Completed":
            return None
        if row["request_digest"] != digest:
            raise ContentFailure(409, "CONTENT_IDEMPOTENCY_CONFLICT", "完成请求输入不一致")
        return CompleteUploadResult(
            document_id=row["document_id"],
            version=str(row["document_version"]),
            job_id=row["job_id"],
        )

    def complete(
        self,
        actor: ContentActor,
        upload_id: UUID,
        body: CompleteUploadInput,
        key: str,
        authorize_content: ActorAuthority,
        authorize_run: ActorAuthority,
    ) -> CompleteUploadResult:
        context = actor.context
        if not 1 <= len(key) <= 128:
            raise ContentFailure(422, "CONTENT_INPUT_INVALID", "完成请求幂等键无效")
        self._current(actor, upload_id, authorize_content)
        request_lock = (
            f"content-complete-request:{context.environment_id}:{context.organization_id}:"
            f"{context.executor_id}:{key}"
        )
        upload_lock = (
            f"content-complete-upload:{context.environment_id}:"
            f"{context.organization_id}:{upload_id}"
        )
        with self.uploads.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as guard:
            guard.execute(
                text("SELECT pg_advisory_lock(hashtextextended(:key,0))"), {"key": request_lock}
            )
            try:
                guard.execute(
                    text("SELECT pg_advisory_lock(hashtextextended(:key,0))"), {"key": upload_lock}
                )
                try:
                    return self._complete_locked(
                        actor, upload_id, body, key, authorize_content, authorize_run
                    )
                finally:
                    guard.execute(
                        text("SELECT pg_advisory_unlock(hashtextextended(:key,0))"),
                        {"key": upload_lock},
                    )
            finally:
                guard.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended(:key,0))"),
                    {"key": request_lock},
                )

    def _complete_locked(
        self,
        actor: ContentActor,
        upload_id: UUID,
        body: CompleteUploadInput,
        key: str,
        authorize_content: ActorAuthority,
        authorize_run: ActorAuthority,
    ) -> CompleteUploadResult:
        context = actor.context
        current = self._current(actor, upload_id, authorize_content)
        digest = request_digest({"upload_id": str(upload_id), "checksum": body.checksum})
        with self.uploads.engine.begin() as connection:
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
            self.uploads.require_current(connection, actor)
            previous = (
                connection.execute(
                    text(
                        "SELECT request_digest,upload_id FROM content.command "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND principal_id=:principal AND operation='content.complete' "
                        "AND idempotency_key=:key"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "key": key,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if previous is not None and (
                previous["request_digest"] != digest or previous["upload_id"] != upload_id
            ):
                raise ContentFailure(409, "CONTENT_IDEMPOTENCY_CONFLICT", "完成请求输入不一致")
        if body.checksum != current["checksum"]:
            raise ContentFailure(422, "CONTENT_CHECKSUM_MISMATCH", "完成请求摘要不一致")
        if current["status"] == "Completed":
            run_actor = authorize_run()
            self._same_actor(actor, run_actor)
            run_context = run_actor.context
            if (
                run_context.action != "application.run"
                or run_context.resource_id != self.application_id
            ):
                raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有解析应用授权")
            with self.uploads.engine.begin() as connection:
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
                result = self._completed(connection, actor, upload_id, key, digest)
                if result is None:
                    raise ValueError("已完成上传缺少原结果")
                authorize_parse_document(
                    connection, run_context, result.document_id, int(result.version)
                )
                return result
        with self.uploads.engine.begin() as connection:
            self.uploads.lock_open_upload(connection, actor, upload_id)
            original_key = connection.scalar(
                text(
                    "SELECT object_key FROM content.upload_write WHERE environment_id=:environment "
                    "AND organization_id=:organization AND upload_id=:upload AND status='Stored'"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "upload": upload_id,
                },
            )
            if original_key is None:
                raise ContentFailure(409, "UPLOAD_WRITE_MISSING", "隔离对象尚未核验")
        with TemporaryFile(mode="w+b", dir=self.scratch) as temporary:
            self._read_object(
                actor, upload_id, authorize_content, original_key, current, temporary
            )
            inspectors = dict(self.inspectors)
            policy_inspector = self.policy_inspectors.get(current["media_type"])
            if policy_inspector is not None:

                def inspect_policy(content: BinaryIO, detected: str, max_pages: int) -> None:
                    policy_inspector(
                        content,
                        detected,
                        max_pages,
                        current["policy_id"],
                        current["policy_version"],
                    )

                inspectors[current["media_type"]] = inspect_policy
            inspect_content(temporary, current["media_type"], current["max_pages"], inspectors)
        self._current(actor, upload_id, authorize_content)
        promotion, created = self._reservation(actor, upload_id, key, digest)
        if created:
            self.uploads.storage.copy_object(
                Bucket=self.uploads.bucket,
                Key=promotion["object_key"],
                CopySource={"Bucket": self.uploads.bucket, "Key": original_key},
            )
        with TemporaryFile(mode="w+b", dir=self.scratch) as temporary:
            self._read_object(
                actor, upload_id, authorize_content, promotion["object_key"], current, temporary
            )
        fresh = authorize_content()
        self._same_actor(actor, fresh)
        self.uploads.inspect_upload(fresh, upload_id, "content.complete", False)
        run_actor = authorize_run()
        self._same_actor(actor, run_actor)
        run_context = run_actor.context
        if (
            run_context.action != "application.run"
            or run_context.resource_id != self.application_id
        ):
            raise ContentFailure(403, "CONTENT_DENIED", "当前主体没有解析应用授权")
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "upload": upload_id,
            "object": promotion["object_id"],
            "document": promotion["document_id"],
            "object_key": promotion["object_key"],
            "media": current["media_type"],
            "size": current["size_bytes"],
            "checksum": current["checksum"],
        }
        with self.uploads.engine.begin() as connection:
            self.uploads.lock_open_upload(connection, fresh, upload_id)
            connection.execute(
                text(
                    "UPDATE content.promotion SET status='Verified',verified_at=now() "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND upload_id=:upload AND object_id=:object AND status='Sending'"
                ),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO content.object_content(environment_id,organization_id,object_id,"
                    "object_key,media_type,size_bytes,checksum,created_at) VALUES "
                    "(:environment,:organization,:object,:object_key,:media,:size,:checksum,now())"
                ),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO knowledge.document_version(environment_id,organization_id,"
                    "doc_id,doc_version,source_id,source_version,original_object_ref,checksum,"
                    "license_ref,retention_policy_id,acl_version,status,valid_from,valid_until) "
                    "SELECT u.environment_id,u.organization_id,:document,1,p.source_id,"
                    "p.source_version,:object,:checksum,p.license_ref,p.retention_policy_id,"
                    "p.acl_version,'Submitted',p.valid_from,p.valid_until "
                    "FROM content.upload_session u "
                    "JOIN content.source_policy p USING(environment_id,organization_id,policy_id) "
                    "WHERE u.environment_id=:environment AND u.organization_id=:organization "
                    "AND u.upload_id=:upload AND p.version=u.policy_version"
                ),
                values,
            )
            request = CreateRunRequest(
                application_id=self.application_id,
                manifest_id=self.manifest_id,
                input=RunInput2(
                    text="",
                    resource_ids=[promotion["document_id"]],
                    variables={
                        "document_id": str(promotion["document_id"]),
                        "document_version": "1",
                    },
                ),
                purpose=context.purpose,
                deadline_at=current["created_at"] + timedelta(seconds=self.run_lifetime_seconds),
            )
            _, job_id = self.runs.create_scheduled_in_transaction(
                connection, run_context, request, key, self.queue, self.node_key
            )
            connection.execute(
                text(
                    "UPDATE content.upload_session SET status='Completed',document_id=:document,"
                    "document_version=1,job_id=:job WHERE environment_id=:environment "
                    "AND organization_id=:organization AND upload_id=:upload AND status='Open'"
                ),
                {**values, "job": job_id},
            )
            return CompleteUploadResult(
                document_id=promotion["document_id"], version="1", job_id=job_id
            )
