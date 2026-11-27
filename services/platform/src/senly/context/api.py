from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.engine import Engine

from senly.context import store
from senly.context.models import (
    ContextCaptureInput,
    ContextCaptureView,
    ContextDraftInput,
    ContextDraftView,
    ContextGrantCreateInput,
    ContextGrantPage,
    ContextGrantRevokeInput,
    ContextGrantView,
    ContextGuidanceInput,
    ContextGuidanceView,
    ContextTargetPage,
    DataProcessingPolicyInput,
    DataProcessingPolicyView,
    TermsDocumentView,
    VoiceSessionPage,
)
from senly.context.service import Context, ContextFailure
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


def install_context(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    ensure_tables: bool = False,
    guidance_generator: Callable[..., ContextGuidanceView] | None = None,
) -> None:
    if not isinstance(engine, Engine):
        raise TypeError("context 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = Context(engine, audit, policies, guidance_generator=guidance_generator)
    router = APIRouter()

    @application.exception_handler(ContextFailure)
    async def context_failure(request: Request, error: ContextFailure) -> JSONResponse:
        action = RecoveryAction.READ_CURRENT
        if error.status_code == 403:
            action = RecoveryAction.REAUTHENTICATE
        elif error.status_code in {502, 503, 501}:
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
            raise ContextFailure(403, "CONTEXT_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    @router.get(
        "/api/v1/context-grants",
        response_model=ContextGrantPage,
        operation_id="listContextGrants",
        openapi_extra={"x-permission": "context_grant.read"},
    )
    def list_grants(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        device_session_id: Annotated[UUID | None, Query()] = None,
        state: Annotated[str | None, Query(max_length=16)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> ContextGrantPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context_grant.read"
        )
        return service.list_grants(
            context, device_session_id=device_session_id, state=state, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/context-grants/{context_grant_id}",
        response_model=ContextGrantView,
        operation_id="getContextGrant",
        openapi_extra={"x-permission": "context_grant.read"},
    )
    def get_grant(
        context_grant_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ContextGrantView:
        _, context = context_for(
            request, credentials, cookie, context_grant_id, "context_grant.read"
        )
        return service.get_grant(context, context_grant_id)

    @router.post(
        "/api/v1/context-grants",
        response_model=ContextGrantView,
        status_code=201,
        operation_id="createContextGrant",
        openapi_extra={"x-permission": "context_grant.write"},
    )
    def create_grant(
        body: ContextGrantCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ContextGrantView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context_grant.write"
        )
        return service.create_grant(context, body, key)

    @router.post(
        "/api/v1/context-grants/{context_grant_id}/revoke",
        response_model=ContextGrantView,
        operation_id="revokeContextGrant",
        openapi_extra={"x-permission": "context_grant.revoke"},
    )
    def revoke_grant(
        context_grant_id: UUID,
        body: ContextGrantRevokeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ContextGrantView:
        _, context = context_for(
            request, credentials, cookie, context_grant_id, "context_grant.revoke"
        )
        return service.revoke_grant(context, context_grant_id, body, key)

    @router.get(
        "/api/v1/context/data-processing-policy",
        response_model=DataProcessingPolicyView,
        operation_id="getDataProcessingPolicy",
        openapi_extra={"x-permission": "context.policy.read"},
    )
    def get_policy(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> DataProcessingPolicyView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context.policy.read"
        )
        return service.get_policy(context)

    @router.post(
        "/api/v1/context/data-processing-policy",
        response_model=DataProcessingPolicyView,
        operation_id="saveDataProcessingPolicy",
        openapi_extra={"x-permission": "context.policy.write"},
    )
    def save_policy(
        body: DataProcessingPolicyInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> DataProcessingPolicyView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context.policy.write"
        )
        return service.save_policy(context, body, key)

    @router.get(
        "/api/v1/context/targets",
        response_model=ContextTargetPage,
        operation_id="listContextTargets",
        openapi_extra={"x-permission": "context.target.read"},
    )
    def list_targets(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ContextTargetPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context.target.read"
        )
        return service.list_targets(context)

    @router.get(
        "/api/v1/context/terms",
        response_model=TermsDocumentView,
        operation_id="getContextTerms",
        openapi_extra={"x-permission": "context.terms.read"},
    )
    def get_terms(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> TermsDocumentView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context.terms.read"
        )
        return service.get_terms(context)

    @router.get(
        "/api/v1/context/voice-sessions",
        response_model=VoiceSessionPage,
        operation_id="listContextVoiceSessions",
        openapi_extra={"x-permission": "context.voice.read"},
    )
    def list_voice_sessions(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> VoiceSessionPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context.voice.read"
        )
        return service.list_voice_sessions(context)

    @router.post(
        "/api/v1/context/drafts",
        response_model=ContextDraftView,
        status_code=201,
        operation_id="createContextDraft",
        openapi_extra={"x-permission": "context.draft.write"},
    )
    def create_draft(
        body: ContextDraftInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ContextDraftView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context.draft.write"
        )
        return service.create_draft(context, body, key)

    @router.post(
        "/api/v1/context/captures",
        response_model=ContextCaptureView,
        status_code=201,
        operation_id="registerContextCapture",
        openapi_extra={"x-permission": "context_grant.write"},
    )
    def register_capture(
        body: ContextCaptureInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ContextCaptureView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context_grant.write"
        )
        return service.register_capture(context, body, key)

    @router.get(
        "/api/v1/context/captures/{capture_ref}",
        response_model=ContextCaptureView,
        operation_id="getContextCapture",
        openapi_extra={"x-permission": "context_grant.read"},
    )
    def get_capture(
        capture_ref: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ContextCaptureView:
        _, context = context_for(
            request, credentials, cookie, capture_ref, "context_grant.read"
        )
        return service.get_capture(context, capture_ref)

    @router.post(
        "/api/v1/context/guidance",
        response_model=ContextGuidanceView,
        operation_id="generateContextGuidance",
        openapi_extra={"x-permission": "context_grant.read"},
    )
    def generate_guidance(
        body: ContextGuidanceInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> ContextGuidanceView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "context_grant.read"
        )
        return service.generate_guidance(context, body, key)

    application.include_router(router)
