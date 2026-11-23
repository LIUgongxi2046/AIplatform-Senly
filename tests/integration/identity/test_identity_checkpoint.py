import json
from collections.abc import Iterator
from contextlib import closing
from uuid import uuid4

import pytest
from joserfc.jwk import RSAKey
from pydantic import SecretStr
from senly.identity import simulation_environment
from senly.identity.models import IdentityRecord
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretAccessError
from senly.identity.service import IdentityService

from tests.security.test_request_identity import IdentityEnvironment, start_browser_login
from tests.security.test_request_identity import service_identity as service_identity
from tests.security.test_request_identity import signing_key as signing_key


@pytest.fixture
def environment(signing_key: RSAKey) -> Iterator[IdentityEnvironment]:
    yield from simulation_environment.create_environment(signing_key, use_postgres=True)


def test_checkpoint_preserves_existing_session_and_current_grants(
    environment: IdentityEnvironment,
) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 303
        )
        cookies = dict(client.cookies)
        original = client.get("/api/v1/session").json()
    material = simulation_environment.capture_environment(environment)
    assert isinstance(material, SecretStr)
    private_exponent = environment.signing_key.as_dict(private=True)["d"]
    assert isinstance(private_exponent, str)
    assert private_exponent not in repr(material)
    current = environment.identity.model_copy(update={"grants": (), "policy_version": "2"})
    environment.store.put_identity(current)
    restored = simulation_environment.restore_environment(
        material, database_url=environment.store.engine.url.render_as_string(hide_password=False)
    )
    with closing(restored):
        recovered = next(restored)
        assert recovered.identity == current
        assert recovered.signing_key.thumbprint() == environment.signing_key.thumbprint()
        assert recovered.settings == environment.settings
        with recovered.client() as client:
            client.cookies.update(cookies)
            response = client.get("/api/v1/session")
            assert response.status_code == 200
            assert response.json()["principal"] == original["principal"]
            assert response.json()["policy_version"] == "2"
            assert response.json()["capabilities"] == []


def test_checkpoint_preserves_pending_oidc_authorization(environment: IdentityEnvironment) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        cookies = dict(client.cookies)
    material = simulation_environment.capture_environment(environment)
    restored = simulation_environment.restore_environment(
        material, database_url=environment.store.engine.url.render_as_string(hide_password=False)
    )
    with closing(restored):
        recovered = next(restored)
        with recovered.client() as client:
            client.cookies.update(cookies)
            assert (
                client.get(
                    "/api/v1/auth/callback", params=callback, follow_redirects=False
                ).status_code
                == 303
            )
            assert client.get("/api/v1/session").status_code == 200
            assert client.get("/api/v1/auth/callback", params=callback).status_code == 401


@pytest.mark.parametrize("change", ["disabled", "principal", "mode", "secret", "key"])
def test_checkpoint_rejects_invalid_current_authority_or_material(
    environment: IdentityEnvironment, change: str
) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    material = simulation_environment.capture_environment(environment)
    payload = json.loads(material.get_secret_value())
    if change == "disabled":
        environment.store.put_identity(
            environment.identity.model_copy(update={"enabled": False, "policy_version": "2"})
        )
    elif change == "principal":
        payload["principal_id"] = str(uuid4())
    elif change == "mode":
        payload["settings"]["mode"] = "PRODUCTION"
    elif change == "secret":
        payload["settings"]["client_secret_ref"] = str(uuid4())
    else:
        payload["signing_key_thumbprint"] = "invalid"
    restored = simulation_environment.restore_environment(
        SecretStr(json.dumps(payload)),
        database_url=environment.store.engine.url.render_as_string(hide_password=False),
    )
    with closing(restored), pytest.raises((ValueError, SecretAccessError)):
        next(restored)


