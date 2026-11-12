import base64
import hashlib
import hmac
import json
import os
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, cast
from uuid import uuid4

import httpx2 as httpx
import pytest
from authlib.oauth2 import rfc7636
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from joserfc import jwt
from joserfc.jwk import RSAKey
from pydantic import HttpUrl, SecretStr, ValidationError
from senly.contracts.core_models import Kind, PrincipalView
from senly.contracts.registry import SchemaRegistry
from senly.identity.application import bearer, create_application
from senly.identity.encrypted_authorization import AuthorizationCipher
from senly.identity.models import (
    AccessRequest,
    IdentityRecord,
    IdentitySettings,
    ResourceGrant,
    ScopedMembership,
    ServiceDelegation,
    ServiceOwnership,
    SessionRecord,
    TrustedExecutionContext,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityService
from senly.identity.simulation import SimulatedIdentityStore
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient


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
    authorization_codes: dict[str, tuple[str, str]] = field(
        default_factory=lambda: dict[str, tuple[str, str]]()
    )
    wrong_nonce: bool = False
    id_token_changes: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())
    token_exchanges: int = 0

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


@pytest.fixture
def environment(
    signing_key: RSAKey, request: pytest.FixtureRequest
) -> Iterator[IdentityEnvironment]:
    yield from create_environment(
        signing_key, use_postgres=request.config.getoption("identity_store") == "postgres"
    )


def create_environment(
    signing_key: RSAKey,
    *,
    use_postgres: bool,
    web_origin: str = "https://localhost",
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

    def identity_provider(request: httpx.Request) -> httpx.Response:
        if str(request.url) == str(settings.token_endpoint):
            body = httpx.QueryParams(request.content.decode())
            authorization = provider.authorization_codes.pop(body["code"], None)
            if authorization is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            nonce, challenge = authorization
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
                    "sub": identity.subject,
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
    if engine is not None:
        engine.dispose()


@pytest.fixture(scope="module")
def signing_key() -> RSAKey:
    return RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})


def test_ac_c04_session_read_requires_authentication(environment: IdentityEnvironment) -> None:
    with environment.client() as client:
        response = client.get("/api/v1/session")
    assert response.status_code == 401
    assert response.json()["code"] == "AUTHENTICATION_REQUIRED"
    assert response.json()["recovery_action"] == "REAUTHENTICATE"


def test_ac_c04_signed_token_returns_current_identity_and_scope(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        response = client.get(
            "/api/v1/session", headers={"Authorization": "Bearer " + environment.token()}
        )
    assert response.status_code == 200
    body = response.json()
    schema_root = Path(__file__).parents[2] / "design/lld"
    registry = SchemaRegistry(
        json.loads((schema_root / "core.schema.json").read_text()),
        [json.loads((schema_root / "shared.schema.json").read_text())],
    )
    registry.validate("SessionView", body)
    assert body["principal"]["principal_id"] == str(environment.identity.principal.principal_id)
    assert body["policy_version"] == "1"
    assert len(body["memberships"]) == len(body["capabilities"]) == 1
    assert body["capabilities"][0]["resource_id"] == str(environment.identity.grants[0].resource_id)
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-senly-environment-mode"] == "SIMULATED"


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://unregistered.localhost"},
        {"aud": "another-api"},
        {"exp": 1},
        {"iat": 9999999999},
        {"nbf": 9999999999},
        {"sub": ""},
        {"client_id": ""},
        {"jti": ""},
        {"client_id": 1},
        {"exp": 9999999999},
    ],
)
def test_ac_c04_invalid_token_claims_are_rejected(
    environment: IdentityEnvironment, claims: dict[str, Any]
) -> None:
    with environment.client() as client:
        response = client.get(
            "/api/v1/session", headers={"Authorization": "Bearer " + environment.token(**claims)}
        )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_TOKEN"
    assert response.json()["retryable"] is False


