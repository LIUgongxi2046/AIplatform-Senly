from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import (
    ModelCreateInput,
    ModelDirectoryExportInput,
    ModelPage,
    ModelPatchInput,
    ModelStatus,
    ModelView,
)
from senly.contracts.governance_models import GovernanceExportResult
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.registry import SchemaRegistry
from senly.identity.authorization import trusted_request_identity
from senly.identity.models import TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.model_gateway.errors import (
    ModelInputError,
    ModelScopeVersionConflict,
    ModelVersionRequired,
)
from senly.model_gateway.export_authority import ExportAuthentication
from senly.model_gateway.registry import ModelRegistry, ScopeGuard, validate_model_patch_input
from senly.runtime.cursors import CursorCodec
from senly.runtime.errors import CursorUnavailable
from senly.runtime.service import request_digest

type Authorize = Callable[[Request, UUID, str], TrustedExecutionContext]
type CollectionAuthority = Callable[[Request, str], TrustedExecutionContext]
type ListAuthority = Callable[
    [Request], tuple[TrustedExecutionContext | None, list[UUID], str | None]
]
type Revalidate = Callable[[Request, Connection, list[UUID], str], list[UUID]]

DIRECTORY_EXPORT_SCHEMA = "urn:senly:lld:capabilities:1.0.0#/$defs/ModelDirectoryExportInput"
GOVERNANCE_EXPORT_SCHEMA = "urn:senly:lld:governance:1.0.0#/$defs/GovernanceExportResult"


