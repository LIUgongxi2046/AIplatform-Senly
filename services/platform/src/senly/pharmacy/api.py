from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.pharmacy import store
from senly.pharmacy.models import (
    IntakeInput,
    IntakeResult,
    MaterialCreateInput,
    MaterialView,
    PharmacyFailureCode,
    QueryInput,
    QueryResult,
    ReviewContext,
    ReviewCreateInput,
    ReviewView,
    TaskCreateInput,
    TaskPage,
    TaskView,
)
from senly.pharmacy.service import PharmacyFailure, PharmacyService

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_pharmacy(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    principal_name: Callable[[UUID], str | None] | None = None,
    ensure_tables: bool = False,
    content_reader: Callable[[TrustedExecutionContext, UUID], tuple[str, str, str]] | None = None,
    material_extractor: Callable[[TrustedExecutionContext, str, str, str, str], dict[str, Any]]
    | None = None,
    default_pharmacist: Callable[[], tuple[UUID, str]] | None = None,
    on_task_created: Callable[[TrustedExecutionContext, TaskView, MaterialView], str | None]
    | None = None,
    on_review_created: Callable[
        [TrustedExecutionContext, TaskView, MaterialView, ReviewView], None
    ]
    | None = None,
    on_task_archived: Callable[[TrustedExecutionContext, TaskView], None] | None = None,
) -> PharmacyService:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("pharmacy 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = PharmacyService(
        engine,
        audit,
        policies,
        principal_name=principal_name,
        content_reader=content_reader,
        material_extractor=material_extractor,
        default_pharmacist=default_pharmacist,
        on_task_created=on_task_created,
        on_review_created=on_review_created,
        on_task_archived=on_task_archived,
    )

    router = APIRouter()

    @application.exception_handler(PharmacyFailure)
    async def pharmacy_failure(request: Request, error: PharmacyFailure) -> JSONResponse:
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
            raise PharmacyFailure(
                403, PharmacyFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    @router.get(
        "/api/v1/pharmacy/tasks",
        response_model=TaskPage,
        operation_id="listPharmacyTasks",
        openapi_extra={"x-permission": "pharmacy_task.read"},
    )
    def list_tasks(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query()] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> TaskPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_task.read"
        )
        return service.list_tasks(
            context, status=status, query=query, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/pharmacy/tasks",
        response_model=TaskView,
        status_code=201,
        operation_id="createPharmacyTask",
        openapi_extra={"x-permission": "pharmacy_task.create"},
    )
    def create_task(
        body: TaskCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> TaskView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_task.create"
        )
        return service.create_task(context, body, key)

    @router.get(
        "/api/v1/pharmacy/tasks/{task_id}",
        response_model=TaskView,
        operation_id="getPharmacyTask",
        openapi_extra={"x-permission": "pharmacy_task.read"},
    )
    def get_task(
        task_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> TaskView:
        _, context = context_for(
            request, credentials, cookie, task_id, "pharmacy_task.read"
        )
        return service.get_task(context, str(task_id))

    @router.post(
        "/api/v1/pharmacy/materials",
        response_model=MaterialView,
        status_code=201,
        operation_id="createPharmacyMaterial",
        openapi_extra={"x-permission": "pharmacy_material.create"},
    )
    def create_material(
        body: MaterialCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MaterialView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_material.create"
        )
        return service.create_material(context, body, key)

    @router.get(
        "/api/v1/pharmacy/materials/{material_id}",
        response_model=MaterialView,
        operation_id="getPharmacyMaterial",
        openapi_extra={"x-permission": "pharmacy_material.read"},
    )
    def get_material(
        material_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> MaterialView:
        _, context = context_for(
            request, credentials, cookie, material_id, "pharmacy_material.read"
        )
        return service.get_material(context, str(material_id))

    @router.post(
        "/api/v1/pharmacy/queries",
        response_model=QueryResult,
        operation_id="queryPharmacyMaterial",
        openapi_extra={"x-permission": "pharmacy_material.read"},
    )
    def query_material(
        body: QueryInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> QueryResult:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_material.read"
        )
        return service.query(context, body)

    @router.get(
        "/api/v1/pharmacy/reviews/{material_id}",
        response_model=ReviewContext,
        operation_id="getPharmacyReviewContext",
        openapi_extra={"x-permission": "pharmacy_review.read"},
    )
    def get_review_context(
        material_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ReviewContext:
        _, context = context_for(
            request, credentials, cookie, material_id, "pharmacy_review.read"
        )
        return service.get_review_context(context, str(material_id))

    @router.post(
        "/api/v1/pharmacy/reviews",
        response_model=ReviewView,
        status_code=201,
        operation_id="createPharmacyReview",
        openapi_extra={"x-permission": "pharmacy_review.create"},
    )
    def create_review(
        body: ReviewCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ReviewView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_review.create"
        )
        return service.create_review(context, body, key)

    @router.post(
        "/api/v1/pharmacy/intake",
        response_model=IntakeResult,
        status_code=201,
        operation_id="intakePharmacyMaterial",
        openapi_extra={"x-permission": "pharmacy_material.create"},
    )
    def intake_material(
        body: IntakeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> IntakeResult:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_material.create"
        )
        return service.intake_material(context, body, key)

    @router.post(
        "/api/v1/pharmacy/tasks/{task_id}/archive",
        response_model=TaskView,
        operation_id="archivePharmacyTask",
        openapi_extra={"x-permission": "pharmacy_review.create"},
    )
    def archive_task(
        task_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> TaskView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "pharmacy_review.create"
        )
        return service.archive_task(context, str(task_id), key)

    application.include_router(router)
    return service
