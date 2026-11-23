import hashlib
from collections.abc import Iterator
from uuid import uuid4

import pytest
from joserfc.jwk import RSAKey
from senly.identity.postgres import PostgresIdentityStore
from sqlalchemy import text

from tests.security.test_request_identity import (
    IdentityEnvironment,
    create_environment,
    start_browser_login,
)


@pytest.fixture
def external_environment() -> Iterator[IdentityEnvironment]:
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    yield from create_environment(key, use_postgres=True)


def install_external_identity(environment: IdentityEnvironment) -> str:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    subject = "SIMULATED-external-" + str(uuid4())
    with store.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :scope, true)"),
            {"scope": str(store.environment_id)},
        )
        connection.execute(
            text(
                "INSERT INTO identity.external_identity "
                "(environment_id,issuer,external_subject,principal_id,enabled) "
                "VALUES (:environment_id,:issuer,:subject,:principal_id,true)"
            ),
            {
                "environment_id": store.environment_id,
                "issuer": environment.identity.issuer,
                "subject": subject,
                "principal_id": environment.identity.principal.principal_id,
            },
        )
    return subject


def test_fr14_external_login_keeps_original_subject_and_current_permissions(
    external_environment: IdentityEnvironment,
) -> None:
    environment = external_environment
    subject = install_external_identity(environment)
    environment.id_token_changes["sub"] = subject
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
        digest = hashlib.sha256(client.cookies["senly_session"].encode()).hexdigest()
        original_session = environment.store.read_session(digest)
        assert original_session is not None
        assert original_session.subject == subject
        assert original_session.principal_id == environment.identity.principal.principal_id
        current = client.get("/api/v1/session")
        assert current.status_code == 200
        assert current.json()["principal"]["principal_id"] == str(original_session.principal_id)
        assert len(current.json()["capabilities"]) == 1
        environment.store.put_identity(
            environment.identity.model_copy(update={"policy_version": "2", "grants": ()})
        )
        updated = client.get("/api/v1/session")
        assert updated.status_code == 200
        assert updated.json()["policy_version"] == "2"
        assert updated.json()["capabilities"] == []
        assert environment.store.read_session(digest) == original_session
    with environment.client() as client:
        token = environment.token(sub=subject)
        bearer = client.get("/api/v1/session", headers={"Authorization": "Bearer " + token})
        assert bearer.status_code == 200
        assert bearer.json()["principal"]["principal_id"] == str(original_session.principal_id)
        assert bearer.json()["capabilities"] == []


def test_fr14_external_revocation_blocks_existing_cookie_and_bearer(
    external_environment: IdentityEnvironment,
) -> None:
    environment = external_environment
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    subject = install_external_identity(environment)
    environment.id_token_changes["sub"] = subject
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 303
        )
        digest = hashlib.sha256(client.cookies["senly_session"].encode()).hexdigest()
        original_session = store.read_session(digest)
        assert original_session is not None and original_session.subject == subject
        with store.engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('senly.environment_id', :scope, true)"),
                {"scope": str(store.environment_id)},
            )
            connection.execute(
                text(
                    "UPDATE identity.external_identity SET enabled=false,version=version+1 "
                    "WHERE environment_id=:environment_id AND issuer=:issuer "
                    "AND external_subject=:subject"
                ),
                {
                    "environment_id": store.environment_id,
                    "issuer": environment.identity.issuer,
                    "subject": subject,
                },
            )
        denied = client.get("/api/v1/session")
        assert denied.status_code == 403
        assert denied.json()["code"] == "IDENTITY_DISABLED"
        assert store.read_session(digest) == original_session
    with environment.client() as client:
        alias = client.get(
            "/api/v1/session", headers={"Authorization": "Bearer " + environment.token(sub=subject)}
        )
        assert alias.status_code == 403
        original = client.get(
            "/api/v1/session", headers={"Authorization": "Bearer " + environment.token()}
        )
        assert original.status_code == 200
        callback = start_browser_login(environment, client)
        denied_login = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert denied_login.status_code == 403
        assert denied_login.json()["code"] == "LOGIN_IDENTITY_DENIED"
