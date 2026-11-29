from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import uuid4

import httpx2 as httpx
from authlib.oauth2 import OAuth2Error
from cryptography.exceptions import InvalidTag
from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from itsdangerous import BadSignature
from joserfc.errors import JoseError

from senly.contracts.core_models import SessionScopeSelectionInput, SessionView
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.login import BrowserLogin
from senly.identity.models import AuthenticatedIdentity, IdentitySettings
from senly.identity.secrets import SecretAccessError, SecretProvider
from senly.identity.service import IdentityFailure, IdentityService
from senly.identity.simulation import SimulatedIdentityStore
from senly.identity.store import IdentityStore

bearer = HTTPBearer(auto_error=False, scheme_name="delegatedToken")
session_cookie = APIKeyCookie(name="senly_session", auto_error=False, scheme_name="session")


def create_application(
    settings: IdentitySettings,
    store: IdentityStore,
    http_client: httpx.Client,
    secret_provider: SecretProvider,
) -> FastAPI:
    if settings.mode == "PRODUCTION" and isinstance(store, SimulatedIdentityStore):
        raise ValueError("生产环境不能使用模拟身份存储")
    if settings.mode == "PRODUCTION" and secret_provider.mode == "SIMULATED":
        raise ValueError("生产环境不能使用模拟秘密服务")
    service = IdentityService(settings, store, http_client)

    def verify_cookie_write(request: Request) -> None:
        if request.method not in {"GET", "HEAD", "OPTIONS"} and "senly_session" in request.cookies:
            service.verify_cookie_write(request, service.authenticate(request, None))

    app = FastAPI(dependencies=[Depends(verify_cookie_write)])
    app.state.identity_service = service
    login = BrowserLogin(service, secret_provider)
    errors: dict[int | str, dict[str, Any]] = {
        code: {"model": ErrorEnvelope} for code in (400, 401, 403, 503)
    }
    redirect_headers = {
        "Location": {"schema": {"type": "string", "format": "uri"}},
        "Set-Cookie": {"schema": {"type": "string"}},
    }

    @app.middleware("http")
    async def identify_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = uuid4()
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Senly-Environment-Mode"] = settings.mode
        response.headers["Vary"] = "Authorization, Cookie"
        return response

    @app.exception_handler(IdentityFailure)
    async def identity_failure(request: Request, error: IdentityFailure) -> JSONResponse:
        return _error_response(
            request, error.status_code, error.code, error.message, error.recovery_action
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, _error: RequestValidationError) -> JSONResponse:
        return _error_response(
            request,
            422,
            "INVALID_REQUEST_INPUT",
            "请求不符合当前输入要求",
            RecoveryAction.READ_CURRENT,
        )

    @app.exception_handler(JoseError)
    async def invalid_token(request: Request, _error: JoseError) -> JSONResponse:
        return _error_response(request, 401, "INVALID_TOKEN", "令牌验证失败")

    @app.exception_handler(BadSignature)
    async def invalid_browser_state(request: Request, _error: BadSignature) -> JSONResponse:
        return _error_response(request, 401, "INVALID_LOGIN_STATE", "登录浏览器关联验证失败")

    @app.exception_handler(InvalidTag)
    async def invalid_encrypted_state(request: Request, _error: InvalidTag) -> JSONResponse:
        return _error_response(request, 401, "INVALID_LOGIN_STATE", "登录关联完整性验证失败")

    @app.exception_handler(OAuth2Error)
    async def login_rejected(request: Request, _error: OAuth2Error) -> JSONResponse:
        return _error_response(request, 401, "LOGIN_REJECTED", "身份服务拒绝登录请求")

    @app.exception_handler(httpx.HTTPError)
    async def provider_unavailable(request: Request, _error: httpx.HTTPError) -> JSONResponse:
        return _error_response(
            request,
            503,
            "IDENTITY_PROVIDER_UNAVAILABLE",
            "身份服务请求失败",
            RecoveryAction.CONTACT_OWNER,
        )

    @app.exception_handler(SecretAccessError)
    async def secret_unavailable(request: Request, _error: SecretAccessError) -> JSONResponse:
        return _error_response(
            request,
            503,
            "SECRET_PROVIDER_UNAVAILABLE",
            "必需秘密引用当前不可使用",
            RecoveryAction.CONTACT_OWNER,
        )

    @app.get(
        "/api/v1/session",
        response_model=SessionView,
        response_model_exclude_unset=True,
        operation_id="getSession",
        openapi_extra={"x-permission": "session.read"},
        responses={
            400: {"model": ErrorEnvelope},
            401: {"model": ErrorEnvelope},
            403: {"model": ErrorEnvelope},
            503: {"model": ErrorEnvelope},
        },
    )
    def get_session(
        request: Request,
        response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> SessionView:
        identity = service.authenticate(request, credentials)
        session = service.session_view(identity)
        attach_profile = getattr(app.state, "attach_session_workbench_profile", None)
        if attach_profile is not None:
            attach_profile(response, identity, session)
        return session

    def scope_identity(request: Request) -> AuthenticatedIdentity:
        return service.authenticate(request, None)

    @app.post(
        "/api/v1/session/scope",
        response_model=SessionView,
        response_model_exclude_unset=True,
        operation_id="selectSessionScope",
        openapi_extra={
            "x-permission": "session.select_scope",
            "x-csrf-required-for-session": True,
        },
        responses={**errors, 409: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
    )
    def select_scope(
        request: Request,
        body: SessionScopeSelectionInput,
        current: Annotated[AuthenticatedIdentity, Depends(scope_identity)],
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        _origin: Annotated[str, Header(alias="Origin", json_schema_extra={"format": "uri"})],
        _csrf: Annotated[str, Header(alias="X-CSRF-Token", min_length=1)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> SessionView:
        return service.select_session_scope(current, body, key)

    @app.get(
        "/api/v1/auth/login",
        operation_id="startBrowserLogin",
        status_code=302,
        response_class=RedirectResponse,
        openapi_extra={"x-permission": "public.browser_login", "security": []},
        responses={
            **errors,
            302: {"description": "取得身份提供方授权地址及浏览器关联", "headers": redirect_headers},
        },
    )
    def start_login() -> RedirectResponse:
        location, binding = login.start()
        response = RedirectResponse(location, status_code=302)
        response.set_cookie(
            "senly_oidc",
            binding,
            max_age=settings.authorization_lifetime_seconds,
            secure=True,
            httponly=True,
            samesite="lax",
        )
        return response

    @app.get(
        "/api/v1/auth/callback",
        operation_id="completeBrowserLogin",
        status_code=303,
        response_class=RedirectResponse,
        openapi_extra={
            "x-permission": "public.browser_callback",
            "security": [],
            "parameters": [
                {"name": name, "in": "query", "required": False, "schema": {"type": "string"}}
                for name in ("code", "state")
            ],
        },
        responses={
            **errors,
            303: {"description": "建立会话并返回固定Web入口", "headers": redirect_headers},
        },
    )
    def complete_login(request: Request) -> RedirectResponse:
        session = login.complete(request)
        response = RedirectResponse(str(settings.web_origin), status_code=303)
        response.set_cookie(
            "senly_session",
            session.session_cookie.get_secret_value(),
            max_age=settings.session_lifetime_seconds,
            secure=True,
            httponly=True,
            samesite="lax",
        )
        response.set_cookie(
            "senly_csrf",
            session.csrf_cookie.get_secret_value(),
            max_age=settings.session_lifetime_seconds,
            secure=True,
            httponly=False,
            samesite="lax",
        )
        response.delete_cookie("senly_oidc", secure=True, httponly=True, samesite="lax")
        return response

    @app.post(
        "/api/v1/auth/logout",
        status_code=204,
        response_class=Response,
        operation_id="endBrowserSession",
        openapi_extra={
            "x-permission": "session.end",
            "parameters": [
                {"name": name, "in": "header", "required": True, "schema": {"type": "string"}}
                for name in ("Origin", "X-CSRF-Token")
            ],
        },
        responses={
            **errors,
            204: {
                "description": "当前会话已撤销",
                "headers": {"Set-Cookie": {"schema": {"type": "string"}}},
            },
        },
    )
    def logout(
        request: Request,
        _session_cookie: Annotated[str | None, Depends(session_cookie)],
    ) -> Response:
        identity = service.authenticate(request, None)
        service.verify_cookie_write(request, identity)
        if identity.session_digest is None:
            raise IdentityFailure(400, "SESSION_REQUIRED", "当前操作需要浏览器会话")
        service.store.revoke_session(identity.session_digest)
        response = Response(status_code=204)
        response.delete_cookie("senly_session", secure=True, httponly=True, samesite="lax")
        response.delete_cookie("senly_csrf", secure=True, samesite="lax")
        return response

    return app


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    recovery_action: RecoveryAction = RecoveryAction.REAUTHENTICATE,
) -> JSONResponse:
    envelope = ErrorEnvelope(
        code=code,
        request_id=request.state.request_id,
        message=message,
        recovery_action=recovery_action,
        retryable=False,
        related_refs=[],
    )
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else {}
    return JSONResponse(envelope.model_dump(mode="json"), status_code=status_code, headers=headers)
