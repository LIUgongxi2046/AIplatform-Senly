from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.suppliers import store
from senly.suppliers.models import (
    MaterialCreateInput,
    MaterialPage,
    MaterialView,
    ProfileCreateInput,
    ProfilePage,
    ProfileView,
    ReviewCreateInput,
    ReviewView,
    SubmissionContext,
    SubmissionCreateInput,
    SubmissionView,
    SuppliersFailureCode,
)
from senly.suppliers.service import SuppliersFailure, SuppliersService

type Authorize = Callable[
    [Request, UUID, str, HTTPAuthorizationCredentials | None],
    tuple[AuthenticatedIdentity, TrustedExecutionContext],
]

COLLECTION_RESOURCE = UUID(int=0)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
]


def install_suppliers(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    principal_name: Callable[[UUID], str | None] | None = None,
    on_review_created: Callable[
        [TrustedExecutionContext, ProfileView, MaterialView, ReviewView], None
    ]
    | None = None,
    ensure_tables: bool = False,
) -> SuppliersService:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("suppliers 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = SuppliersService(
        engine,
        audit,
        policies,
        principal_name=principal_name,
        on_review_created=on_review_created,
    )

    router = APIRouter()

    @application.exception_handler(SuppliersFailure)
    async def suppliers_failure(request: Request, error: SuppliersFailure) -> JSONResponse:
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
            raise SuppliersFailure(
                403, SuppliersFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    @router.get(
        "/api/v1/suppliers/profiles",
        response_model=ProfilePage,
        operation_id="listSupplierProfiles",
        openapi_extra={"x-permission": "supplier_profile.read"},
    )
    def list_profiles(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ProfilePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_profile.read"
        )
        return service.list_profiles(context, query=query, cursor=cursor, limit=limit)

    @router.post(
        "/api/v1/suppliers/profiles",
        response_model=ProfileView,
        status_code=201,
        operation_id="createSupplierProfile",
        openapi_extra={"x-permission": "supplier_profile.create"},
    )
    def create_profile(
        body: ProfileCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ProfileView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_profile.create"
        )
        return service.create_profile(context, body, key)

    @router.get(
        "/api/v1/suppliers/profiles/{supplier_id}",
        response_model=ProfileView,
        operation_id="getSupplierProfile",
        openapi_extra={"x-permission": "supplier_profile.read"},
    )
    def get_profile(
        supplier_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ProfileView:
        _, context = context_for(
            request, credentials, cookie, supplier_id, "supplier_profile.read"
        )
        return service.get_profile(context, str(supplier_id))

    @router.get(
        "/api/v1/suppliers/materials",
        response_model=MaterialPage,
        operation_id="listSupplierMaterials",
        openapi_extra={"x-permission": "supplier_material.read"},
    )
    def list_materials(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        supplier_id: Annotated[str, Query()],
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> MaterialPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_material.read"
        )
        return service.list_materials(
            context, supplier_id=supplier_id, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/suppliers/materials",
        response_model=MaterialView,
        status_code=201,
        operation_id="createSupplierMaterial",
        openapi_extra={"x-permission": "supplier_material.create"},
    )
    def create_material(
        body: MaterialCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> MaterialView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_material.create"
        )
        return service.create_material(context, body, key)

    @router.get(
        "/api/v1/suppliers/materials/{material_id}",
        response_model=MaterialView,
        operation_id="getSupplierMaterial",
        openapi_extra={"x-permission": "supplier_material.read"},
    )
    def get_material(
        material_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> MaterialView:
        _, context = context_for(
            request, credentials, cookie, material_id, "supplier_material.read"
        )
        return service.get_material(context, str(material_id))

    @router.post(
        "/api/v1/suppliers/reviews",
        response_model=ReviewView,
        status_code=201,
        operation_id="createSupplierReview",
        openapi_extra={"x-permission": "supplier_review.create"},
    )
    def create_review(
        body: ReviewCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ReviewView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_review.create"
        )
        return service.create_review(context, body, key)

    @router.get(
        "/api/v1/suppliers/submissions",
        response_model=SubmissionContext,
        operation_id="getSupplierSubmissionContext",
        openapi_extra={"x-permission": "supplier_submission.read"},
    )
    def get_submission_context(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        supplier_id: Annotated[str, Query()],
        material_id: Annotated[str, Query()],
    ) -> SubmissionContext:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_submission.read"
        )
        return service.get_submission_context(context, supplier_id, material_id)

    @router.post(
        "/api/v1/suppliers/submissions",
        response_model=SubmissionView,
        status_code=201,
        operation_id="createSupplierSubmission",
        openapi_extra={"x-permission": "supplier_submission.create"},
    )
    def create_submission(
        body: SubmissionCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SubmissionView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "supplier_submission.create"
        )
        return service.create_submission(context, body, key)

    @router.get(
        "/api/v1/suppliers/submissions/{submission_id}",
        response_model=SubmissionView,
        operation_id="getSupplierSubmission",
        openapi_extra={"x-permission": "supplier_submission.read"},
    )
    def get_submission(
        submission_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SubmissionView:
        _, context = context_for(
            request, credentials, cookie, submission_id, "supplier_submission.read"
        )
        return service.get_submission(context, str(submission_id))

    application.include_router(router)
    return service
