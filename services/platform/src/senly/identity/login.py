import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from authlib.integrations.httpx_client.oauth2_client import OAuth2ClientAuth
from authlib.oauth2.client import OAuth2Client
from authlib.oidc.core import CodeIDToken
from fastapi import Request
from itsdangerous import URLSafeTimedSerializer
from joserfc import jwt
from joserfc.errors import InvalidClaimError
from joserfc.jwk import KeySet
from pydantic import SecretStr

from senly.identity.models import AuthorizationRecord, BrowserSession
from senly.identity.secrets import SecretAccessError, SecretProvider
from senly.identity.service import IdentityFailure, IdentityService


class OIDCProtocolClient(OAuth2Client):
    client_auth_class = OAuth2ClientAuth
    SESSION_REQUEST_PARAMS = ("timeout", "follow_redirects")


class BrowserLogin:
    def __init__(self, identity: IdentityService, secret_provider: SecretProvider) -> None:
        self.identity = identity
        self.settings = identity.settings
        self.secret_provider = secret_provider
        self._signer()
        self._client_secret()
        self.redirect_uri = str(self.settings.web_origin).rstrip("/") + "/api/v1/auth/callback"

    def _signer(self) -> URLSafeTimedSerializer:
        resolved = self.secret_provider.resolve(
            self.settings.oidc_session_secret_ref,
            self.settings.environment_id,
            "oidc.browser_binding",
        )
        value = resolved.value.get_secret_value()
        if resolved.credential_ref != self.settings.oidc_session_secret_ref or len(value) < 32:
            raise SecretAccessError("浏览器关联秘密引用无效")
        return URLSafeTimedSerializer(value, salt="senly-oidc-browser")

    def _client_secret(self) -> str:
        resolved = self.secret_provider.resolve(
            self.settings.client_secret_ref,
            self.settings.environment_id,
            "oidc.client_authentication",
        )
        if resolved.credential_ref != self.settings.client_secret_ref:
            raise SecretAccessError("客户端秘密引用无效")
        return resolved.value.get_secret_value()

    def _client(self, state: str) -> OIDCProtocolClient:
        return OIDCProtocolClient(
            session=self.identity.http_client,
            client_id=self.settings.client_id,
            client_secret=self._client_secret(),
            scope="openid profile",
            redirect_uri=self.redirect_uri,
            state=state,
            code_challenge_method="S256",
            token_endpoint_auth_method="client_secret_basic",
        )

    def start(self) -> tuple[str, str]:
        state = secrets.token_urlsafe(32)
        binding = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        # Authlib的公开方法签名尚未完整包含在类型包中，输出在当前边界限定类型。
        protocol: Any = self._client(state)
        location, _state = cast(
            tuple[str, str],
            protocol.create_authorization_url(
                str(self.settings.authorization_endpoint),
                state=state,
                code_verifier=verifier,
                nonce=nonce,
            ),
        )
        self.identity.store.create_authorization(
            AuthorizationRecord(
                state_digest=hashlib.sha256(state.encode()).hexdigest(),
                binding_digest=hashlib.sha256(binding.encode()).hexdigest(),
                nonce=SecretStr(nonce),
                code_verifier=SecretStr(verifier),
                expires_at=datetime.now(UTC)
                + timedelta(seconds=self.settings.authorization_lifetime_seconds),
            )
        )
        return location, self._signer().dumps(binding)

    def complete(self, request: Request) -> BrowserSession:
        cookie = request.cookies.get("senly_oidc")
        state = request.query_params.get("state")
        if cookie is None or state is None or "code" not in request.query_params:
            raise IdentityFailure(401, "INVALID_LOGIN_STATE", "登录请求缺少有效关联")
        binding = self._signer().loads(cookie, max_age=self.settings.authorization_lifetime_seconds)
        if not isinstance(binding, str):
            raise IdentityFailure(401, "INVALID_LOGIN_STATE", "登录浏览器关联无效")
        authorization = self.identity.store.consume_authorization(
            hashlib.sha256(state.encode()).hexdigest(),
            hashlib.sha256(binding.encode()).hexdigest(),
            datetime.now(UTC),
        )
        if authorization is None:
            raise IdentityFailure(401, "INVALID_LOGIN_STATE", "登录请求已经失效")
        protocol: Any = self._client(state)
        response = cast(
            dict[str, Any],
            protocol.fetch_token(
                str(self.settings.token_endpoint),
                authorization_response=str(request.url),
                code_verifier=authorization.code_verifier.get_secret_value(),
                timeout=5,
                follow_redirects=False,
            ),
        )
        id_token = response.get("id_token")
        if not isinstance(id_token, str):
            raise IdentityFailure(401, "INVALID_ID_TOKEN", "身份服务没有提供有效ID Token")
        keys_response = self.identity.http_client.get(
            str(self.settings.jwks_uri), timeout=5, follow_redirects=False
        )
        keys_response.raise_for_status()
        token = jwt.decode(
            id_token,
            KeySet.import_key_set(keys_response.json()),
            algorithms=self.settings.allowed_algorithms,
        )
        if token.header.get("typ") not in {
            None,
            "JWT",
            "jwt",
            "application/JWT",
            "application/jwt",
        }:
            raise InvalidClaimError("typ")
        claims = CodeIDToken(
            token.claims,
            token.header,
            options={
                "iss": {"value": self.settings.issuer},
                "aud": {"value": self.settings.client_id},
            },
            params={
                "nonce": authorization.nonce.get_secret_value(),
                "client_id": self.settings.client_id,
                "access_token": response.get("access_token"),
            },
        )
        claims.validate(leeway=0)
        if cast(float, token.claims["iat"]) < 0:
            raise InvalidClaimError("iat")
        return self.identity.create_browser_session(
            cast(str, token.claims["iss"]),
            cast(str, token.claims["sub"]),
            datetime.fromtimestamp(cast(float, token.claims["iat"]), UTC),
            request.cookies.get("senly_session"),
        )
