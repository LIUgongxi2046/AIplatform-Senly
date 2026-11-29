import base64
import hmac
import json
import os
import secrets
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import Any, Literal, cast
from uuid import UUID, uuid4

import httpx2 as httpx
from authlib.oauth2 import rfc7636
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from joserfc import jwt
from joserfc.jwk import RSAKey
from pydantic import BaseModel, ConfigDict, HttpUrl, SecretStr
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from senly.contracts.core_models import Kind, PrincipalView
from senly.identity.application import create_application
from senly.identity.encrypted_authorization import AuthorizationCipher
from senly.identity.models import IdentityRecord, IdentitySettings, ResourceGrant, ScopedMembership
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.simulation import SimulatedIdentityStore

type SimulatedAuthorization = tuple[str, str] | tuple[str, str, str]


@dataclass
class IdentityEnvironment:
    settings: IdentitySettings
    store: SimulatedIdentityStore | PostgresIdentityStore
    http_client: httpx.Client
    signing_key: RSAKey
    identity: IdentityRecord
    secret_provider: SimulatedSecretProvider
    client_secret_version: SecretVersion
    binding_secret_version: SecretVersion
    expected_client_secret: SecretStr
    authorization_codes: dict[str, SimulatedAuthorization] = field(
        default_factory=lambda: dict[str, SimulatedAuthorization]()
    )
    wrong_nonce: bool = False
    id_token_changes: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())
    token_exchanges: int = 0
    authorization_codes_changed: Callable[[], None] | None = field(default=None, repr=False)
    _authorization_lock: RLock = field(default_factory=RLock, repr=False)

    def register_authorization_code(
        self, code: str, nonce: str, challenge: str, *, subject: str | None = None
    ) -> None:
        with self._authorization_lock:
            if not code or not nonce or not challenge or code in self.authorization_codes:
                raise ValueError("模拟授权码及关联参数无效或已经登记")
            self.authorization_codes[code] = (
                (nonce, challenge) if subject is None else (nonce, challenge, subject)
            )
            if self.authorization_codes_changed is not None:
                self.authorization_codes_changed()

    def consume_authorization_code(self, code: str) -> SimulatedAuthorization | None:
        with self._authorization_lock:
            authorization = self.authorization_codes.pop(code, None)
            if authorization is not None and self.authorization_codes_changed is not None:
                self.authorization_codes_changed()
            return authorization

    def authorization_code_snapshot(self) -> dict[str, SimulatedAuthorization]:
        with self._authorization_lock:
            return dict(self.authorization_codes)

    def token(self, **changes: Any) -> str:
        now = datetime.now(UTC).timestamp()
        claims = {
            "iss": self.settings.issuer,
            "sub": self.identity.subject,
            "aud": self.settings.audience,
            "client_id": self.settings.client_id,
            "iat": now - 1,
            "exp": now + 300,
            "jti": str(uuid4()),
            **changes,
        }
        return jwt.encode(
            {"alg": "RS256", "kid": self.signing_key.kid, "typ": "at+jwt"},
            claims,
            self.signing_key,
            algorithms=["RS256"],
        )

    def client(self) -> TestClient:
        return TestClient(
            create_application(self.settings, self.store, self.http_client, self.secret_provider),
            base_url="https://localhost",
        )


class IdentityCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal["1"]
    settings: IdentitySettings
    principal_id: UUID
    subject: str
    consumer_id: UUID
    encryption_key_ref: UUID
    signing_key: SecretStr
    signing_key_thumbprint: str
    secret_versions: tuple[SecretVersion, ...]
    expected_client_secret: SecretStr
    authorization_codes: SecretStr

    def private_json(self) -> SecretStr:
        payload = self.model_dump(mode="json")
        payload["signing_key"] = self.signing_key.get_secret_value()
        payload["expected_client_secret"] = self.expected_client_secret.get_secret_value()
        payload["authorization_codes"] = self.authorization_codes.get_secret_value()
        payload["secret_versions"] = [
            {**record.model_dump(mode="json"), "value": record.value.get_secret_value()}
            for record in self.secret_versions
        ]
        return SecretStr(json.dumps(payload, ensure_ascii=False))


def capture_environment(environment: IdentityEnvironment) -> SecretStr:
    if environment.settings.mode != "SIMULATED" or not isinstance(
        environment.store, PostgresIdentityStore
    ):
        raise ValueError("身份恢复材料仅支持SIMULATED PostgreSQL环境")
    if not environment.signing_key.is_private:
        raise ValueError("身份恢复材料需要原Issuer私钥")
    return IdentityCheckpoint(
        schema_version="1",
        settings=environment.settings,
        principal_id=environment.identity.principal.principal_id,
        subject=environment.identity.subject,
        consumer_id=environment.secret_provider.consumer_id,
        encryption_key_ref=environment.store.cipher.key_ref,
        signing_key=SecretStr(json.dumps(environment.signing_key.as_dict(private=True))),
        signing_key_thumbprint=environment.signing_key.thumbprint(),
        secret_versions=environment.secret_provider.snapshot(),
        expected_client_secret=environment.expected_client_secret,
        authorization_codes=SecretStr(json.dumps(environment.authorization_code_snapshot())),
    ).private_json()


