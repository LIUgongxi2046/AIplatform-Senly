from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from senly.acceptance import store
from senly.acceptance.models import (
    AcceptanceCreateInput,
    AcceptanceFailureCode,
    AcceptancePage,
    AcceptanceReviewInput,
    AcceptanceState,
    AcceptanceView,
    HandoverCreateInput,
    HandoverView,
    VerificationItemPage,
    VerificationItemsInput,
)
from senly.acceptance.service import AcceptanceFailure, AcceptanceService
from senly.contracts.models import ErrorEnvelope, RecoveryAction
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


def install_acceptance(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[UUID], str | None] | None = None,
    ensure_tables: bool = False,
) -> AcceptanceService:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("acceptance 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = AcceptanceService(engine, audit, policies, principal_name=display_name)

    router = APIRouter()

    @application.exception_handler(AcceptanceFailure)
    async def acceptance_failure(request: Request, error: AcceptanceFailure) -> JSONResponse:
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
            raise AcceptanceFailure(
                403, AcceptanceFailureCode.DENIED.value, "当前请求超出授权动作"
            )
        return authenticated, context

    @router.get(
        "/api/v1/acceptances",
        response_model=AcceptancePage,
        operation_id="listAcceptances",
        openapi_extra={"x-permission": "acceptance.read"},
    )
    def list_acceptances(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        state: AcceptanceState | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> AcceptancePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "acceptance.read"
        )
        return service.list_acceptances(
            context, query=query, state=state, cursor=cursor, limit=limit
        )

    @router.post(
        "/api/v1/acceptances",
        response_model=AcceptanceView,
        status_code=201,
        operation_id="createAcceptance",
        openapi_extra={"x-permission": "acceptance.create"},
    )
    def create_acceptance(
        body: AcceptanceCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AcceptanceView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "acceptance.create"
        )
        return service.create_acceptance(context, body, key)

    @router.get(
        "/api/v1/acceptances/{acceptance_id}",
        response_model=AcceptanceView,
        operation_id="getAcceptance",
        openapi_extra={"x-permission": "acceptance.read"},
    )
    def get_acceptance(
        acceptance_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AcceptanceView:
        _, context = context_for(
            request, credentials, cookie, acceptance_id, "acceptance.read"
        )
        return service.get_acceptance(context, str(acceptance_id))

    @router.post(
        "/api/v1/acceptances/{acceptance_id}/review",
        response_model=AcceptanceView,
        operation_id="reviewAcceptance",
        openapi_extra={"x-permission": "acceptance.review"},
    )
    def review_acceptance(
        acceptance_id: UUID,
        body: AcceptanceReviewInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AcceptanceView:
        _, context = context_for(
            request, credentials, cookie, acceptance_id, "acceptance.review"
        )
        return service.review_acceptance(context, str(acceptance_id), body, key)

    @router.get(
        "/api/v1/acceptances/{acceptance_id}/items",
        response_model=VerificationItemPage,
        operation_id="listAcceptanceItems",
        openapi_extra={"x-permission": "acceptance.read"},
    )
    def list_acceptance_items(
        acceptance_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> VerificationItemPage:
        _, context = context_for(
            request, credentials, cookie, acceptance_id, "acceptance.read"
        )
        return service.list_items(context, str(acceptance_id))

    @router.post(
        "/api/v1/acceptances/{acceptance_id}/items",
        response_model=VerificationItemPage,
        operation_id="recordAcceptanceItems",
        openapi_extra={"x-permission": "acceptance.record"},
    )
    def record_acceptance_items(
        acceptance_id: UUID,
        body: VerificationItemsInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> VerificationItemPage:
        _, context = context_for(
            request, credentials, cookie, acceptance_id, "acceptance.record"
        )
        return service.record_items(context, str(acceptance_id), body, key)

    @router.get(
        "/api/v1/acceptances/{acceptance_id}/handover",
        response_model=HandoverView | None,
        operation_id="getAcceptanceHandover",
        openapi_extra={"x-permission": "acceptance.read"},
    )
    def get_acceptance_handover(
        acceptance_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> HandoverView | None:
        _, context = context_for(
            request, credentials, cookie, acceptance_id, "acceptance.read"
        )
        return service.get_handover(context, str(acceptance_id))

    @router.post(
        "/api/v1/acceptances/{acceptance_id}/handover",
        response_model=HandoverView,
        status_code=201,
        operation_id="createAcceptanceHandover",
        openapi_extra={"x-permission": "acceptance.handover"},
    )
    def create_acceptance_handover(
        acceptance_id: UUID,
        body: HandoverCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> HandoverView:
        _, context = context_for(
            request, credentials, cookie, acceptance_id, "acceptance.handover"
        )
        return service.create_handover(context, str(acceptance_id), body, key)

    application.include_router(router)
    return service
