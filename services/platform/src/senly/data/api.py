from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.data_models import (
    DataProductCreateInput,
    DataProductPage,
    DataProductPatchInput,
    DataProductView,
    DataQualityState,
    DataResourceStatus,
    DataSyncInput,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.data import store
from senly.data.models import (
    AppTablePage,
    AppTableView,
    BatchStatus,
    DataFailureCode,
    LineageView,
    QualityRuleInput,
    QualityRuleView,
    RecordPage,
    RecordPatchInput,
    RecordView,
    RecoveryCreateInput,
    RecoveryPage,
    RecoveryRecordView,
    SourceDependencyView,
    SourcePage,
    SourcePatchInput,
    SourceStatus,
    SourceSummaryView,
    SourceView,
    StructureCandidateInput,
    StructureCandidateView,
    SyncBatchInput,
    SyncBatchPage,
    SyncBatchView,
)
from senly.data.service import DataFailure, DataOnboarding
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]
ExpectedVersion = Annotated[
    str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')
]


def install_data(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[UUID], str | None] | None = None,
    ensure_tables: bool = False,
) -> None:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("data 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = DataOnboarding(engine, audit, policies, principal_name=display_name)

    def name_of(identity: AuthenticatedIdentity) -> str:
        if display_name is not None:
            label = display_name(identity.principal_id)
            if label is not None and label.strip():
                return label
        return str(identity.principal_id)

    router = APIRouter()

    @application.exception_handler(DataFailure)
    async def data_failure(request: Request, error: DataFailure) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code == 503:
            action = RecoveryAction.CONTACT_OWNER
        envelope = ErrorEnvelope(
            code=error.code,
            request_id=request.state.request_id,
            message=error.message,
            recovery_action=action,
            retryable=False,
            related_refs=[],
        )
        return JSONResponse(envelope.model_dump(mode="json"), status_code=error.status_code)

    def context_for(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None,
        cookie: str | None,
        action: str,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del cookie
        authenticated, context = authorize(
            request, COLLECTION_RESOURCE, action, credentials
        )
        if context.action != action:
            raise DataFailure(
                403, DataFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    @router.get("/api/v1/data-products", response_model=DataProductPage,
                operation_id="listDataProducts", openapi_extra={"x-permission": "data_product.read"})
    def list_products(
        request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        source_id: UUID | None = None, owner_id: UUID | None = None, status: DataResourceStatus | None = None,
        quality_state: DataQualityState | None = None, search: Annotated[str | None, Query(max_length=200)] = None,
        cursor: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> DataProductPage:
        _, context = context_for(request, credentials, cookie, "data_product.read")
        return service.list_products(context, source_id=source_id, owner_id=owner_id, status=status,
                                     quality_state=quality_state, search=search, cursor=cursor, limit=limit)

    @router.get("/api/v1/data-products/{resource_id}", response_model=DataProductView,
                operation_id="getDataProduct", openapi_extra={"x-permission": "data_product.read"})
    def get_product(
        resource_id: UUID, request: Request, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        revision: Annotated[str | None, Query(pattern=r"^[1-9][0-9]{0,17}$")] = None,
    ) -> DataProductView:
        _, context = context_for(request, credentials, cookie, "data_product.read")
        view = service.get_product(context, resource_id, revision)
        etag(response, view.version)
        return view

    @router.post("/api/v1/data-products", response_model=DataProductView, status_code=201,
                 operation_id="createDataProduct", openapi_extra={"x-permission": "data_product.create"})
    def create_product(
        body: DataProductCreateInput, request: Request, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)], key: IdempotencyKey,
    ) -> DataProductView:
        _, context = context_for(request, credentials, cookie, "data_product.create")
        view = service.save_product(context, body.definition, key)
        etag(response, view.version)
        return view

    @router.patch("/api/v1/data-products/{resource_id}", response_model=DataProductView,
                  operation_id="patchDataProduct", openapi_extra={"x-permission": "data_product.update_draft"})
    def patch_product(
        resource_id: UUID, body: DataProductPatchInput, request: Request, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)], key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> DataProductView:
        _, context = context_for(request, credentials, cookie, "data_product.update_draft")
        view = service.save_product(context, body.definition, key, resource_id, expected(if_match))
        etag(response, view.version)
        return view

    @router.post("/api/v1/data-products/{resource_id}/sync", response_model=DataProductView,
                 status_code=202, operation_id="syncDataProduct",
                 openapi_extra={"x-permission": "data_product.sync"})
    def sync_product(
        resource_id: UUID, body: DataSyncInput, request: Request, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)], key: IdempotencyKey,
    ) -> DataProductView:
        _, context = context_for(request, credentials, cookie, "data_product.sync")
        view = service.sync_product(context, resource_id, body, key)
        etag(response, view.version)
        return view

    # 数据来源

    @router.get(
        "/api/v1/data/sources",
        response_model=SourcePage,
        operation_id="listDataSources",
        openapi_extra={"x-permission": "source_connection.read"},
    )
    def list_sources(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: SourceStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> SourcePage:
        _, context = context_for(
            request, credentials, cookie, "source_connection.read"
        )
        return service.list_sources(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/data/sources/summary",
        response_model=SourceSummaryView,
        operation_id="getDataSourceSummary",
        openapi_extra={"x-permission": "source_connection.read"},
    )
    def source_summary(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SourceSummaryView:
        _, context = context_for(
            request, credentials, cookie, "source_connection.read"
        )
        return service.source_summary(context)

    @router.get(
        "/api/v1/data/sources/{source_id}",
        response_model=SourceView,
        operation_id="getDataSource",
        openapi_extra={"x-permission": "source_connection.read"},
    )
    def get_source(
        source_id: str,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SourceView:
        _, context = context_for(
            request, credentials, cookie, "source_connection.read"
        )
        return service.get_source(context, source_id)

    @router.patch(
        "/api/v1/data/sources/{source_id}",
        response_model=SourceView,
        operation_id="updateDataSource",
        openapi_extra={"x-permission": "source_connection.update"},
    )
    def update_source(
        source_id: str,
        body: SourcePatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> SourceView:
        authenticated, context = context_for(
            request, credentials, cookie, "source_connection.update"
        )
        view = service.update_source(
            context, source_id, body, expected(if_match), key, name_of(authenticated)
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/data/sources/{source_id}/validate",
        response_model=SourceView,
        operation_id="validateDataSource",
        openapi_extra={"x-permission": "source_connection.validate"},
    )
    def validate_source(
        source_id: str,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SourceView:
        _, context = context_for(
            request, credentials, cookie, "source_connection.validate"
        )
        view = service.validate_source(context, source_id, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/data/sources/{source_id}/quality-rule",
        response_model=QualityRuleView,
        operation_id="getQualityRule",
        openapi_extra={"x-permission": "source_connection.read"},
    )
    def get_quality_rule(
        source_id: str,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> QualityRuleView:
        _, context = context_for(
            request, credentials, cookie, "source_connection.read"
        )
        return service.get_quality_rule(context, source_id)

    @router.post(
        "/api/v1/data/sources/{source_id}/quality-rule",
        response_model=QualityRuleView,
        operation_id="saveQualityRule",
        openapi_extra={"x-permission": "source_connection.update_quality_rule"},
    )
    def save_quality_rule(
        source_id: str,
        body: QualityRuleInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> QualityRuleView:
        authenticated, context = context_for(
            request, credentials, cookie, "source_connection.update_quality_rule"
        )
        view = service.save_quality_rule(
            context, source_id, body, expected(if_match), key, name_of(authenticated)
        )
        etag(response, view.version)
        return view

    # 同步批次

    @router.get(
        "/api/v1/data/batches",
        response_model=SyncBatchPage,
        operation_id="listSyncBatches",
        openapi_extra={"x-permission": "data_sync.read"},
    )
    def list_batches(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: BatchStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        source_id: Annotated[str | None, Query(max_length=64)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> SyncBatchPage:
        _, context = context_for(
            request, credentials, cookie, "data_sync.read"
        )
        return service.list_batches(
            context,
            status=status,
            query=query,
            source_id=source_id,
            cursor=cursor,
            limit=limit,
        )

    @router.get(
        "/api/v1/data/batches/{batch_id}",
        response_model=SyncBatchView,
        operation_id="getSyncBatch",
        openapi_extra={"x-permission": "data_sync.read"},
    )
    def get_batch(
        batch_id: str,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SyncBatchView:
        _, context = context_for(
            request, credentials, cookie, "data_sync.read"
        )
        return service.get_batch(context, batch_id)

    @router.post(
        "/api/v1/data/batches",
        response_model=SyncBatchView,
        status_code=201,
        operation_id="registerSyncBatch",
        openapi_extra={"x-permission": "data_sync.write"},
    )
    def register_batch(
        body: SyncBatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SyncBatchView:
        _, context = context_for(
            request, credentials, cookie, "data_sync.write"
        )
        view = service.register_batch(context, body, key)
        etag(response, view.version)
        return view

    # 来源依赖与关系

    @router.get(
        "/api/v1/data/sources/{source_id}/dependencies",
        response_model=SourceDependencyView,
        operation_id="getSourceDependencies",
        openapi_extra={"x-permission": "source_connection.read"},
    )
    def source_dependencies(
        source_id: str,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SourceDependencyView:
        _, context = context_for(
            request, credentials, cookie, "source_connection.read"
        )
        return service.source_dependencies(context, source_id)

    @router.get(
        "/api/v1/data/lineage",
        response_model=LineageView,
        operation_id="getDataLineage",
        openapi_extra={"x-permission": "data_lineage.read"},
    )
    def lineage(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> LineageView:
        _, context = context_for(
            request, credentials, cookie, "data_lineage.read"
        )
        return service.lineage(context)

    @router.get(
        "/api/v1/data/lineage/export",
        response_model=dict[str, object],
        operation_id="exportDataLineage",
        openapi_extra={"x-permission": "data_lineage.export"},
    )
    def lineage_export(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> dict[str, object]:
        _, context = context_for(
            request, credentials, cookie, "data_lineage.export"
        )
        return service.lineage_export(context)

    # 应用数据库

    @router.get(
        "/api/v1/data/tables",
        response_model=AppTablePage,
        operation_id="listDataTables",
        openapi_extra={"x-permission": "data_table.read"},
    )
    def list_tables(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AppTablePage:
        _, context = context_for(
            request, credentials, cookie, "data_table.read"
        )
        return service.list_tables(context)

    @router.get(
        "/api/v1/data/tables/{table_id}",
        response_model=AppTableView,
        operation_id="getDataTable",
        openapi_extra={"x-permission": "data_table.read"},
    )
    def get_table(
        table_id: str,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AppTableView:
        _, context = context_for(
            request, credentials, cookie, "data_table.read"
        )
        return service.get_table(context, table_id)

    @router.get(
        "/api/v1/data/tables/{table_id}/records",
        response_model=RecordPage,
        operation_id="listDataRecords",
        openapi_extra={"x-permission": "data_table.read"},
    )
    def list_records(
        table_id: str,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> RecordPage:
        _, context = context_for(
            request, credentials, cookie, "data_table.read"
        )
        return service.list_records(context, table_id)

    @router.patch(
        "/api/v1/data/tables/{table_id}/records/{record_id}",
        response_model=RecordView,
        operation_id="updateDataRecord",
        openapi_extra={"x-permission": "data_table.write"},
    )
    def update_record(
        table_id: str,
        record_id: str,
        body: RecordPatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> RecordView:
        _, context = context_for(
            request, credentials, cookie, "data_table.write"
        )
        view = service.update_record(
            context, table_id, record_id, body, expected(if_match), key
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/data/tables/{table_id}/structure-candidates",
        response_model=StructureCandidateView,
        status_code=201,
        operation_id="saveStructureCandidate",
        openapi_extra={"x-permission": "data_table.write"},
    )
    def save_structure_candidate(
        table_id: str,
        body: StructureCandidateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> StructureCandidateView:
        _, context = context_for(
            request, credentials, cookie, "data_table.write"
        )
        view = service.save_structure_candidate(context, table_id, body, key)
        etag(response, view.version)
        return view

    # 依赖服务恢复

    @router.get(
        "/api/v1/data/recovery",
        response_model=RecoveryPage,
        operation_id="getDependencyRecovery",
        openapi_extra={"x-permission": "data_recovery.read"},
    )
    def recovery_page(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        run_id: Annotated[str | None, Query(max_length=64)] = None,
    ) -> RecoveryPage:
        _, context = context_for(
            request, credentials, cookie, "data_recovery.read"
        )
        return service.recovery_page(context, run_id)

    @router.post(
        "/api/v1/data/recovery",
        response_model=RecoveryRecordView,
        status_code=201,
        operation_id="createRecoveryRecord",
        openapi_extra={"x-permission": "data_recovery.write"},
    )
    def create_recovery(
        body: RecoveryCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> RecoveryRecordView:
        _, context = context_for(
            request, credentials, cookie, "data_recovery.write"
        )
        view = service.create_recovery(context, body, key)
        etag(response, "1")
        return view

    application.include_router(router)