def restore_environment(
    material: SecretStr,
    *,
    database_url: str,
    auto_bind_default_scope: bool | None = None,
) -> Generator[IdentityEnvironment]:
    checkpoint = IdentityCheckpoint.model_validate_json(material.get_secret_value())
    settings = checkpoint.settings
    if auto_bind_default_scope is not None:
        settings = settings.model_copy(update={"auto_bind_default_scope": auto_bind_default_scope})
    if settings.mode != "SIMULATED":
        raise ValueError("身份恢复材料仅支持SIMULATED环境")
    key = RSAKey.import_key(json.loads(checkpoint.signing_key.get_secret_value()))
    if not key.is_private or key.thumbprint() != checkpoint.signing_key_thumbprint:
        raise ValueError("身份恢复材料的Issuer密钥不一致")
    versions = checkpoint.secret_versions
    if any(record.environment_id != settings.environment_id for record in versions):
        raise ValueError("身份恢复材料的秘密环境不一致")
    provider = SimulatedSecretProvider(checkpoint.consumer_id, versions)
    client_secret = provider.resolve(
        settings.client_secret_ref, settings.environment_id, "oidc.client_authentication"
    )
    provider.resolve(
        settings.oidc_session_secret_ref, settings.environment_id, "oidc.browser_binding"
    )
    if not hmac.compare_digest(
        client_secret.value.get_secret_value(), checkpoint.expected_client_secret.get_secret_value()
    ):
        raise ValueError("身份恢复材料的客户端秘密不一致")
    cipher = AuthorizationCipher(provider, settings.environment_id, checkpoint.encryption_key_ref)
    engine = create_engine(database_url, hide_parameters=True)
    try:
        store = PostgresIdentityStore(engine, settings.environment_id, cipher)
        identity = store.read_identity(settings.issuer, checkpoint.subject)
        if (
            identity is None
            or identity.environment_id != settings.environment_id
            or identity.principal.principal_id != checkpoint.principal_id
            or not identity.enabled
            or identity.principal.status != "Active"
            or settings.client_id not in identity.allowed_client_ids
        ):
            raise ValueError("身份恢复材料与当前数据库主体不一致或主体不可使用")
        by_ref = {record.credential_ref: record for record in versions}
        restored = _open_environment(
            settings,
            store,
            key,
            identity,
            provider,
            by_ref[settings.client_secret_ref],
            by_ref[settings.oidc_session_secret_ref],
        )
        try:
            environment = next(restored)
            environment.expected_client_secret = checkpoint.expected_client_secret
            environment.authorization_codes = json.loads(
                checkpoint.authorization_codes.get_secret_value()
            )
            yield environment
        finally:
            restored.close()
    finally:
        engine.dispose()


