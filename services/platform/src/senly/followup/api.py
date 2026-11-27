from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.engine import Engine

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.followup import store
from senly.followup.models import (
    ConsentRevokeInput,
    FollowupCreateInput,
    FollowupFactsInput,
    FollowupFailureCode,
    FollowupOutreachInput,
    FollowupPage,
    FollowupResultInput,
    FollowupReviewInput,
    FollowupSummaryView,
    FollowupView,
)
from senly.followup.service import (
    FactOrganizer,
    FollowupFailure,
    FollowupService,
    OnFollowupHandoff,
)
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


def install_followup(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    principal_name: Callable[[UUID], str | None] | None = None,
    fact_organizer: FactOrganizer | None = None,
    on_followup_handoff: OnFollowupHandoff | None = None,
    ensure_tables: bool = False,
) -> FollowupService:
    if not isinstance(engine, Engine):
        raise TypeError("followup 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = FollowupService(
        engine,
        audit,
        policies,
        principal_name=principal_name,
        fact_organizer=fact_organizer,
        on_followup_handoff=on_followup_handoff,
    )
    router = APIRouter()

    @application.exception_handler(FollowupFailure)
    async def followup_failure(request: Request, error: FollowupFailure) -> JSONResponse:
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
            raise FollowupFailure(403, FollowupFailureCode.DENIED.value, "当前请求超出授权动作")
        return authenticated, context

    @router.get(
        "/api/v1/followup/tasks",
        response_model=FollowupPage,
        operation_id="listFollowupTasks",
        openapi_extra={"x-permission": "followup.task.read"},
    )
    def list_tasks(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        status: Annotated[str | None, Query(max_length=32)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> FollowupPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "followup.task.read"
        )
        return service.list_tasks(context, status=status, query=query, cursor=cursor, limit=limit)

    @router.post(
        "/api/v1/followup/tasks",
        response_model=FollowupView,
        status_code=201,
        operation_id="createFollowupTask",
        openapi_extra={"x-permission": "followup.task.write"},
    )
    def create_task(
        body: FollowupCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FollowupView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "followup.task.write"
        )
        return service.create_task(context, body, key)

    @router.get(
        "/api/v1/followup/tasks/{followup_id}",
        response_model=FollowupView,
        operation_id="getFollowupTask",
        openapi_extra={"x-permission": "followup.task.read"},
    )
    def get_task(
        followup_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> FollowupView:
        _, context = context_for(
            request, credentials, cookie, followup_id, "followup.task.read"
        )
        return service.get_task(context, str(followup_id))

    @router.post(
        "/api/v1/followup/tasks/{followup_id}/facts",
        response_model=FollowupView,
        operation_id="saveFollowupFacts",
        openapi_extra={"x-permission": "followup.task.write"},
    )
    def save_facts(
        followup_id: UUID,
        body: FollowupFactsInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FollowupView:
        _, context = context_for(
            request, credentials, cookie, followup_id, "followup.task.write"
        )
        return service.save_facts(context, str(followup_id), body, key)

    @router.post(
        "/api/v1/followup/tasks/{followup_id}/review",
        response_model=FollowupView,
        operation_id="reviewFollowupTask",
        openapi_extra={"x-permission": "followup.task.review"},
    )
    def review_task(
        followup_id: UUID,
        body: FollowupReviewInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FollowupView:
        _, context = context_for(
            request, credentials, cookie, followup_id, "followup.task.review"
        )
        return service.review_task(context, str(followup_id), body, key)

    @router.post(
        "/api/v1/followup/tasks/{followup_id}/outreach",
        response_model=FollowupView,
        operation_id="sendFollowupOutreach",
        openapi_extra={"x-permission": "followup.task.outreach"},
    )
    def send_outreach(
        followup_id: UUID,
        body: FollowupOutreachInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FollowupView:
        _, context = context_for(
            request, credentials, cookie, followup_id, "followup.task.outreach"
        )
        return service.send_outreach(context, str(followup_id), body, key)

    @router.post(
        "/api/v1/followup/tasks/{followup_id}/result",
        response_model=FollowupView,
        operation_id="recordFollowupResult",
        openapi_extra={"x-permission": "followup.task.review"},
    )
    def record_result(
        followup_id: UUID,
        body: FollowupResultInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FollowupView:
        _, context = context_for(
            request, credentials, cookie, followup_id, "followup.task.review"
        )
        return service.record_result(context, str(followup_id), body, key)

    @router.post(
        "/api/v1/followup/tasks/{followup_id}/revoke-consent",
        response_model=FollowupSummaryView,
        operation_id="revokeFollowupConsent",
        openapi_extra={"x-permission": "followup.consent.write"},
    )
    def revoke_consent(
        followup_id: UUID,
        body: ConsentRevokeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> FollowupSummaryView:
        _, context = context_for(
            request, credentials, cookie, followup_id, "followup.consent.write"
        )
        return service.revoke_consent(context, str(followup_id), body, key)

    application.include_router(router)
    return service
