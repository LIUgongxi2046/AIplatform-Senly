from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.semantics import store
from senly.semantics.models import (
    DirectoryPage,
    DisableInput,
    MappingCreateInput,
    MappingPage,
    MappingStatus,
    MappingView,
    MetricCreateInput,
    MetricPage,
    MetricStatus,
    MetricView,
    PublishInput,
    SemanticsFailureCode,
)
from senly.semantics.service import SemanticsFailure, SemanticsService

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


def install_semantics(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    ensure_tables: bool = False,
) -> SemanticsService:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("semantics 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = SemanticsService(engine, audit, policies, principal_name=display_name)

    router = APIRouter()

    @application.exception_handler(SemanticsFailure)
    async def semantics_failure(request: Request, error: SemanticsFailure) -> JSONResponse:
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
        resource: UUID,
        action: str,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        del cookie
        authenticated, context = authorize(request, resource, action, credentials)
        if context.action != action:
            raise SemanticsFailure(
                403, SemanticsFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    @router.get(
        "/api/v1/semantics/directory",
        response_model=DirectoryPage,
        operation_id="listSemanticsDirectory",
        openapi_extra={"x-permission": "metric.read"},
    )
    def list_directory(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        query: Annotated[str | None, Query(max_length=200)] = None,
        kind: Annotated[str | None, Query()] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> DirectoryPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "metric.read"
        )
        return service.list_directory(
            context, query=query, kind=kind, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/semantics/metrics",
        response_model=MetricPage,
        operation_id="listMetrics",
        openapi_extra={"x-permission": "metric.read"},
    )
    def list_metrics(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: MetricStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> MetricPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "metric.read"
        )
        return service.list_metrics(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/semantics/metrics",
        response_model=MetricView,
        status_code=201,
        operation_id="createMetric",
        openapi_extra={"x-permission": "metric.create"},
    )
    def create_metric(
        body: MetricCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MetricView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "metric.create"
        )
        view = service.create_metric(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/semantics/metrics/{metric_id}",
        response_model=MetricView,
        operation_id="getMetric",
        openapi_extra={"x-permission": "metric.read"},
    )
    def get_metric(
        metric_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> MetricView:
        _, context = context_for(
            request, credentials, cookie, metric_id, "metric.read"
        )
        return service.get_metric(context, str(metric_id))

    @router.patch(
        "/api/v1/semantics/metrics/{metric_id}",
        response_model=MetricView,
        operation_id="updateMetric",
        openapi_extra={"x-permission": "metric.update_draft"},
    )
    def patch_metric(
        metric_id: UUID,
        body: MetricCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        if_match: ExpectedVersion = None,
    ) -> MetricView:
        _, context = context_for(
            request, credentials, cookie, metric_id, "metric.update_draft"
        )
        view = service.patch_metric(
            context, str(metric_id), body, expected(if_match) or "1"
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/semantics/metrics/{metric_id}/revisions",
        response_model=MetricView,
        operation_id="reviseMetric",
        status_code=201,
        openapi_extra={"x-permission": "metric.update_draft"},
    )
    def revise_metric(
        metric_id: UUID,
        body: MetricCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> MetricView:
        _, context = context_for(request, credentials, cookie, metric_id, "metric.update_draft")
        if if_match is None:
            raise SemanticsFailure(428, "SEMANTICS_VERSION_REQUIRED", "登记修订需要当前发布版本")
        view = service.create_metric(
            context, body, key, previous_id=str(metric_id), expected_version=expected(if_match),
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/semantics/metrics/{metric_id}/publish",
        response_model=MetricView,
        operation_id="publishMetric",
        openapi_extra={"x-permission": "metric.publish"},
    )
    def publish_metric(
        metric_id: UUID,
        body: PublishInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MetricView:
        _, context = context_for(
            request, credentials, cookie, metric_id, "metric.publish"
        )
        view = service.publish_metric(context, str(metric_id), body, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/semantics/metrics/{metric_id}/disable",
        response_model=MetricView,
        operation_id="disableMetric",
        openapi_extra={"x-permission": "metric.disable"},
    )
    def disable_metric(
        metric_id: UUID,
        body: DisableInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MetricView:
        _, context = context_for(
            request, credentials, cookie, metric_id, "metric.disable"
        )
        view = service.disable_metric(context, str(metric_id), body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/semantics/object-mappings",
        response_model=MappingPage,
        operation_id="listObjectMappings",
        openapi_extra={"x-permission": "object_mapping.read"},
    )
    def list_mappings(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: MappingStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> MappingPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "object_mapping.read"
        )
        return service.list_mappings(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/semantics/object-mappings",
        response_model=MappingView,
        status_code=201,
        operation_id="createObjectMapping",
        openapi_extra={"x-permission": "object_mapping.create"},
    )
    def create_mapping(
        body: MappingCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MappingView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "object_mapping.create"
        )
        view = service.create_mapping(context, body, key)
        etag(response, view.version)
        return view

    application.include_router(router)
    return service