def install_model_registry(
    application: FastAPI,
    service: ModelRegistry,
    schemas: SchemaRegistry,
    authorize: Authorize,
    collection_authority: CollectionAuthority,
    cursors: CursorCodec | None = None,
    list_authority: ListAuthority | None = None,
    revalidate: Revalidate | None = None,
) -> None:
    @application.exception_handler(ModelInputError)
    async def model_input_error(request: Request, error: ModelInputError) -> JSONResponse:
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

    async def model_permission_error(request: Request, _error: Exception) -> JSONResponse:
        return JSONResponse(
            ErrorEnvelope(
                code="RESOURCE_DENIED",
                request_id=request.state.request_id,
                message="当前主体没有所需资源权限",
                recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False,
                related_refs=[],
            ).model_dump(mode="json"),
            status_code=403,
        )

    async def model_cursor_error(request: Request, _error: Exception) -> JSONResponse:
        return JSONResponse(
            ErrorEnvelope(
                code="CURSOR_EXPIRED",
                request_id=request.state.request_id,
                message="列表游标已经失效",
                recovery_action=RecoveryAction.READ_CURRENT,
                retryable=False,
                related_refs=[],
            ).model_dump(mode="json"),
            status_code=410,
        )

    if PermissionError not in application.exception_handlers:
        application.add_exception_handler(PermissionError, model_permission_error)
    if CursorUnavailable not in application.exception_handlers:
        application.add_exception_handler(CursorUnavailable, model_cursor_error)

    schemas.require_schema_references(
        [
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelCreateInput",
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelPatchInput",
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelView",
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelPage",
            DIRECTORY_EXPORT_SCHEMA,
            GOVERNANCE_EXPORT_SCHEMA,
        ]
    )
    router = APIRouter(prefix="/api/v1")

    def scope_guard(request: Request, action: str) -> ScopeGuard | None:
        callback = revalidate
        if callback is None:
            return None

        def guard(connection: Connection, model_ids: list[UUID], action: str) -> list[UUID]:
            return callback(request, connection, model_ids, action)

        return guard

    def output(response: Response, model: ModelView) -> ModelView:
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelView", model.model_dump(mode="json")
        )
        response.headers["ETag"] = f'"{model.version}"'
        return model

    @router.get("/models", response_model=ModelPage, operation_id="listModels")
    def list_models(
        request: Request,
        owner_id: UUID | None = None,
        status: ModelStatus | None = None,
        search: Annotated[str | None, Query(min_length=1, max_length=200, pattern="\\S")] = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> ModelPage:
        if cursors is None or list_authority is None:
            raise ModelInputError("模型列表缺少当前范围授权或游标配置")
        context, visible_ids, scope_version = list_authority(request)
        if context is None:
            if visible_ids:
                raise PermissionError("模型列表缺少当前范围授权")
            return ModelPage(items=[], next_cursor=None, as_of=datetime.now(UTC))
        digest = request_digest(
            {
                "resource": "models",
                "owner_id": str(owner_id) if owner_id is not None else None,
                "status": status.value if status is not None else None,
                "search": search,
                "purpose": context.purpose,
            }
        )
        page = (
            cursors.decode_page(cursor, context, digest, scope_version)
            if cursor is not None
            else None
        )
        read_guard = scope_guard(request, "model.read")
        if page is None:
            snapshot = service.read_head(
                context,
                {
                    "owner_id": str(owner_id) if owner_id is not None else None,
                    "status": status.value if status is not None else None,
                    "search": search,
                },
                context.purpose,
                read_guard,
            )
        else:
            stored = service.snapshot(context, page.as_of)
            if stored is None:
                raise CursorUnavailable("目录快照已经不可用")
            snapshot = stored
        rows = service.list_ids(
            context,
            visible_ids,
            owner_id,
            status,
            snapshot["sequence"],
            page.created_at if page is not None else None,
            page.run_id if page is not None else None,
            limit,
            search,
            read_guard,
        )
        items: list[ModelView] = []
        for row in rows[:limit]:
            authorize(request, row["model_id"], "model.read")
            items.append(ModelView.model_validate(row["document"]))
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = cursors.page(
                context,
                digest,
                last["created_at"],
                last["model_id"],
                snapshot["as_of"],
                scope_version,
            )
        result = ModelPage(items=items, next_cursor=next_cursor, as_of=snapshot["as_of"])
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelPage", result.model_dump(mode="json")
        )
        return result

    @router.post("/models", response_model=ModelView, status_code=201, operation_id="createModel")
    def create_model(
        request: Request,
        response: Response,
        body: ModelCreateInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> ModelView:
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelCreateInput", body.model_dump(mode="json")
        )
        context = collection_authority(request, "model.create")
        return output(response, service.create(context, body, key))

    @router.post(
        "/models/export",
        response_model=GovernanceExportResult,
        status_code=202,
        operation_id="exportModels",
    )
    def export_models(
        request: Request,
        body: ModelDirectoryExportInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> GovernanceExportResult:
        if list_authority is None:
            raise ModelInputError("目录导出缺少当前范围授权")
        schemas.validate_reference(
            DIRECTORY_EXPORT_SCHEMA, body.model_dump(mode="json", exclude_none=True)
        )
        context = collection_authority(request, "model.export")
        _list_context, visible_ids, scope_version = list_authority(request)
        if scope_version is None:
            raise ModelScopeVersionConflict("目录导出需要当前会话范围版本")
        authenticated = trusted_request_identity(request)
        selected = None
        if authenticated.transport == "SESSION":
            selected = (
                cast(IdentityService, request.app.state.identity_service)
                .session_view(authenticated)
                .current_scope
            )
            if selected is None:
                raise PermissionError("目录导出需要当前会话范围")
        result = service.export_directory(
            context,
            body,
            key,
            visible_ids,
            scope_version,
            ExportAuthentication(authenticated_identity=authenticated, session_scope=selected),
            scope_guard(request, "model.export"),
        )
        schemas.validate_reference(GOVERNANCE_EXPORT_SCHEMA, result.model_dump(mode="json"))
        return result

    @router.get(
        "/models/export/{id}",
        response_model=GovernanceExportResult,
        operation_id="readModelExport",
    )
    def read_model_export(id: UUID, request: Request) -> GovernanceExportResult:
        if list_authority is None:
            raise ModelInputError("导出结果读取缺少当前范围授权")
        context = collection_authority(request, "model.export")
        _list_context, visible_ids, _scope_version = list_authority(request)
        return service.export_result(context, id, visible_ids, scope_guard(request, "model.export"))

    @router.get("/models/export/{id}/content", operation_id="readModelExportContent")
    def read_model_export_content(id: UUID, request: Request) -> JSONResponse:
        if list_authority is None:
            raise ModelInputError("导出内容读取缺少当前范围授权")
        context = collection_authority(request, "model.export")
        _list_context, visible_ids, _scope_version = list_authority(request)
        return JSONResponse(
            service.export_content(context, id, visible_ids, scope_guard(request, "model.export"))
        )

    @router.get("/models/{id}", response_model=ModelView, operation_id="getModel")
    def get_model(
        id: UUID,
        request: Request,
        response: Response,
        revision: Annotated[str | None, Query(pattern="^[1-9][0-9]*$")] = None,
    ) -> ModelView:
        return output(response, service.get(authorize(request, id, "model.read"), id, revision))

    @router.patch("/models/{id}", response_model=ModelView, operation_id="updateModel")
    def update_model(
        id: UUID,
        request: Request,
        response: Response,
        body: ModelPatchInput,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
        expected: Annotated[str | None, Header(alias="If-Match", pattern='^"[1-9][0-9]*"$')] = None,
    ) -> ModelView:
        if expected is None:
            raise ModelVersionRequired("模型更新需要当前If-Match版本")
        validate_model_patch_input(body)
        schemas.validate_reference(
            "urn:senly:lld:capabilities:1.0.0#/$defs/ModelPatchInput",
            body.model_dump(mode="json", exclude_unset=True),
        )
        model = service.patch(authorize(request, id, "model.update"), id, body, expected[1:-1], key)
        return output(response, model)

    application.include_router(router)