def create_environment(
    signing_key: RSAKey,
    *,
    use_postgres: bool,
    web_origin: str = "https://localhost",
    auto_bind_default_scope: bool = False,
) -> Iterator[IdentityEnvironment]:
    now = datetime.now(UTC)
    environment_id = uuid4()
    organization_id = uuid4()
    settings = IdentitySettings(
        environment_id=environment_id,
        mode="SIMULATED",
        issuer="https://iam.localhost",
        audience="senly-api",
        jwks_uri=HttpUrl("https://iam.localhost/jwks"),
        authorization_endpoint=HttpUrl("https://iam.localhost/authorize"),
        token_endpoint=HttpUrl("https://iam.localhost/token"),
        allowed_algorithms=("RS256",),
        web_origin=HttpUrl(web_origin),
        client_id="senly-web-simulation",
        client_secret_ref=uuid4(),
        oidc_session_secret_ref=uuid4(),
        session_lifetime_seconds=900,
        authorization_lifetime_seconds=300,
        max_access_token_lifetime_seconds=600,
        auto_bind_default_scope=auto_bind_default_scope,
    )
    identity = IdentityRecord(
        environment_id=environment_id,
        issuer=settings.issuer,
        subject="simulation-employee-001",
        principal=PrincipalView(
            principal_id=uuid4(), kind=Kind.EMPLOYEE, display_name="模拟员工", status="Active"
        ),
        enabled=True,
        authentication_version="1",
        tokens_valid_after=now - timedelta(days=1),
        allowed_client_ids=(settings.client_id,),
        memberships=(
            ScopedMembership(
                environment_id=environment_id,
                organization_id=organization_id,
                membership_id=uuid4(),
                position_id=uuid4(),
                role_ids=[uuid4()],
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
            ),
        ),
        grants=(
            ResourceGrant(
                environment_id=environment_id,
                organization_id=organization_id,
                resource_id=uuid4(),
                action="knowledge.read",
                purpose="模拟知识查询",
                grant_id=uuid4(),
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(minutes=30),
                revoked_at=None,
                approval_ref=uuid4(),
            ),
        ),
        policy_version="1",
        service_ownership=None,
        delegations=(),
    )
    consumer_ids = frozenset({uuid4()})
    client_secret_version = SecretVersion(
        credential_ref=settings.client_secret_ref,
        version_id=uuid4(),
        environment_id=environment_id,
        consumer_ids=consumer_ids,
        purpose="oidc.client_authentication",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(days=1),
        revoked_at=None,
        value=SecretStr(str(uuid4())),
    )
    binding_secret_version = SecretVersion(
        credential_ref=settings.oidc_session_secret_ref,
        version_id=uuid4(),
        environment_id=environment_id,
        consumer_ids=consumer_ids,
        purpose="oidc.browser_binding",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(days=1),
        revoked_at=None,
        value=SecretStr(str(uuid4())),
    )
    encryption_key = SecretVersion(
        credential_ref=uuid4(),
        version_id=uuid4(),
        environment_id=environment_id,
        consumer_ids=consumer_ids,
        purpose="identity.authorization_encryption",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(days=1),
        revoked_at=None,
        value=SecretStr(base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")),
    )
    secret_provider = SimulatedSecretProvider(
        next(iter(consumer_ids)), (client_secret_version, binding_secret_version, encryption_key)
    )
    engine: Engine | None = None
    store: SimulatedIdentityStore | PostgresIdentityStore
    if use_postgres:
        engine = create_engine(os.environ["SENLY_IDENTITY_DATABASE_URL"], hide_parameters=True)
        cipher = AuthorizationCipher(secret_provider, environment_id, encryption_key.credential_ref)
        store = PostgresIdentityStore(engine, environment_id, cipher)
    else:
        store = SimulatedIdentityStore()
    store.put_identity(identity)
    yield from _open_environment(
        settings,
        store,
        signing_key,
        identity,
        secret_provider,
        client_secret_version,
        binding_secret_version,
    )
    if engine is not None:
        engine.dispose()


def _open_environment(
    settings: IdentitySettings,
    store: SimulatedIdentityStore | PostgresIdentityStore,
    signing_key: RSAKey,
    identity: IdentityRecord,
    secret_provider: SimulatedSecretProvider,
    client_secret_version: SecretVersion,
    binding_secret_version: SecretVersion,
) -> Generator[IdentityEnvironment]:
    def identity_provider(request: httpx.Request) -> httpx.Response:
        if str(request.url) == str(settings.token_endpoint):
            body = httpx.QueryParams(request.content.decode())
            authorization = provider.consume_authorization_code(body["code"])
            if authorization is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            nonce, challenge = authorization[:2]
            subject = authorization[2] if len(authorization) == 3 else identity.subject
            assert body["grant_type"] == "authorization_code"
            assert (
                body["redirect_uri"]
                == str(settings.web_origin).rstrip("/") + "/api/v1/auth/callback"
            )
            assert len(body["code_verifier"]) >= 43
            challenge_api: Any = rfc7636
            create_challenge = cast(Callable[[str], str], challenge_api.create_s256_code_challenge)
            assert create_challenge(body["code_verifier"]) == challenge
            expected = httpx.Request("POST", request.url)
            authenticated = next(
                httpx.BasicAuth(
                    settings.client_id, provider.expected_client_secret.get_secret_value()
                ).auth_flow(expected)
            )
            authorization_matches = hmac.compare_digest(
                request.headers["authorization"], authenticated.headers["authorization"]
            )
            assert authorization_matches
            provider.token_exchanges += 1
            timestamp = datetime.now(UTC).timestamp()
            id_token = jwt.encode(
                {"alg": "RS256", "kid": signing_key.kid},
                {
                    "iss": settings.issuer,
                    "sub": subject,
                    "aud": settings.client_id,
                    "iat": timestamp - 1,
                    "exp": timestamp + 300,
                    "nonce": "unmatched" if provider.wrong_nonce else nonce,
                    **provider.id_token_changes,
                },
                signing_key,
                algorithms=["RS256"],
            )
            return httpx.Response(
                200,
                json={
                    "access_token": secrets.token_urlsafe(32),
                    "token_type": "Bearer",
                    "expires_in": 300,
                    "id_token": id_token,
                },
            )
        assert str(request.url) == str(settings.jwks_uri)
        return httpx.Response(200, json={"keys": [signing_key.as_dict()]})

    with httpx.Client(transport=httpx.MockTransport(identity_provider)) as http_client:
        provider = IdentityEnvironment(
            settings,
            store,
            http_client,
            signing_key,
            identity,
            secret_provider,
            client_secret_version,
            binding_secret_version,
            client_secret_version.value,
        )
        yield provider
