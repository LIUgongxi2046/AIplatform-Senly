from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime, BaseModel, ConfigDict

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.opportunities import store
from senly.opportunities.models import (
    EvidenceCreateInput,
    EvidencePage,
    EvidenceView,
    ExitCreateInput,
    ExitPage,
    ExitReceiptInput,
    ExitView,
    HistoryPage,
    RequestAcceptanceInput,
    RequestCancelInput,
    RequestCreateInput,
    RequestPatchInput,
    RequestStatus,
    RequestTransitionInput,
    ReviewCreateInput,
    ReviewView,
    RoadmapCreateInput,
    RoadmapPage,
    RoadmapView,
    SceneCreateInput,
    ScenePage,
    SceneView,
    ScoreCreateInput,
    ScorePage,
    ScoreView,
    ServiceRequestPage,
    ServiceRequestSummary,
    ServiceRequestView,
)
from senly.opportunities.service import (
    ExitAuthority,
    Opportunities,
    OpportunityFailure,
    PrincipalName,
    ReadinessMatch,
    ReadinessReader,
)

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


class SceneHistoryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[dict[str, object]]
    as_of: AwareDatetime


def install_opportunities(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    display_name: Callable[[AuthenticatedIdentity], str] | None = None,
    principal_name: PrincipalName | None = None,
    readiness_reader: ReadinessReader | None = None,
    readiness_match: ReadinessMatch | None = None,
    exit_authority: ExitAuthority | None = None,
    ensure_tables: bool = False,
) -> None:
    from sqlalchemy.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("opportunities 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = Opportunities(
        engine,
        audit,
        policies,
        principal_name=principal_name,
        readiness_reader=readiness_reader,
        readiness_match=readiness_match,
        exit_authority=exit_authority,
    )

    def principal_label(identity: AuthenticatedIdentity) -> str:
        return str(identity.principal_id)

    name_of: Callable[[AuthenticatedIdentity], str] = display_name or principal_label
    router = APIRouter()

    @application.exception_handler(OpportunityFailure)
    async def opportunity_failure(
        request: Request, error: OpportunityFailure
    ) -> JSONResponse:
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
            raise OpportunityFailure(403, "OPPORTUNITY_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    def etag(response: Response, version: str) -> None:
        response.headers["ETag"] = '"' + version + '"'

    def expected(header: str | None) -> str | None:
        return None if header is None else header[1:-1]

    @router.get(
        "/api/v1/opportunities/requests",
        response_model=ServiceRequestPage,
        operation_id="listServiceRequests",
        openapi_extra={"x-permission": "service_request.read"},
    )
    def list_requests(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        scope: Annotated[str, Query(pattern="^(mine|organization)$")] = "mine",
        status: RequestStatus | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ServiceRequestPage:
        action = "service_request.manage" if scope == "organization" else "service_request.read"
        _, context = context_for(request, credentials, cookie, COLLECTION_RESOURCE, action)
        return service.list_requests(
            context,
            status=status,
            query=query,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
            organization_scope=scope == "organization",
        )

    @router.get(
        "/api/v1/opportunities/requests/summary",
        response_model=ServiceRequestSummary,
        operation_id="summarizeServiceRequests",
        openapi_extra={"x-permission": "service_request.read"},
    )
    def summarize_requests(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        scope: Annotated[str, Query(pattern="^(mine|organization)$")] = "mine",
    ) -> ServiceRequestSummary:
        action = "service_request.manage" if scope == "organization" else "service_request.read"
        _, context = context_for(request, credentials, cookie, COLLECTION_RESOURCE, action)
        return service.request_summary(
            context, organization_scope=scope == "organization"
        )

    @router.post(
        "/api/v1/opportunities/requests",
        response_model=ServiceRequestView,
        status_code=201,
        operation_id="createServiceRequest",
        openapi_extra={"x-permission": "service_request.write"},
    )
    def create_request(
        body: RequestCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ServiceRequestView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "service_request.write"
        )
        view = service.create_request(
            context, body, key, name_of(authenticated)
        )
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/opportunities/requests/{request_id}",
        response_model=ServiceRequestView,
        operation_id="getServiceRequest",
        openapi_extra={"x-permission": "service_request.read"},
    )
    def get_request(
        request_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        scope: Annotated[str, Query(pattern="^(mine|organization)$")] = "mine",
    ) -> ServiceRequestView:
        action = "service_request.manage" if scope == "organization" else "service_request.read"
        _, context = context_for(request, credentials, cookie, request_id, action)
        return service.get_request(context, request_id, manage=scope == "organization")

    @router.patch(
        "/api/v1/opportunities/requests/{request_id}",
        response_model=ServiceRequestView,
        operation_id="supplementServiceRequest",
        openapi_extra={"x-permission": "service_request.write"},
    )
    def patch_request(
        request_id: UUID,
        body: RequestPatchInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ServiceRequestView:
        authenticated, context = context_for(
            request, credentials, cookie, request_id, "service_request.write"
        )
        view = service.patch_request(
            context,
            request_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/opportunities/requests/{request_id}/transition",
        response_model=ServiceRequestView,
        operation_id="transitionServiceRequest",
        openapi_extra={"x-permission": "service_request.manage"},
    )
    def transition_request(
        request_id: UUID,
        body: RequestTransitionInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ServiceRequestView:
        authenticated, context = context_for(
            request, credentials, cookie, request_id, "service_request.manage"
        )
        view = service.transition_request(
            context,
            request_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/opportunities/requests/{request_id}/acceptance",
        response_model=ServiceRequestView,
        operation_id="acceptServiceRequest",
        openapi_extra={"x-permission": "service_request.write"},
    )
    def accept_request(
        request_id: UUID,
        body: RequestAcceptanceInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ServiceRequestView:
        authenticated, context = context_for(
            request, credentials, cookie, request_id, "service_request.write"
        )
        view = service.accept_request(
            context,
            request_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/opportunities/requests/{request_id}/cancel",
        response_model=ServiceRequestView,
        operation_id="cancelServiceRequest",
        openapi_extra={"x-permission": "service_request.write"},
    )
    def cancel_request(
        request_id: UUID,
        body: RequestCancelInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
        scope: Annotated[str, Query(pattern="^(mine|organization)$")] = "mine",
    ) -> ServiceRequestView:
        action = "service_request.manage" if scope == "organization" else "service_request.write"
        authenticated, context = context_for(request, credentials, cookie, request_id, action)
        view = service.cancel_request(
            context,
            request_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
            manage=scope == "organization",
        )
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/opportunities/scenes",
        response_model=ScenePage,
        operation_id="listScenes",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def list_scenes(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ScenePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "opportunity.read"
        )
        return service.list_scenes(
            context,
            query=query,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    @router.post(
        "/api/v1/opportunities/scenes",
        response_model=SceneView,
        status_code=201,
        operation_id="createScene",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_scene(
        body: SceneCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> SceneView:
        authenticated, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "opportunity.manage"
        )
        view = service.create_scene(
            context, body, key, name_of(authenticated)
        )
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/opportunities/scenes/{scene_id}",
        response_model=SceneView,
        operation_id="getScene",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def get_scene(
        scene_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SceneView:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.read"
        )
        return service.get_scene(context, scene_id)

    @router.get(
        "/api/v1/opportunities/evidence",
        response_model=EvidencePage,
        operation_id="listEvidence",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def list_evidence(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        scene_id: UUID | None = None,
        query: Annotated[str | None, Query(max_length=200)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> EvidencePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "opportunity.read"
        )
        return service.list_evidence(
            context,
            scene_id=scene_id,
            query=query,
            offset=0 if cursor is None else int(cursor),
            limit=limit,
        )

    @router.post(
        "/api/v1/opportunities/scenes/{scene_id}/evidence",
        response_model=EvidenceView,
        status_code=201,
        operation_id="createEvidence",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_evidence(
        scene_id: UUID,
        body: EvidenceCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> EvidenceView:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.manage"
        )
        if body.scene_id is not None and body.scene_id != scene_id:
            raise OpportunityFailure(422, "EVIDENCE_SCENE_CONFLICT", "证据场景与请求路径不一致")
        payload = body.model_copy(update={"scene_id": scene_id})
        view = service.create_evidence(context, payload, key)
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/opportunities/evidence",
        response_model=EvidenceView,
        status_code=201,
        operation_id="createStandaloneEvidence",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_standalone_evidence(
        body: EvidenceCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> EvidenceView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "opportunity.manage"
        )
        view = service.create_evidence(context, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/opportunities/scenes/{scene_id}/scores",
        response_model=ScorePage,
        operation_id="listSceneScores",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def list_scores(
        scene_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ScorePage:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.read"
        )
        return service.list_scores(
            context, scene_id, 0 if cursor is None else int(cursor), limit
        )

    @router.post(
        "/api/v1/opportunities/scenes/{scene_id}/scores",
        response_model=ScoreView,
        status_code=201,
        operation_id="createSceneScore",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_score(
        scene_id: UUID,
        body: ScoreCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ScoreView:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.manage"
        )
        view = service.create_score(
            context, scene_id, body, expected(if_match), key
        )
        etag(response, view.revision)
        return view

    @router.get(
        "/api/v1/opportunities/scenes/{scene_id}/roadmap",
        response_model=RoadmapPage,
        operation_id="listSceneRoadmaps",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def list_roadmaps(
        scene_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> RoadmapPage:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.read"
        )
        return service.list_roadmaps(
            context, scene_id, 0 if cursor is None else int(cursor), limit
        )

    @router.post(
        "/api/v1/opportunities/scenes/{scene_id}/roadmap",
        response_model=RoadmapView,
        status_code=201,
        operation_id="createSceneRoadmap",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_roadmap(
        scene_id: UUID,
        body: RoadmapCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> RoadmapView:
        authenticated, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.manage"
        )
        view = service.create_roadmap(
            context,
            scene_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.revision)
        return view

    @router.get(
        "/api/v1/opportunities/scenes/{scene_id}/reviews",
        response_model=list[ReviewView],
        operation_id="listSceneReviews",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def list_reviews(
        scene_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[ReviewView]:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.read"
        )
        return service.list_reviews(
            context, scene_id, 0 if cursor is None else int(cursor), limit
        )

    @router.post(
        "/api/v1/opportunities/scenes/{scene_id}/reviews",
        response_model=ReviewView,
        status_code=201,
        operation_id="createSceneReview",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_review(
        scene_id: UUID,
        body: ReviewCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ReviewView:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.manage"
        )
        view = service.create_review(
            context, scene_id, body, expected(if_match), key
        )
        etag(response, view.review_id.hex[:8])
        return view

    @router.get(
        "/api/v1/opportunities/scenes/{scene_id}/exits",
        response_model=ExitPage,
        operation_id="listSceneExits",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def list_exits(
        scene_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ExitPage:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.read"
        )
        return service.list_exits(
            context, scene_id, 0 if cursor is None else int(cursor), limit
        )

    @router.post(
        "/api/v1/opportunities/scenes/{scene_id}/exits",
        response_model=ExitView,
        status_code=201,
        operation_id="createSceneExit",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def create_exit(
        scene_id: UUID,
        body: ExitCreateInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
        if_match: ExpectedVersion = None,
    ) -> ExitView:
        authenticated, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.manage"
        )
        view = service.create_exit(
            context,
            scene_id,
            body,
            expected(if_match),
            key,
            name_of(authenticated),
        )
        etag(response, view.version)
        return view

    @router.post(
        "/api/v1/opportunities/scenes/{scene_id}/exits/{exit_id}/receipts",
        response_model=ExitView,
        operation_id="recordSceneExitReceipt",
        openapi_extra={"x-permission": "opportunity.manage"},
    )
    def record_exit_receipt(
        scene_id: UUID,
        exit_id: UUID,
        body: ExitReceiptInput,
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ExitView:
        _, context = context_for(
            request, credentials, cookie, exit_id, "opportunity.manage"
        )
        view = service.record_exit_receipt(context, scene_id, exit_id, body, key)
        etag(response, view.version)
        return view

    @router.get(
        "/api/v1/opportunities/scenes/{scene_id}/history",
        response_model=HistoryPage,
        operation_id="getSceneHistory",
        openapi_extra={"x-permission": "opportunity.read"},
    )
    def scene_history(
        scene_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> HistoryPage:
        _, context = context_for(
            request, credentials, cookie, scene_id, "opportunity.read"
        )
        return service.scene_history(context, scene_id)

    application.include_router(router)
