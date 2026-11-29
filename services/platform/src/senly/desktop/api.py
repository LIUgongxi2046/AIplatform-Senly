from collections.abc import Callable
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.engine import Engine

from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.desktop import store
from senly.desktop.models import (
    AssistantSettingsInput,
    AssistantSettingsView,
    ClientReleasePage,
    ClientReleaseVerifyView,
    DesktopSessionCreateInput,
    DesktopSessionPage,
    DesktopSessionRevokeInput,
    DesktopSessionView,
)
from senly.desktop.service import Desktop, DesktopFailure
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


def install_desktop(
    application: FastAPI,
    *,
    engine: object,
    audit: AuditStore,
    policies: RetentionPolicySource,
    authorize: Authorize,
    ensure_tables: bool = False,
    releases_dir: Path | None = None,
) -> None:
    if not isinstance(engine, Engine):
        raise TypeError("desktop 需要 SQLAlchemy Engine")
    if ensure_tables:
        store.ensure_schema(engine)
    service = Desktop(engine, audit, policies, releases_dir=releases_dir)
    router = APIRouter()

    @application.exception_handler(DesktopFailure)
    async def desktop_failure(request: Request, error: DesktopFailure) -> JSONResponse:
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
            raise DesktopFailure(403, "DESKTOP_SCOPE_DENIED", "当前请求超出授权动作")
        return authenticated, context

    @router.get(
        "/api/v1/desktop/sessions",
        response_model=DesktopSessionPage,
        operation_id="listDesktopSessions",
        openapi_extra={"x-permission": "desktop_session.read"},
    )
    def list_sessions(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        device_id: Annotated[UUID | None, Query()] = None,
        state: Annotated[str | None, Query(max_length=16)] = None,
        cursor: Annotated[str | None, Query(pattern="^[0-9]+$")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 8,
    ) -> DesktopSessionPage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop_session.read"
        )
        return service.list_sessions(
            context, device_id=device_id, state=state, cursor=cursor, limit=limit
        )

    @router.get(
        "/api/v1/desktop/session",
        response_model=DesktopSessionView,
        operation_id="getCurrentDesktopSession",
        openapi_extra={"x-permission": "desktop_session.read"},
    )
    def get_current_session(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> DesktopSessionView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop_session.read"
        )
        return service.get_current_session(context)

    @router.get(
        "/api/v1/desktop/sessions/{desktop_session_id}",
        response_model=DesktopSessionView,
        operation_id="getDesktopSession",
        openapi_extra={"x-permission": "desktop_session.read"},
    )
    def get_session(
        desktop_session_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> DesktopSessionView:
        _, context = context_for(
            request, credentials, cookie, desktop_session_id, "desktop_session.read"
        )
        return service.get_session(context, desktop_session_id)

    @router.post(
        "/api/v1/desktop/sessions",
        response_model=DesktopSessionView,
        status_code=201,
        operation_id="createDesktopSession",
        openapi_extra={"x-permission": "desktop_session.write"},
    )
    def create_session(
        body: DesktopSessionCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> DesktopSessionView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop_session.write"
        )
        return service.create_session(context, body, key)

    @router.post(
        "/api/v1/desktop/sessions/{desktop_session_id}/revoke",
        response_model=DesktopSessionView,
        operation_id="revokeDesktopSession",
        openapi_extra={"x-permission": "desktop_session.revoke"},
    )
    def revoke_session(
        desktop_session_id: UUID,
        body: DesktopSessionRevokeInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> DesktopSessionView:
        _, context = context_for(
            request, credentials, cookie, desktop_session_id, "desktop_session.revoke"
        )
        return service.revoke_session(context, desktop_session_id, body, key)

    @router.get(
        "/api/v1/desktop/settings",
        response_model=AssistantSettingsView,
        operation_id="getAssistantSettings",
        openapi_extra={"x-permission": "desktop.settings.read"},
    )
    def get_settings(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> AssistantSettingsView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop.settings.read"
        )
        return service.get_settings(context)

    @router.post(
        "/api/v1/desktop/settings",
        response_model=AssistantSettingsView,
        operation_id="saveAssistantSettings",
        openapi_extra={"x-permission": "desktop.settings.write"},
    )
    def save_settings(
        body: AssistantSettingsInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
        key: IdempotencyKey,
    ) -> AssistantSettingsView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop.settings.write"
        )
        return service.save_settings(context, body, key)

    @router.get(
        "/api/v1/desktop/client-releases",
        response_model=ClientReleasePage,
        operation_id="listDesktopClientReleases",
        openapi_extra={"x-permission": "desktop.client_release.read"},
    )
    def list_client_releases(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ClientReleasePage:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop.client_release.read"
        )
        return service.list_client_releases(context)

    @router.get(
        "/api/v1/desktop/client-releases/{release_id}/download",
        operation_id="downloadDesktopClientRelease",
        openapi_extra={"x-permission": "desktop.client_release.read"},
    )
    def download_client_release(
        release_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> FileResponse:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop.client_release.read"
        )
        filename, artifact_path, digest = service.download_client_release(context, release_id)
        return FileResponse(
            path=artifact_path,
            media_type="application/zip",
            filename=filename,
            headers={
                "X-Checksum-SHA256": digest,
                "Cache-Control": "no-store",
            },
        )

    @router.post(
        "/api/v1/desktop/client-releases/{release_id}/verify",
        response_model=ClientReleaseVerifyView,
        operation_id="verifyDesktopClientRelease",
        openapi_extra={"x-permission": "desktop.client_release.read"},
    )
    def verify_client_release(
        release_id: UUID,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> ClientReleaseVerifyView:
        _, context = context_for(
            request, credentials, cookie, COLLECTION_RESOURCE, "desktop.client_release.read"
        )
        return service.verify_client_release(context, release_id)

    application.include_router(router)
