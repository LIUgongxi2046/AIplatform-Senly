import os
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryFile
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from senly.contracts.core_models import (
    CompleteUploadInput,
    CompleteUploadResult,
    CreateUploadInput,
    CreateUploadResult,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.registry import SchemaRegistry

from .completion import UploadCompletionService
from .errors import ContentFailure
from .uploads import ContentActor, UploadService

type CollectionAuthority = Callable[[Request, str], ContentActor]
type RunAuthority = Callable[[Request], ContentActor]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


def install_uploads(
    application: FastAPI,
    service: UploadService,
    schemas: SchemaRegistry,
    collection_authority: CollectionAuthority,
    scratch_directory: Path,
) -> None:
    scratch = scratch_directory.resolve(strict=True)
    if (
        not scratch.is_dir()
        or scratch.is_relative_to(Path("/tmp"))
        or scratch.is_relative_to(Path("/private/tmp"))
        or scratch.stat().st_uid != os.getuid()
        or scratch.stat().st_mode & 0o077
    ):
        raise ValueError("上传临时目录无效")

    @application.exception_handler(ContentFailure)
    async def content_error(request: Request, error: ContentFailure) -> JSONResponse:
        return JSONResponse(
            ErrorEnvelope(
                code=error.code,
                request_id=request.state.request_id,
                message=str(error),
                recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False,
                related_refs=[],
            ).model_dump(mode="json"),
            status_code=error.status_code,
        )

    router = APIRouter(prefix="/api/v1")

    def actor(request: Request, action: str) -> ContentActor:
        return collection_authority(request, action)

    @router.post("/uploads", status_code=201, operation_id="createUpload")
    def create_upload(
        request: Request, body: CreateUploadInput, key: IdempotencyKey
    ) -> CreateUploadResult:
        schemas.validate_reference(
            "urn:senly:lld:core:1.0.0#/$defs/CreateUploadInput", body.model_dump(mode="json")
        )
        result = service.create(actor(request, "content.create"), body, key)
        schemas.validate_reference(
            "urn:senly:lld:core:1.0.0#/$defs/CreateUploadResult", result.model_dump(mode="json")
        )
        return result

    @router.put("/uploads/{id}/content", status_code=204, operation_id="writeUpload")
    async def write_upload(id: UUID, request: Request) -> Response:
        def authorize() -> ContentActor:
            return actor(request, "content.create")

        current = authorize()
        session = service.inspect_write(current, id)
        if request.headers.get("Content-Type") != session["media_type"]:
            raise ContentFailure(422, "CONTENT_MEDIA_MISMATCH", "上传媒体类型不一致")
        total = 0
        with TemporaryFile(mode="w+b", dir=scratch) as temporary:
            async for chunk in request.stream():
                service.inspect_write(authorize(), id)
                total += len(chunk)
                if total > session["size_bytes"]:
                    raise ContentFailure(422, "CONTENT_SIZE_MISMATCH", "上传文件大小不一致")
                temporary.write(chunk)
            temporary.seek(0)
            await run_in_threadpool(service.write, current, id, temporary, authorize)
        return Response(status_code=204)

    @router.post("/uploads/{id}/reconcile", status_code=204, operation_id="reconcileUpload")
    def reconcile_upload(id: UUID, request: Request) -> Response:
        def authorize() -> ContentActor:
            return actor(request, "content.create")

        service.reconcile(authorize(), id, authorize)
        return Response(status_code=204)

    application.include_router(router)


def install_completion(
    application: FastAPI,
    service: UploadCompletionService,
    schemas: SchemaRegistry,
    collection_authority: CollectionAuthority,
    run_authority: RunAuthority,
) -> None:
    router = APIRouter(prefix="/api/v1")

    def content_actor(request: Request) -> ContentActor:
        return collection_authority(request, "content.complete")

    def parse_actor(request: Request) -> ContentActor:
        return run_authority(request)

    @router.post("/uploads/{id}/complete", status_code=202, operation_id="completeUpload")
    def complete_upload(
        id: UUID, request: Request, body: CompleteUploadInput, key: IdempotencyKey
    ) -> CompleteUploadResult:
        schemas.validate_reference(
            "urn:senly:lld:core:1.0.0#/$defs/CompleteUploadInput", body.model_dump(mode="json")
        )

        def authorize_content() -> ContentActor:
            return content_actor(request)

        result = service.complete(
            authorize_content(),
            id,
            body,
            key,
            authorize_content,
            lambda: parse_actor(request),
        )
        schemas.validate_reference(
            "urn:senly:lld:core:1.0.0#/$defs/CompleteUploadResult", result.model_dump(mode="json")
        )
        return result

    application.include_router(router)
