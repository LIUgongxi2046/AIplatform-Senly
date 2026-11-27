from collections.abc import Callable
from datetime import UTC, datetime
from graphlib import CycleError
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.engine import Connection

from senly.content.errors import ContentFailure
from senly.contracts.catalog_models import (
    AssetContentInput,
    AssetContentPage,
    AssetContentView,
    AssetRevisionContentView,
    AssetRevisionCreateInput,
    AssetRevisionPage,
    AssetRevisionPublishInput,
    AssetRevisionView,
    AssetValidationInput,
    AssetValidationView,
    CatalogDisableInput,
    CatalogReviewInput,
    CatalogStatus,
    CatalogSubmitInput,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec
from senly.runtime.errors import CursorUnavailable
from senly.runtime.service import request_digest

from .artifacts import ArtifactService
from .definitions import DefinitionService
from .delivery import DeliveryService
from .domain_api import OnAssetRegistered, install_asset_domains
from .errors import AssetFailure
from .exports import AssetExportService, ObjectReader
from .revisions import AssetService
from .sources import ArtifactSourceResolver

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type CollectionAuthority = Callable[[Request, str], TrustedExecutionContext]
type TransactionAuthority = Callable[
    [Request, Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
type ExpectedVersion = Annotated[str | None, Header(alias="If-Match", pattern='^"[1-9][0-9]*"$')]


def install_assets(
    application: FastAPI,
    service: AssetService,
    authorize: Authorize,
    collection_authority: CollectionAuthority,
    cursors: CursorCodec,
    *,
    authorize_in_transaction: TransactionAuthority,
    delivery: DeliveryService | None = None,
    artifact_sources: ArtifactSourceResolver | None = None,
    object_reader: ObjectReader | None = None,
    on_asset_registered: OnAssetRegistered | None = None,
) -> None:
    @application.exception_handler(AssetFailure)
    @application.exception_handler(ContentFailure)
    async def asset_error(request: Request, error: AssetFailure | ContentFailure) -> JSONResponse:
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

    @application.exception_handler(CursorUnavailable)
    async def asset_cursor_error(request: Request, error: CursorUnavailable) -> JSONResponse:
        return await asset_error(request, AssetFailure(410, "CURSOR_EXPIRED", str(error)))

    @application.exception_handler(CycleError)
    async def workflow_cycle_error(request: Request, _error: CycleError) -> JSONResponse:
        return await asset_error(
            request, AssetFailure(422, "WORKFLOW_GRAPH_CYCLE", "流程回路需要使用有界循环容器"),
        )

    @application.exception_handler(PermissionError)
    async def asset_permission_error(request: Request, error: PermissionError) -> JSONResponse:
        return await asset_error(
            request, AssetFailure(403, "RESOURCE_DENIED", "当前主体没有所需资源权限")
        )

    router = APIRouter(prefix="/api/v1")

    def current_service(request: Request) -> AssetService:
        return AssetService(
            service.engine,
            service.schemas,
            lambda connection, context, resource, action: authorize_in_transaction(
                request, connection, context, resource, action
            ),
            kind_schemas=service.kind_schemas,
        )

    def version(value: str | None) -> str:
        if value is None:
            raise AssetFailure(428, "ASSET_VERSION_REQUIRED", "资产操作需要当前If-Match版本")
        return value[1:-1]

    def output(response: Response, body: BaseModel, name: str) -> BaseModel:
        service.schemas.validate_reference(
            f"urn:senly:lld:catalog:1.0.0#/$defs/{name}", body.model_dump(mode="json")
        )
        if isinstance(body, AssetRevisionView):
            response.headers["ETag"] = f'"{body.version}"'
        return body

    @router.get(
        "/asset-contents", response_model=AssetContentPage, operation_id="listAssetContents"
    )
    def list_contents(
        request: Request,
        response: Response,
        kind: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BaseModel:
        context = collection_authority(request, "asset_content.read")
        filters = {"kind": kind}
        digest = request_digest(
            {
                "resource": "asset-contents",
                "filters": filters,
                "purpose": context.purpose,
                "grant_id": str(context.grant_id),
            }
        )
        page = cursors.decode_page(cursor, context, digest) if cursor is not None else None
        as_of = datetime.now(UTC) if page is None else page.as_of
        current = current_service(request)
        rows = current.list_rows(context, "content", filters, limit, as_of, page)
        items = [
            current.get_content(
                authorize(request, row["content_id"], "asset_content.read"), row["content_id"]
            )
            for row in rows[:limit]
        ]
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = cursors.page(
                context, digest, last["created_at"], last["content_id"], as_of
            )
        result = AssetContentPage(items=items, next_cursor=next_cursor, as_of=as_of)
        return output(response, result, "AssetContentPage")

    @router.get(
        "/asset-revisions", response_model=AssetRevisionPage, operation_id="listAssetRevisions"
    )
    def list_revisions(
        request: Request,
        response: Response,
        kind: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        status: CatalogStatus | None = None,
        asset_id: UUID | None = None,
        project_id: UUID | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BaseModel:
        context = collection_authority(request, "asset_revision.read")
        filters = {
            "kind": kind,
            "status": None if status is None else status.value,
            "asset_id": asset_id,
            "project_id": project_id,
        }
        digest = request_digest(
            {
                "resource": "asset-revisions",
                "filters": {
                    key: str(value) if value is not None else None for key, value in filters.items()
                },
                "purpose": context.purpose,
                "grant_id": str(context.grant_id),
            }
        )
        page = cursors.decode_page(cursor, context, digest) if cursor is not None else None
        as_of = datetime.now(UTC) if page is None else page.as_of
        current = current_service(request)
        rows = current.list_rows(context, "revision", filters, limit, as_of, page)
        items = [
            current.get(
                authorize(request, row["asset_revision_id"], "asset_revision.read"),
                row["asset_revision_id"],
            )
            for row in rows[:limit]
        ]
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = cursors.page(
                context, digest, last["created_at"], last["asset_revision_id"], as_of
            )
        result = AssetRevisionPage(items=items, next_cursor=next_cursor, as_of=as_of)
        return output(response, result, "AssetRevisionPage")

    @router.post(
        "/asset-contents",
        response_model=AssetContentView,
        status_code=201,
        operation_id="createAssetContent",
    )
    def create_content(
        request: Request, response: Response, body: AssetContentInput, key: IdempotencyKey
    ) -> BaseModel:
        context = collection_authority(request, "asset_content.create")
        return output(
            response,
            current_service(request).register_content(context, body, key),
            "AssetContentView",
        )

    @router.get(
        "/asset-contents/{id}", response_model=AssetContentView, operation_id="getAssetContent"
    )
    def get_content(id: UUID, request: Request, response: Response) -> BaseModel:
        context = authorize(request, id, "asset_content.read")
        return output(
            response, current_service(request).get_content(context, id), "AssetContentView"
        )

    @router.post(
        "/asset-revisions",
        response_model=AssetRevisionView,
        status_code=201,
        operation_id="createAssetRevision",
    )
    def create_revision(
        request: Request, response: Response, body: AssetRevisionCreateInput, key: IdempotencyKey
    ) -> BaseModel:
        authorize(request, body.content_ref, "asset_content.read")
        if body.asset_id is not None:
            authorize(request, body.asset_id, "asset_revision.create")
        context = collection_authority(request, "asset_revision.create")
        return output(
            response, current_service(request).create(context, body, key), "AssetRevisionView"
        )

    @router.get(
        "/asset-revisions/{id}", response_model=AssetRevisionView, operation_id="getAssetRevision"
    )
    def get_revision(id: UUID, request: Request, response: Response) -> BaseModel:
        return output(
            response,
            current_service(request).get(authorize(request, id, "asset_revision.read"), id),
            "AssetRevisionView",
        )

    @router.get(
        "/asset-revisions/{id}/content",
        response_model=AssetRevisionContentView,
        operation_id="getAssetRevisionContent",
    )
    def read_content(id: UUID, request: Request, response: Response) -> BaseModel:
        context = authorize(request, id, "asset_revision.read")
        current = current_service(request)
        revision = current.get(context, id)
        result = current.read_published(context, id, revision.kind)
        return output(response, result, "AssetRevisionContentView")

    @router.post(
        "/asset-revisions/{id}/validate",
        response_model=AssetValidationView,
        operation_id="validateAssetRevision",
    )
    def validate_revision(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetValidationInput,
        key: IdempotencyKey,
        expected: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "asset_revision.validate")
        result = current_service(request).validate(context, id, body, version(expected), key)
        return output(response, result, "AssetValidationView")

    @router.post(
        "/asset-revisions/{id}/submit",
        response_model=AssetRevisionView,
        status_code=202,
        operation_id="submitAssetRevision",
    )
    def submit_revision(
        id: UUID,
        request: Request,
        response: Response,
        body: CatalogSubmitInput,
        key: IdempotencyKey,
        expected: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "asset_revision.submit")
        return output(
            response,
            current_service(request).transition(context, id, body, version(expected), key),
            "AssetRevisionView",
        )

    @router.post(
        "/asset-revisions/{id}/review",
        response_model=AssetRevisionView,
        operation_id="reviewAssetRevision",
    )
    def review_revision(
        id: UUID,
        request: Request,
        response: Response,
        body: CatalogReviewInput,
        key: IdempotencyKey,
        expected: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "asset_revision.review")
        return output(
            response,
            current_service(request).transition(context, id, body, version(expected), key),
            "AssetRevisionView",
        )

    @router.post(
        "/asset-revisions/{id}/publish",
        response_model=AssetRevisionView,
        operation_id="publishAssetRevision",
    )
    def publish_revision(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetRevisionPublishInput,
        key: IdempotencyKey,
        expected: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "asset_revision.publish")
        return output(
            response,
            current_service(request).transition(context, id, body, version(expected), key),
            "AssetRevisionView",
        )

    @router.post(
        "/asset-revisions/{id}/disable",
        response_model=AssetRevisionView,
        operation_id="disableAssetRevision",
    )
    def disable_revision(
        id: UUID,
        request: Request,
        response: Response,
        body: CatalogDisableInput,
        key: IdempotencyKey,
        expected: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "asset_revision.disable")
        return output(
            response,
            current_service(request).transition(context, id, body, version(expected), key),
            "AssetRevisionView",
        )

    def definitions_for(request: Request) -> DefinitionService:
        return DefinitionService(current_service(request), service.schemas)

    artifacts = ArtifactService(
        service.engine,
        service.schemas,
        None if artifact_sources is None else artifact_sources.resolve,
    )

    def exports_for(request: Request) -> AssetExportService:
        return AssetExportService(definitions_for(request), artifacts, object_reader)

    def delivery_for(request: Request) -> DeliveryService:
        if delivery is not None:
            return delivery
        return DeliveryService(
            service.engine,
            service.schemas,
            lambda context, artifact_id: authorize(request, artifact_id, "artifact.read"),
        )

    install_asset_domains(
        application,
        schemas=service.schemas,
        definitions_for=definitions_for,
        artifacts=artifacts,
        exports_for=exports_for,
        delivery_for=delivery_for,
        authorize=authorize,
        collection_authority=collection_authority,
        cursors=cursors,
        on_asset_registered=on_asset_registered,
    )

    application.include_router(router)