def test_ac_c04_token_revocation_rechecks_current_authority(
    environment: IdentityEnvironment,
) -> None:
    token_id = str(uuid4())
    headers = {"Authorization": "Bearer " + environment.token(jti=token_id)}
    with environment.client() as client:
        assert client.get("/api/v1/session", headers=headers).status_code == 200
        environment.store.revoke_token(environment.settings.issuer, token_id)
        response = client.get("/api/v1/session", headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "TOKEN_REVOKED"


def test_ac_c04_identity_and_grant_changes_are_visible_without_cached_permissions(
    environment: IdentityEnvironment,
) -> None:
    headers = {"Authorization": "Bearer " + environment.token()}
    with environment.client() as client:
        assert len(client.get("/api/v1/session", headers=headers).json()["capabilities"]) == 1
        updated = environment.identity.model_copy(update={"grants": (), "policy_version": "2"})
        environment.store.put_identity(updated)
        response = client.get("/api/v1/session", headers=headers)
        assert response.status_code == 200
        assert response.json()["policy_version"] == "2"
        assert response.json()["capabilities"] == []
        environment.store.put_identity(
            updated.model_copy(update={"enabled": False, "policy_version": "3"})
        )
        denied = client.get("/api/v1/session", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["code"] == "IDENTITY_DISABLED"


@pytest.mark.parametrize("claim_name", ["sub", "client_id"])
def test_ac_c04_unmapped_subject_or_client_cannot_claim_an_identity(
    environment: IdentityEnvironment, claim_name: str
) -> None:
    with environment.client() as client:
        response = client.get(
            "/api/v1/session",
            headers={
                "Authorization": "Bearer " + environment.token(**{claim_name: "unregistered"})
            },
        )
    assert response.status_code == 403


def test_ac_c04_production_mode_rejects_simulated_identity_authority(
    environment: IdentityEnvironment,
) -> None:
    settings = environment.settings.model_copy(update={"mode": "PRODUCTION"})
    with pytest.raises(ValueError, match="模拟身份"):
        create_application(
            settings, SimulatedIdentityStore(), environment.http_client, environment.secret_provider
        )


def resource_client(environment: IdentityEnvironment, access: AccessRequest) -> TestClient:
    app = create_application(
        environment.settings,
        environment.store,
        environment.http_client,
        environment.secret_provider,
    )
    service = cast(IdentityService, app.state.identity_service)

    @app.get("/test/resource", response_model=TrustedExecutionContext)
    def read_resource(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> TrustedExecutionContext:
        return service.authorize(service.authenticate(request, credentials), access)

    return TestClient(app, base_url="https://localhost")


def authorized_resource(environment: IdentityEnvironment) -> AccessRequest:
    grant = environment.identity.grants[0]
    return AccessRequest(
        environment_id=grant.environment_id,
        organization_id=grant.organization_id,
        resource_id=grant.resource_id,
        action=grant.action,
        purpose=grant.purpose,
    )


def test_ac_c04_resource_consumer_receives_trusted_actor_and_grant(
    environment: IdentityEnvironment,
) -> None:
    access = authorized_resource(environment)
    token = environment.token(principal_id=str(uuid4()), initiator_id=str(uuid4()))
    with resource_client(environment, access) as client:
        response = client.get("/test/resource", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200
    context = response.json()
    principal_id = str(environment.identity.principal.principal_id)
    assert context["initiator_id"] == context["executor_id"] == principal_id
    assert context["resource_id"] == str(access.resource_id)
    assert context["approval_ref"] == str(environment.identity.grants[0].approval_ref)
    assert context["policy_version"] == "1"


@pytest.mark.parametrize(
    "field",
    ["environment_id", "organization_id", "resource_id", "action", "purpose", "delegation_id"],
)
def test_ac_c04_resource_consumer_rejects_scope_expansion(
    environment: IdentityEnvironment, field: str
) -> None:
    value = "unapproved" if field in {"action", "purpose"} else uuid4()
    access = authorized_resource(environment).model_copy(update={field: value})
    with resource_client(environment, access) as client:
        response = client.get(
            "/test/resource", headers={"Authorization": "Bearer " + environment.token()}
        )
    assert response.status_code == 403


@pytest.mark.parametrize("change", ["expired", "revoked", "membership_expired", "removed"])
def test_ac_c04_current_grant_and_membership_limit_resource_consumption(
    environment: IdentityEnvironment, change: str
) -> None:
    access = authorized_resource(environment)
    headers = {"Authorization": "Bearer " + environment.token()}
    now = datetime.now(UTC)
    grant = environment.identity.grants[0]
    updates: dict[str, Any] = {"policy_version": "2"}
    if change == "expired":
        updates["grants"] = (grant.model_copy(update={"valid_until": now - timedelta(seconds=1)}),)
    elif change == "revoked":
        updates["grants"] = (grant.model_copy(update={"revoked_at": now}),)
    elif change == "membership_expired":
        updates["memberships"] = (
            environment.identity.memberships[0].model_copy(update={"valid_until": now}),
        )
    else:
        updates["grants"] = ()
    with resource_client(environment, access) as client:
        assert client.get("/test/resource", headers=headers).status_code == 200
        environment.store.put_identity(environment.identity.model_copy(update=updates))
        assert client.get("/test/resource", headers=headers).status_code == 403


@pytest.fixture
def service_identity(environment: IdentityEnvironment) -> IdentityRecord:
    now = datetime.now(UTC)
    grant = environment.identity.grants[0]
    executor_id = uuid4()
    owner = ServiceOwnership(
        organization_id=grant.organization_id,
        department_id=uuid4(),
        responsible_employee_id=environment.identity.principal.principal_id,
        cost_center_id=uuid4(),
        budget_scope_id=uuid4(),
        purpose=grant.purpose,
        valid_from=now - timedelta(hours=1),
        valid_until=now + timedelta(hours=1),
        approval_ref=uuid4(),
    )
    delegation = ServiceDelegation(
        delegation_id=uuid4(),
        environment_id=grant.environment_id,
        organization_id=grant.organization_id,
        executor_id=executor_id,
        initiator_id=environment.identity.principal.principal_id,
        initiator_issuer=environment.identity.issuer,
        initiator_subject=environment.identity.subject,
        initiator_authentication_version="1",
        executor_authentication_version="1",
        department_id=owner.department_id,
        responsible_employee_id=owner.responsible_employee_id,
        cost_center_id=owner.cost_center_id,
        budget_scope_id=owner.budget_scope_id,
        resource_ids=(grant.resource_id,),
        actions=(grant.action,),
        purpose=grant.purpose,
        valid_from=now - timedelta(hours=1),
        valid_until=now + timedelta(hours=1),
        revoked_at=None,
        approval_ref=uuid4(),
    )
    record = environment.identity.model_copy(
        update={
            "subject": "simulation-service-001",
            "principal": PrincipalView(
                principal_id=executor_id,
                kind=Kind.SERVICE,
                display_name="模拟服务",
                status="Active",
            ),
            "grants": (grant.model_copy(update={"grant_id": uuid4()}),),
            "service_ownership": owner,
            "delegations": (delegation,),
        }
    )
    environment.store.put_identity(record)
    return record


def test_ac_c04_service_delegation_preserves_original_initiator(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    delegation = service_identity.delegations[0]
    access = authorized_resource(environment).model_copy(
        update={"delegation_id": delegation.delegation_id}
    )
    headers = {
        "Authorization": "Bearer "
        + environment.token(sub=service_identity.subject, initiator_id=str(uuid4()))
    }
    with resource_client(environment, access) as client:
        response = client.get("/test/resource", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["initiator_id"] == str(environment.identity.principal.principal_id)
    assert body["executor_id"] == str(service_identity.principal.principal_id)
    assert body["delegation_id"] == str(delegation.delegation_id)
    assert body["delegation_approval_ref"] == str(delegation.approval_ref)
    assert body["cost_center_id"] == str(delegation.cost_center_id)
    assert body["grant_id"] == str(service_identity.grants[0].grant_id)


@pytest.mark.parametrize(
    "change",
    [
        "expired",
        "revoked",
        "different_resource",
        "different_executor",
        "initiator_version",
        "executor_version",
    ],
)
def test_ac_c04_service_delegation_rechecks_full_scope_and_identity_versions(
    environment: IdentityEnvironment, service_identity: IdentityRecord, change: str
) -> None:
    delegation = service_identity.delegations[0]
    updates: dict[str, Any] = {}
    if change == "expired":
        updates["valid_until"] = datetime.now(UTC) - timedelta(seconds=1)
    elif change == "revoked":
        updates["revoked_at"] = datetime.now(UTC)
    elif change == "different_resource":
        updates["resource_ids"] = (uuid4(),)
    elif change == "different_executor":
        updates["executor_id"] = uuid4()
    elif change == "initiator_version":
        updates["initiator_authentication_version"] = "2"
    else:
        updates["executor_authentication_version"] = "2"
    record = service_identity.model_copy(
        update={"policy_version": "2", "delegations": (delegation.model_copy(update=updates),)}
    )
    environment.store.put_identity(record)
    access = authorized_resource(environment).model_copy(
        update={"delegation_id": delegation.delegation_id}
    )
    with resource_client(environment, access) as client:
        response = client.get(
            "/test/resource",
            headers={"Authorization": "Bearer " + environment.token(sub=record.subject)},
        )
    assert response.status_code == 403
    expected_code = "INITIATOR_DENIED" if change == "initiator_version" else "DELEGATION_DENIED"
    assert response.json()["code"] == expected_code


def test_ac_c04_service_cannot_continue_after_original_initiator_loses_access(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    access = authorized_resource(environment).model_copy(
        update={"delegation_id": service_identity.delegations[0].delegation_id}
    )
    headers = {"Authorization": "Bearer " + environment.token(sub=service_identity.subject)}
    with resource_client(environment, access) as client:
        assert client.get("/test/resource", headers=headers).status_code == 200
        environment.store.put_identity(
            environment.identity.model_copy(update={"policy_version": "2", "grants": ()})
        )
        assert client.get("/test/resource", headers=headers).status_code == 403


def test_ac_c04_identity_provider_failure_stops_without_retry(
    environment: IdentityEnvironment,
) -> None:
    calls: list[httpx.Request] = []

    def unavailable(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ConnectError("模拟身份服务不可用", request=request)

    with httpx.Client(transport=httpx.MockTransport(unavailable)) as http_client:
        environment.http_client = http_client
        with environment.client() as client:
            response = client.get(
                "/api/v1/session", headers={"Authorization": "Bearer " + environment.token()}
            )
    assert response.status_code == 503
    assert response.json()["code"] == "IDENTITY_PROVIDER_UNAVAILABLE"
    assert len(calls) == 1


def test_ac_c04_runtime_session_spec_declares_both_identity_methods(
    environment: IdentityEnvironment,
) -> None:
    app = create_application(
        environment.settings,
        environment.store,
        environment.http_client,
        environment.secret_provider,
    )
    specification = app.openapi()
    operation = specification["paths"]["/api/v1/session"]["get"]
    assert operation["operationId"] == "getSession"
    assert operation["x-permission"] == "session.read"
    assert {tuple(item) for item in operation["security"]} == {("delegatedToken",), ("session",)}
    assert {"400", "401", "403", "503"} <= operation["responses"].keys()
    assert specification["components"]["securitySchemes"]["session"]["name"] == "senly_session"


@pytest.mark.parametrize("problem", ["signature", "token_type"])
def test_ac_c04_invalid_signature_and_id_token_are_rejected(
    environment: IdentityEnvironment, problem: str
) -> None:
    key = environment.signing_key
    token_type = "JWT"
    if problem == "signature":
        key = RSAKey.generate_key(2048)
        token_type = "at+jwt"
    claims = jwt.decode(environment.token(), environment.signing_key, algorithms=["RS256"]).claims
    token = jwt.encode(
        {"alg": "RS256", "kid": environment.signing_key.kid, "typ": token_type},
        claims,
        key,
        algorithms=["RS256"],
    )
    with environment.client() as client:
        response = client.get("/api/v1/session", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_TOKEN"


@pytest.mark.parametrize("change", ["revoked", "expired", "identity_version", "ambiguous"])
def test_ac_c04_cookie_sessions_revalidate_current_identity(
    environment: IdentityEnvironment, change: str
) -> None:
    cookie_value = secrets.token_urlsafe(32)
    digest = hashlib.sha256(cookie_value.encode()).hexdigest()
    now = datetime.now(UTC)
    session = SessionRecord(
        environment_id=environment.settings.environment_id,
        session_digest=digest,
        csrf_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        principal_id=environment.identity.principal.principal_id,
        issuer=environment.identity.issuer,
        subject=environment.identity.subject,
        client_id=environment.settings.client_id,
        authentication_version="1",
        created_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=5),
        revoked_at=None,
    )
    if change == "expired":
        session = session.model_copy(update={"expires_at": now - timedelta(seconds=1)})
    environment.store.create_session(session)
    with environment.client() as client:
        client.cookies.set("senly_session", cookie_value)
        if change != "expired":
            assert client.get("/api/v1/session").status_code == 200
        if change == "revoked":
            environment.store.revoke_session(digest)
        elif change == "identity_version":
            environment.store.put_identity(
                environment.identity.model_copy(
                    update={"authentication_version": "2", "policy_version": "2"}
                )
            )
        headers: dict[str, str] = {}
        if change == "ambiguous":
            headers["Authorization"] = "Bearer " + environment.token()
        response = client.get("/api/v1/session", headers=headers)
    assert response.status_code == (400 if change == "ambiguous" else 401)


def start_browser_login(environment: IdentityEnvironment, client: TestClient) -> dict[str, str]:
    response = client.get("/api/v1/auth/login", follow_redirects=False)
    assert response.status_code == 302
    parameters = httpx.URL(response.headers["location"]).params
    assert parameters["response_type"] == "code"
    assert parameters["code_challenge_method"] == "S256"
    assert "openid" in parameters["scope"].split()
    code = secrets.token_urlsafe(32)
    environment.authorization_codes[code] = (parameters["nonce"], parameters["code_challenge"])
    return {"code": code, "state": parameters["state"]}


def test_ac_c04_oidc_login_creates_secure_session_and_logout_requires_csrf(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
        session_headers = response.headers.get_list("set-cookie")
        session_header = next(
            value for value in session_headers if value.startswith("senly_session=")
        )
        assert "HttpOnly" in session_header and "Secure" in session_header
        assert "SameSite=lax" in session_header
        assert client.get("/api/v1/session").status_code == 200
        assert client.post("/api/v1/auth/logout").status_code == 403
        csrf = client.cookies["senly_csrf"]
        headers = {"Origin": "https://localhost", "X-CSRF-Token": csrf}
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
        assert client.get("/api/v1/session").status_code == 401
    assert environment.token_exchanges == 1


def test_ac_c04_oidc_nonce_mismatch_cannot_create_session(environment: IdentityEnvironment) -> None:
    environment.wrong_nonce = True
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 401
        assert client.get("/api/v1/session").status_code == 401


@pytest.mark.parametrize(
    ("claim", "value"),
    [
        ("iss", "https://unapproved.localhost"),
        ("aud", "another-client"),
        ("sub", []),
        ("iat", False),
        ("iat", -1),
        ("iat", "invalid"),
        ("iat", 999999999999),
        ("exp", True),
        ("exp", float("inf")),
        ("exp", -1),
        ("azp", "another-client"),
        ("at_hash", "incorrect"),
    ],
)
def test_ac_c04_invalid_id_token_cannot_create_session(
    environment: IdentityEnvironment, claim: str, value: Any
) -> None:
    environment.id_token_changes[claim] = value
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 401
        assert client.get("/api/v1/session").status_code == 401
    assert environment.token_exchanges == 1


def test_ac_c04_reauthentication_revokes_previous_session(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client, environment.client() as previous_browser:
        callback = start_browser_login(environment, client)
        client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        previous_browser.cookies.update(client.cookies)
        assert previous_browser.get("/api/v1/session").status_code == 200
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
        assert client.get("/api/v1/session").status_code == 200
        assert previous_browser.get("/api/v1/session").status_code == 401


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("issuer", "http://iam.localhost"),
        ("jwks_uri", "http://iam.localhost/jwks"),
        ("authorization_endpoint", "http://iam.localhost/authorize"),
        ("token_endpoint", "http://iam.localhost/token"),
        ("web_origin", "http://localhost"),
        ("web_origin", "https://localhost/some-path"),
        ("web_origin", "https://localhost?redirect=unexpected"),
        ("web_origin", "https://localhost#unexpected"),
        ("token_endpoint", "https://client:password@iam.localhost/token"),
        ("client_secret_ref", ""),
    ],
)
def test_ac_c04_invalid_identity_configuration_fails_before_serving(
    environment: IdentityEnvironment, field_name: str, value: str
) -> None:
    configuration = environment.settings.model_dump()
    configuration[field_name] = value
    with pytest.raises(ValidationError):
        IdentitySettings.model_validate(configuration)


def test_ac_c04_browser_protocol_metadata_matches_runtime_behavior(
    environment: IdentityEnvironment,
) -> None:
    specification = create_application(
        environment.settings,
        environment.store,
        environment.http_client,
        environment.secret_provider,
    ).openapi()
    for path, operation_id, status_code, permission in (
        ("login", "startBrowserLogin", "302", "public.browser_login"),
        ("callback", "completeBrowserLogin", "303", "public.browser_callback"),
    ):
        operation = specification["paths"]["/api/v1/auth/" + path]["get"]
        assert operation["operationId"] == operation_id
        assert operation["security"] == []
        assert operation["x-permission"] == permission
        assert "200" not in operation["responses"]
        assert {"Location", "Set-Cookie"} <= set(operation["responses"][status_code]["headers"])
        assert {"400", "401", "403", "503"} <= set(operation["responses"])
    logout = specification["paths"]["/api/v1/auth/logout"]["post"]
    assert logout["security"] == [{"session": []}]
    assert logout["x-permission"] == "session.end"
    assert "Set-Cookie" in logout["responses"]["204"]["headers"]
    required_headers = {
        item["name"] for item in logout["parameters"] if item["in"] == "header" and item["required"]
    }
    assert {"Origin", "X-CSRF-Token"} <= required_headers


def test_ac_c04_oidc_state_is_bound_to_browser_and_consumed_once(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client, environment.client() as other_browser:
        callback = start_browser_login(environment, client)
        denied = other_browser.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert denied.status_code == 401
        assert environment.token_exchanges == 0
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 303
        )
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 401
        )
    assert environment.token_exchanges == 1


@pytest.mark.parametrize(
    "failure", ["origin_missing", "origin_changed", "csrf_missing", "csrf_changed"]
)
def test_ac_c04_cookie_write_rejection_preserves_session(
    environment: IdentityEnvironment, failure: str
) -> None:
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 303
        )
        headers = {"Origin": "https://localhost", "X-CSRF-Token": client.cookies["senly_csrf"]}
        if failure == "origin_missing":
            headers.pop("Origin")
        elif failure == "origin_changed":
            headers["Origin"] = "https://unapproved.localhost"
        elif failure == "csrf_missing":
            headers.pop("X-CSRF-Token")
        else:
            headers["X-CSRF-Token"] = secrets.token_urlsafe(32)
        response = client.post("/api/v1/auth/logout", headers=headers)
        assert response.status_code == 403
        assert client.get("/api/v1/session").status_code == 200


def test_ac_c04_oidc_client_secret_rotation_is_read_at_token_exchange(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        replacement = environment.client_secret_version.model_copy(
            update={"version_id": uuid4(), "value": SecretStr(str(uuid4()))}
        )
        environment.secret_provider.rotate(
            environment.client_secret_version.version_id, replacement
        )
        environment.expected_client_secret = replacement.value
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
        assert client.get("/api/v1/session").status_code == 200
        assert replacement.value.get_secret_value() not in environment.settings.model_dump_json()
        assert replacement.value.get_secret_value() not in str(response.headers)
    assert environment.token_exchanges == 1


def test_ac_c04_browser_binding_rotation_rejects_previous_authorization(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        replacement = environment.binding_secret_version.model_copy(
            update={"version_id": uuid4(), "value": SecretStr(str(uuid4()))}
        )
        environment.secret_provider.rotate(
            environment.binding_secret_version.version_id, replacement
        )
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 401
        assert environment.token_exchanges == 0
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
        assert client.get("/api/v1/session").status_code == 200


def test_ac_c04_unavailable_secret_stops_login_without_token_exchange(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        replacement = environment.client_secret_version.model_copy(
            update={"version_id": uuid4(), "revoked_at": datetime.now(UTC)}
        )
        environment.secret_provider.rotate(
            environment.client_secret_version.version_id, replacement
        )
        response = client.get("/api/v1/auth/login", follow_redirects=False)
        assert response.status_code == 503
        assert response.json()["code"] == "SECRET_PROVIDER_UNAVAILABLE"
        assert client.get("/api/v1/session").status_code == 401
    assert environment.token_exchanges == 0
