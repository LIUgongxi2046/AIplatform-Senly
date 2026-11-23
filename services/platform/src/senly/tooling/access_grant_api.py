from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response

from senly.contracts.capability_models import (
    AccessGrantPage,
    AccessGrantRequestInput,
    AccessGrantView,
    GrantDecisionInput,
    GrantEnableInput,
    GrantStateInput,
    GrantStatus,
    GrantVerificationInput,
)
from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest
from senly.identity.service import IdentityService
from senly.runtime.cursors import CursorCodec
from senly.tooling.access_grant_authority import SourceAccess
from senly.tooling.access_grants import AccessGrantService

type AuthorizeCollection = Callable[[Request, str], SourceAccess]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
type ExpectedVersion = Annotated[str | None, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]


def authorize_browser_access_grant(
    request: Request, *, identity: IdentityService, action: str
) -> SourceAccess:
    authenticated = identity.authenticate(request, None)
    scope = identity.session_view(authenticated).current_scope
    if scope is None:
        raise IdentityFailure(403, "SESSION_SCOPE_REQUIRED", "管理入口需要当前组织与岗位选择")
    if request.method == "POST":
        identity.verify_cookie_write(request, authenticated)
    context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=scope.environment_id,
            organization_id=scope.organization_id,
            resource_id=scope.organization_id,
            action=action,
            purpose=scope.purpose,
        ),
    )
    return SourceAccess(context, authenticated, scope)


def install_access_grants(
    app: FastAPI,
    service: AccessGrantService,
    authorize: AuthorizeCollection,
    cursors: CursorCodec,
) -> None:
    router = APIRouter(prefix="/api/v1/access-grants")

    def response_version(response: Response, view: AccessGrantView) -> AccessGrantView:
        response.headers["ETag"] = f'"{view.version}"'
        return view

    def require_command_target(
        grant_id: UUID,
        body: GrantStateInput | GrantDecisionInput | GrantVerificationInput | GrantEnableInput,
        version: str | None,
    ) -> None:
        if version is None:
            raise IdentityFailure(
                428, "ACCESS_GRANT_VERSION_REQUIRED", "授权操作需要当前If-Match版本",
                RecoveryAction.READ_CURRENT,
            )
        if grant_id != body.grant_id or version != f'"{body.request_version}"':
            raise IdentityFailure(
                409, "ACCESS_GRANT_TARGET_CHANGED", "授权编号或版本与当前命令不一致",
                RecoveryAction.READ_CURRENT,
            )

    @router.get(
        "", response_model=AccessGrantPage, operation_id="listAccessGrants",
        openapi_extra={"x-permission": "access_grant.read"},
    )
    def list_grants(
        request: Request,
        resource_id: UUID | None = None,
        consumer_id: UUID | None = None,
        status: GrantStatus | None = None,
        cursor: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> AccessGrantPage:
        return service.list(
            authorize(request, "access_grant.read"), cursors,
            resource_id=resource_id, consumer_id=consumer_id, status=status,
            cursor=cursor, limit=limit,
        )

    @router.get(
        "/{id}", response_model=AccessGrantView, operation_id="getAccessGrant",
        openapi_extra={"x-permission": "access_grant.read"},
    )
    def read_grant(id: UUID, request: Request, response: Response) -> AccessGrantView:
        return response_version(
            response, service.read(authorize(request, "access_grant.read"), id)
        )

    @router.post(
        "", response_model=AccessGrantView, operation_id="createAccessGrant", status_code=201,
        openapi_extra={"x-permission": "access_grant.create"},
    )
    def create_grant(
        body: AccessGrantRequestInput, request: Request, response: Response, key: IdempotencyKey
    ) -> AccessGrantView:
        return response_version(
            response, service.create(authorize(request, "access_grant.create"), body, key)
        )

    @router.post(
        "/{id}/request", response_model=AccessGrantView, operation_id="requestAccessGrant",
        openapi_extra={"x-permission": "access_grant.request"},
    )
    def request_grant(
        id: UUID, body: GrantStateInput, request: Request, response: Response,
        key: IdempotencyKey, version: ExpectedVersion = None,
    ) -> AccessGrantView:
        access = authorize(request, "access_grant.request")
        require_command_target(id, body, version)
        return response_version(response, service.request(access, body, key))

    @router.post(
        "/{id}/approve", response_model=AccessGrantView, operation_id="approveAccessGrant",
        openapi_extra={"x-permission": "access_grant.approve"},
    )
    def approve_grant(
        id: UUID, body: GrantDecisionInput, request: Request, response: Response,
        key: IdempotencyKey, version: ExpectedVersion = None,
    ) -> AccessGrantView:
        access = authorize(request, "access_grant.approve")
        require_command_target(id, body, version)
        return response_version(response, service.approve(access, body, key))

    @router.post(
        "/{id}/verify", response_model=AccessGrantView, operation_id="verifyAccessGrant",
        status_code=202, openapi_extra={"x-permission": "access_grant.verify"},
    )
    def verify_grant(
        id: UUID,
        body: GrantVerificationInput,
        request: Request,
        response: Response,
        key: IdempotencyKey,
        version: ExpectedVersion = None,
    ) -> AccessGrantView:
        access = authorize(request, "access_grant.verify")
        require_command_target(id, body, version)
        return response_version(response, service.verify(access, body, key))

    @router.post(
        "/{id}/enable", response_model=AccessGrantView, operation_id="enableAccessGrant",
        openapi_extra={"x-permission": "access_grant.enable"},
    )
    def enable_grant(
        id: UUID, body: GrantEnableInput, request: Request, response: Response,
        key: IdempotencyKey, version: ExpectedVersion = None,
    ) -> AccessGrantView:
        access = authorize(request, "access_grant.enable")
        require_command_target(id, body, version)
        return response_version(response, service.enable(access, body, key))

    @router.post(
        "/{id}/disable", response_model=AccessGrantView, operation_id="disableAccessGrant",
        openapi_extra={"x-permission": "access_grant.disable"},
    )
    def disable_grant(
        id: UUID, body: GrantStateInput, request: Request, response: Response,
        key: IdempotencyKey, version: ExpectedVersion = None,
    ) -> AccessGrantView:
        access = authorize(request, "access_grant.disable")
        require_command_target(id, body, version)
        return response_version(response, service.withdraw(access, body, key, "disable"))

    @router.post(
        "/{id}/revoke", response_model=AccessGrantView, operation_id="revokeAccessGrant",
        openapi_extra={"x-permission": "access_grant.revoke"},
    )
    def revoke_grant(
        id: UUID, body: GrantStateInput, request: Request, response: Response,
        key: IdempotencyKey, version: ExpectedVersion = None,
    ) -> AccessGrantView:
        access = authorize(request, "access_grant.revoke")
        require_command_target(id, body, version)
        return response_version(response, service.withdraw(access, body, key, "revoke"))

    app.include_router(router)
