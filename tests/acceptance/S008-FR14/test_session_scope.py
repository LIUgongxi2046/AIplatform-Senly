from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from time import sleep
from typing import Any
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from tests.security.test_request_identity import IdentityEnvironment, start_browser_login


def login(environment: IdentityEnvironment, client: TestClient) -> dict[str, str]:
    callback = start_browser_login(environment, client)
    response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
    assert response.status_code == 303
    return {
        "Origin": "https://localhost",
        "X-CSRF-Token": client.cookies["senly_csrf"],
    }


def selection(environment: IdentityEnvironment) -> dict[str, Any]:
    membership = environment.identity.memberships[0]
    assert membership.membership_id is not None
    assert membership.position_id is not None
    return {
        "environment_id": str(environment.settings.environment_id),
        "organization_id": str(membership.organization_id),
        "membership_id": str(membership.membership_id),
        "position_id": str(membership.position_id),
        "purpose": environment.identity.grants[0].purpose,
        "policy_version": environment.identity.policy_version,
        "expected_scope_version": None,
    }


def test_fr14_l02_scope_is_persisted_and_read_from_normal_session(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-select-1"}
        body = selection(environment)
        response = client.post("/api/v1/session/scope", json=body, headers=headers)
        assert response.status_code == 200
        scope = response.json()["current_scope"]
        assert scope["scope_version"] == "1"
        assert scope["membership_id"] == body["membership_id"]
        assert scope["position_id"] == body["position_id"]
        assert scope["organization_id"] == body["organization_id"]
        assert scope["purpose"] == body["purpose"]
        assert client.get("/api/v1/session").json()["current_scope"] == scope
    with environment.client() as reopened:
        reopened.cookies.update(client.cookies)
        assert reopened.get("/api/v1/session").json()["current_scope"] == scope


def test_fr14_scope_repeat_and_version_comparison_preserve_current_selection(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-repeat"}
        body = selection(environment)
        first = client.post("/api/v1/session/scope", json=body, headers=headers)
        assert first.status_code == 200
        repeated = client.post("/api/v1/session/scope", json=body, headers=headers)
        assert repeated.json() == first.json()
        stale = client.post(
            "/api/v1/session/scope",
            json=body,
            headers={**headers, "Idempotency-Key": "scope-stale"},
        )
        assert stale.status_code == 409
        updated = {**body, "expected_scope_version": "1"}
        conflict = client.post("/api/v1/session/scope", json=updated, headers=headers)
        assert conflict.status_code == 409
        second = client.post(
            "/api/v1/session/scope",
            json=updated,
            headers={**headers, "Idempotency-Key": "scope-next"},
        )
        assert second.status_code == 200
        assert second.json()["current_scope"]["scope_version"] == "2"


@pytest.mark.parametrize(
    "field", ["environment_id", "organization_id", "membership_id", "position_id", "purpose"]
)
def test_fr14_scope_choice_cannot_expand_current_identity(
    environment: IdentityEnvironment, field: str
) -> None:
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-denied"}
        body = selection(environment)
        body[field] = "未批准用途" if field == "purpose" else str(uuid4())
        response = client.post("/api/v1/session/scope", json=body, headers=headers)
        assert response.status_code == 403
        assert client.get("/api/v1/session").json()["current_scope"] is None


def test_fr14_policy_change_invalidates_scope_and_preserves_monotonic_versions(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-initial"}
        body = selection(environment)
        first = client.post("/api/v1/session/scope", json=body, headers=headers)
        assert first.status_code == 200
        updated = environment.identity.model_copy(update={"policy_version": "2"})
        environment.store.put_identity(updated)
        environment.identity = updated
        assert client.get("/api/v1/session").json()["current_scope"] is None
        body["policy_version"] = "2"
        response = client.post(
            "/api/v1/session/scope",
            json=body,
            headers={**headers, "Idempotency-Key": "scope-after-policy"},
        )
        assert response.status_code == 200
        assert response.json()["current_scope"]["scope_version"] == "2"


def test_fr14_scope_write_requires_cookie_origin_and_csrf(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        body = selection(environment)
        assert (
            client.post(
                "/api/v1/session/scope",
                json=body,
                headers={"Idempotency-Key": "scope-unauthenticated"},
            ).status_code
            == 401
        )
        login(environment, client)
        denied = client.post(
            "/api/v1/session/scope",
            json=body,
            headers={"Idempotency-Key": "scope-missing-csrf"},
        )
        assert denied.status_code == 403


def test_fr14_concurrent_choices_commit_one_scope_version(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as browser:
        headers = login(environment, browser)
        body = selection(environment)
        barrier = Barrier(2)

        def choose(key: str) -> int:
            with environment.client() as client:
                client.cookies.update(browser.cookies)
                barrier.wait(timeout=5)
                return client.post(
                    "/api/v1/session/scope",
                    json=body,
                    headers={**headers, "Idempotency-Key": key},
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(choose, key) for key in ("scope-a", "scope-b")]
            assert sorted(future.result() for future in futures) == [200, 409]
        assert browser.get("/api/v1/session").json()["current_scope"]["scope_version"] == "1"


def test_fr14_session_scope_metadata_preserves_cookie_and_write_guards(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        specification = client.get("/openapi.json").json()
    operation = specification["paths"]["/api/v1/session/scope"]["post"]
    assert operation["operationId"] == "selectSessionScope"
    assert operation["security"] == [{"session": []}]
    assert operation["x-permission"] == "session.select_scope"
    assert {"200", "400", "401", "403", "409", "422", "503"} <= operation["responses"].keys()
    required = {item["name"] for item in operation["parameters"] if item["required"]}
    assert {"Idempotency-Key", "Origin", "X-CSRF-Token"} <= required


def test_fr14_valid_organization_switch_keeps_current_scope_version(
    environment: IdentityEnvironment,
) -> None:
    original = environment.identity.memberships[0]
    other = original.model_copy(
        update={
            "organization_id": uuid4(),
            "membership_id": uuid4(),
            "position_id": uuid4(),
        }
    )
    grant = environment.identity.grants[0].model_copy(
        update={
            "organization_id": other.organization_id,
            "grant_id": uuid4(),
            "resource_id": uuid4(),
            "purpose": "模拟跨组织核查",
        }
    )
    record = environment.identity.model_copy(
        update={
            "memberships": (original, other),
            "grants": (*environment.identity.grants, grant),
            "policy_version": "2",
        }
    )
    environment.store.put_identity(record)
    environment.identity = record
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-org-one"}
        first = client.post("/api/v1/session/scope", json=selection(environment), headers=headers)
        assert first.status_code == 200
        body = {
            **selection(environment),
            "organization_id": str(other.organization_id),
            "membership_id": str(other.membership_id),
            "position_id": str(other.position_id),
            "purpose": grant.purpose,
            "expected_scope_version": "1",
        }
        second = client.post(
            "/api/v1/session/scope",
            json=body,
            headers={**headers, "Idempotency-Key": "scope-org-two"},
        )
        assert second.status_code == 200
        scope = second.json()["current_scope"]
        assert scope["organization_id"] == str(other.organization_id)
        assert scope["scope_version"] == "2"
        assert client.get("/api/v1/session").json()["current_scope"] == scope


def test_fr14_same_time_positions_keep_complete_membership_identity(
    environment: IdentityEnvironment,
) -> None:
    original = environment.identity.memberships[0]
    other = original.model_copy(update={"membership_id": uuid4(), "position_id": uuid4()})
    record = environment.identity.model_copy(
        update={
            "memberships": (original, other),
            "policy_version": "2",
        }
    )
    environment.store.put_identity(record)
    environment.identity = record
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-position-one"}
        body = selection(environment)
        invalid = {**body, "position_id": str(other.position_id)}
        denied = client.post("/api/v1/session/scope", json=invalid, headers=headers)
        assert denied.status_code == 403
        selected = {**invalid, "membership_id": str(other.membership_id)}
        response = client.post("/api/v1/session/scope", json=selected, headers=headers)
        assert response.status_code == 200
        assert response.json()["current_scope"]["membership_id"] == str(other.membership_id)
        assert response.json()["current_scope"]["position_id"] == str(other.position_id)


def test_fr14_scope_natural_expiry_preserves_counter_after_new_authorization(
    environment: IdentityEnvironment,
) -> None:
    expires_at = datetime.now(UTC) + timedelta(seconds=2)
    grant = environment.identity.grants[0].model_copy(update={"valid_until": expires_at})
    record = environment.identity.model_copy(update={"grants": (grant,), "policy_version": "2"})
    environment.store.put_identity(record)
    environment.identity = record
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-before-expiry"}
        first = client.post("/api/v1/session/scope", json=selection(environment), headers=headers)
        assert first.status_code == 200
        assert datetime.fromisoformat(first.json()["current_scope"]["expires_at"]) == expires_at
        sleep(max(0, (expires_at - datetime.now(UTC)).total_seconds()) + 0.05)
        assert client.get("/api/v1/session").json()["current_scope"] is None
        renewed = record.model_copy(
            update={
                "grants": (
                    grant.model_copy(
                        update={"valid_until": datetime.now(UTC) + timedelta(hours=1)}
                    ),
                ),
                "policy_version": "3",
            }
        )
        environment.store.put_identity(renewed)
        environment.identity = renewed
        second = client.post(
            "/api/v1/session/scope",
            json=selection(environment),
            headers={**headers, "Idempotency-Key": "scope-after-expiry"},
        )
        assert second.status_code == 200
        assert second.json()["current_scope"]["scope_version"] == "2"


def test_fr14_reauthentication_cannot_replay_another_session_scope_command(
    environment: IdentityEnvironment,
) -> None:
    with environment.client() as client:
        headers = {**login(environment, client), "Idempotency-Key": "scope-original-session"}
        body = selection(environment)
        first = client.post("/api/v1/session/scope", json=body, headers=headers)
        assert first.status_code == 200
        current_headers = {
            **login(environment, client),
            "Idempotency-Key": "scope-original-session",
        }
        repeated = client.post("/api/v1/session/scope", json=body, headers=current_headers)
        assert repeated.status_code == 409
        assert repeated.json()["code"] == "IDEMPOTENCY_CONFLICT"
        assert client.get("/api/v1/session").json()["current_scope"] is None