def test_checkpoint_keeps_revoked_session_revoked(environment: IdentityEnvironment) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 303
        )
        cookies = dict(client.cookies)
        csrf = client.cookies["senly_csrf"]
        material = simulation_environment.capture_environment(environment)
        assert (
            client.post(
                "/api/v1/auth/logout", headers={"Origin": "https://localhost", "X-CSRF-Token": csrf}
            ).status_code
            == 204
        )
    restored = simulation_environment.restore_environment(
        material, database_url=environment.store.engine.url.render_as_string(hide_password=False)
    )
    with closing(restored):
        recovered = next(restored)
        with recovered.client() as client:
            client.cookies.update(cookies)
            assert client.get("/api/v1/session").status_code == 401


def test_checkpoint_preserves_selected_scope_and_service_identity(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    membership = environment.identity.memberships[0]
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
        selected = client.post(
            "/api/v1/session/scope",
            headers={
                "Origin": "https://localhost",
                "X-CSRF-Token": client.cookies["senly_csrf"],
                "Idempotency-Key": "SIMULATED-checkpoint-scope",
            },
            json={
                "environment_id": str(environment.settings.environment_id),
                "organization_id": str(membership.organization_id),
                "membership_id": str(membership.membership_id),
                "position_id": str(membership.position_id),
                "purpose": environment.identity.grants[0].purpose,
                "policy_version": environment.identity.policy_version,
                "expected_scope_version": None,
            },
        )
        assert selected.status_code == 200
        scope = selected.json()["current_scope"]
        cookies = dict(client.cookies)
    material = simulation_environment.capture_environment(environment)
    restored = simulation_environment.restore_environment(
        material, database_url=environment.store.engine.url.render_as_string(hide_password=False)
    )
    with closing(restored):
        recovered = next(restored)
        with recovered.client() as client:
            client.cookies.update(cookies)
            assert client.get("/api/v1/session").json()["current_scope"] == scope
            identity_service = IdentityService(
                recovered.settings, recovered.store, recovered.http_client
            )
            authenticated = identity_service.authenticate_service_token(
                SecretStr(recovered.token(sub=service_identity.subject))
            )
            current = identity_service.read_current(authenticated)
            assert current == service_identity


def test_checkpoint_captures_current_secret_versions(environment: IdentityEnvironment) -> None:
    assert isinstance(environment.store, PostgresIdentityStore)
    replacement = environment.client_secret_version.model_copy(
        update={"version_id": uuid4(), "value": SecretStr(str(uuid4()))}
    )
    environment.secret_provider.rotate(environment.client_secret_version.version_id, replacement)
    environment.expected_client_secret = replacement.value
    material = simulation_environment.capture_environment(environment)
    restored = simulation_environment.restore_environment(
        material, database_url=environment.store.engine.url.render_as_string(hide_password=False)
    )
    with closing(restored):
        recovered = next(restored)
        assert recovered.client_secret_version == replacement
        with recovered.client() as client:
            callback = start_browser_login(recovered, client)
            response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
            assert response.status_code == 303
            assert client.get("/api/v1/session").status_code == 200


def test_checkpoint_updates_when_original_authorization_code_is_consumed(
    environment: IdentityEnvironment,
) -> None:
    persisted: list[SecretStr] = []

    def persist() -> None:
        persisted.append(simulation_environment.capture_environment(environment))

    environment.authorization_codes_changed = persist
    with environment.client() as client:
        callback = start_browser_login(environment, client)
        persist()
        response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
        assert response.status_code == 303
    assert len(persisted) == 2
    payload = json.loads(persisted[-1].get_secret_value())
    assert len(json.loads(payload["authorization_codes"])) == 0


def test_checkpoint_updates_when_authorization_code_is_registered(
    environment: IdentityEnvironment,
) -> None:
    persisted: list[SecretStr] = []

    def persist() -> None:
        persisted.append(simulation_environment.capture_environment(environment))

    environment.authorization_codes_changed = persist
    code = uuid4().hex
    environment.register_authorization_code(code, uuid4().hex, uuid4().hex)
    assert len(persisted) == 1
    payload = json.loads(persisted[0].get_secret_value())
    assert len(json.loads(payload["authorization_codes"])) == 1
    with pytest.raises(ValueError):
        environment.register_authorization_code(code, uuid4().hex, uuid4().hex)
