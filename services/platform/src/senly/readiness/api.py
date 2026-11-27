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
from senly.readiness.models import (
    PlanningApproveInput,
    PlanningExitInput,
    PlanningReviewInput,
    ReadinessCreateInput,
    ReadinessDecision,
    ReadinessPage,
    ReadinessPatchInput,
    ReadinessView,
    ResourceDecisionInput,
    ResourceDecisionPage,
    ResourceDecisionView,
    UseCaseCreateInput,
    UseCasePage,
    UseCasePatchInput,
    UseCaseView,
)
from senly.readiness.service import PrincipalName, ReadinessFailure, ReadinessService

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


def install_readiness(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    principal_name: PrincipalName | None = None,
) -> ReadinessService:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("readiness 需要 SQLAlchemy Engine")
    service = ReadinessService(
        engine,
        audit,
        policies,
        principal_name=principal_name,
    )
    router = APIRouter()

    @application.exception_handler(ReadinessFailure)
    async def readiness_failure(request: Request, error: ReadinessFailure) -> JSONResponse:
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
            raise ReadinessFailure(403, "READINESS_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    @router.get(
        "/api/v1/use-cases",
        response_model=UseCasePage,
        operation_id="listUseCases",
        openapi_extra={"x-permission": "use_case.read"},
    )
    def list_use_cases(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        opportunity_id: UUID | None = None,
        owner_id: UUID | None = None,
        status: Annotated[str | None, Query(max_length=32)] = None,
        scene_code: Annotated[str | None, Query(max_length=64)] = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> UseCasePage:
        _, context = context_for(request, credentials, cookie, COLLECTION_RESOURCE, "use_case.read")
        return service.list_use_cases(
            context,
            opportunity_id=opportunity_id,
            owner_id=owner_id,
            status=status,
            scene_code=scene_code,
            query=query,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    @router.post(
        "/api/v1/use-cases",
        response_model=UseCaseView,
        status_code=201,
        operation_id="createUseCase",
        openapi_extra={"x-permission": "use_case.create"},
    )
    def create_use_case(
        body: UseCaseCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> UseCaseView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "use_case.create"
        )
        view = service.create_use_case(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/use-cases/{use_case_id}",
        response_model=UseCaseView,
        operation_id="getUseCase",
        openapi_extra={"x-permission": "use_case.read"},
    )
    def get_use_case(
        use_case_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> UseCaseView:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.read")
        return service.get_use_case(context, use_case_id)

    @router.patch(
        "/api/v1/use-cases/{use_case_id}",
        response_model=UseCaseView,
        operation_id="patchUseCase",
        openapi_extra={"x-permission": "use_case.update"},
    )
    def patch_use_case(
        use_case_id: UUID,
        body: UseCasePatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> UseCaseView:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.update")
        view = service.patch_use_case(context, use_case_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/use-cases/{use_case_id}/review",
        response_model=UseCaseView,
        operation_id="reviewUseCase",
        openapi_extra={"x-permission": "use_case.review"},
    )
    def review_use_case(
        use_case_id: UUID,
        body: PlanningReviewInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> UseCaseView:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.review")
        view = service.review_use_case(context, use_case_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/use-cases/{use_case_id}/approve",
        response_model=UseCaseView,
        operation_id="approveUseCase",
        openapi_extra={"x-permission": "use_case.approve"},
    )
    def approve_use_case(
        use_case_id: UUID,
        body: PlanningApproveInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> UseCaseView:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.approve")
        view = service.approve_use_case(context, use_case_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/use-cases/{use_case_id}/exit",
        response_model=UseCaseView,
        operation_id="exitUseCase",
        openapi_extra={"x-permission": "use_case.exit"},
    )
    def exit_use_case(
        use_case_id: UUID,
        body: PlanningExitInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> UseCaseView:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.exit")
        view = service.exit_use_case(context, use_case_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/use-cases/{use_case_id}/resource-decisions",
        response_model=ResourceDecisionPage,
        operation_id="listResourceDecisions",
        openapi_extra={"x-permission": "use_case.read"},
    )
    def list_resource_decisions(
        use_case_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ResourceDecisionPage:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.read")
        return service.list_resource_decisions(context, use_case_id)

    @router.post(
        "/api/v1/use-cases/{use_case_id}/resource-decisions",
        response_model=ResourceDecisionView,
        status_code=201,
        operation_id="createResourceDecision",
        openapi_extra={"x-permission": "use_case.review"},
    )
    def create_resource_decision(
        use_case_id: UUID,
        body: ResourceDecisionInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ResourceDecisionView:
        _, context = context_for(request, credentials, cookie, use_case_id, "use_case.review")
        view = service.create_resource_decision(context, use_case_id, body, key)
        etag(response, "1")
        return view

    @router.get(
        "/api/v1/readiness",
        response_model=ReadinessPage,
        operation_id="listReadiness",
        openapi_extra={"x-permission": "readiness.read"},
    )
    def list_readiness(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        use_case_id: UUID | None = None,
        decision: ReadinessDecision | None = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ReadinessPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "readiness.read"
        )
        return service.list_readiness(
            context,
            use_case_id=use_case_id,
            decision=decision,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    @router.post(
        "/api/v1/readiness",
        response_model=ReadinessView,
        status_code=201,
        operation_id="createReadiness",
        openapi_extra={"x-permission": "readiness.create"},
    )
    def create_readiness(
        body: ReadinessCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ReadinessView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "readiness.create"
        )
        view = service.create_readiness(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/readiness/{readiness_id}",
        response_model=ReadinessView,
        operation_id="getReadiness",
        openapi_extra={"x-permission": "readiness.read"},
    )
    def get_readiness(
        readiness_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ReadinessView:
        _, context = context_for(request, credentials, cookie, readiness_id, "readiness.read")
        return service.get_readiness(context, readiness_id)

    @router.patch(
        "/api/v1/readiness/{readiness_id}",
        response_model=ReadinessView,
        operation_id="patchReadiness",
        openapi_extra={"x-permission": "readiness.update"},
    )
    def patch_readiness(
        readiness_id: UUID,
        body: ReadinessPatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ReadinessView:
        _, context = context_for(request, credentials, cookie, readiness_id, "readiness.update")
        view = service.patch_readiness(context, readiness_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/readiness/{readiness_id}/review",
        response_model=ReadinessView,
        operation_id="reviewReadiness",
        openapi_extra={"x-permission": "readiness.review"},
    )
    def review_readiness(
        readiness_id: UUID,
        body: PlanningReviewInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ReadinessView:
        _, context = context_for(request, credentials, cookie, readiness_id, "readiness.review")
        view = service.review_readiness(context, readiness_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/readiness/{readiness_id}/approve",
        response_model=ReadinessView,
        operation_id="approveReadiness",
        openapi_extra={"x-permission": "readiness.approve"},
    )
    def approve_readiness(
        readiness_id: UUID,
        body: PlanningApproveInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ReadinessView:
        _, context = context_for(request, credentials, cookie, readiness_id, "readiness.approve")
        view = service.approve_readiness(context, readiness_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/readiness/{readiness_id}/exit",
        response_model=ReadinessView,
        operation_id="exitReadiness",
        openapi_extra={"x-permission": "readiness.exit"},
    )
    def exit_readiness(
        readiness_id: UUID,
        body: PlanningExitInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ReadinessView:
        _, context = context_for(request, credentials, cookie, readiness_id, "readiness.exit")
        view = service.exit_readiness(context, readiness_id, body, expected(if_match), key)
        etag(response, view.version)
        return view

    application.include_router(router)
    return service
