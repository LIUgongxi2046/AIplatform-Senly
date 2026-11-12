import time
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import SecretStr
from senly.identity.models import AccessRequest, ResourceGrant, TrustedExecutionContext
from senly.identity.service import IdentityService
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import RunScope
from sqlalchemy import text
from test_run_service import scenario

from tests.security.test_request_identity import IdentityEnvironment


def grant(environment: IdentityEnvironment, resource_id: UUID, action: str) -> None:
    record = environment.identity
    now = datetime.now(UTC)
    resource_grant = ResourceGrant(
        environment_id=record.environment_id,
        organization_id=record.memberships[0].organization_id,
        resource_id=resource_id,
        action=action,
        purpose="SIMULATED-FR12",
        grant_id=uuid4(),
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
        revoked_at=None,
        approval_ref=uuid4(),
    )
    updated = record.model_copy(
        update={
            "grants": (*record.grants, resource_grant),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.identity = updated
    environment.store.put_identity(updated)


def runtime_client(environment: IdentityEnvironment):
    service, provider, _, create_request = scenario()
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)

    def authorize(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        current = identity.authenticate(request, credentials)
        return identity.authorize(
            current,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=environment.identity.memberships[0].organization_id,
                resource_id=resource_id,
                action=action,
                purpose="SIMULATED-FR12",
            ),
        )

    codec = CursorCodec(SecretStr(str(uuid4())), 3600)

    def listing(request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        record = identity.read_current(identity.authenticate(request, credentials))
        now = datetime.now(UTC)
        run_ids = [
            grant.resource_id
            for grant in record.grants
            if (
                grant.action == "run.read"
                and grant.purpose == "SIMULATED-FR12"
                and grant.revoked_at is None
                and grant.valid_from <= now < grant.valid_until
            )
        ]
        if not run_ids:
            return None, []
        return authorize(request, run_ids[0], "run.read"), run_ids

    install_runtime(app, service, authorize, codec, listing)
    return client, service, provider, create_request


def test_actual_signed_identity_enters_run_api_and_current_revocation(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-api-create",
    }
    with client:
        response = client.post(
            "/api/v1/runs",
            json=request.model_dump(mode="json", exclude_unset=True),
            headers=headers,
        )
        assert response.status_code == 202
        run_id = UUID(response.json()["run_id"])
        assert response.json()["initiator_id"] == str(environment.identity.principal.principal_id)
        grant(environment, run_id, "run.read")
        snapshot = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers)
        assert snapshot.status_code == 200
        cursor = snapshot.json()["run"]["cursor"]
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor", params={"cursor": cursor}, headers=headers
            ).status_code
            == 204
        )
        changed = environment.identity.model_copy(
            update={
                "enabled": False,
                "policy_version": str(int(environment.identity.policy_version) + 1),
            }
        )
        environment.store.put_identity(changed)
        assert client.get(f"/api/v1/runs/{run_id}", headers=headers).status_code == 403
    service.engine.dispose()


def test_client_cannot_supply_initiator_or_unapproved_application(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    payload = request.model_dump(mode="json", exclude_unset=True)
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-api-reject",
    }
    with client:
        assert client.post("/api/v1/runs", json=payload, headers=headers).status_code == 403
        grant(environment, request.application_id, "application.run")
        payload["initiator_id"] = str(uuid4())
        assert client.post("/api/v1/runs", json=payload, headers=headers).status_code == 422
    service.engine.dispose()


def test_list_pages_follow_current_grants_and_stable_query(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    headers = {"Authorization": "Bearer " + environment.token()}
    ids: list[UUID] = []
    with client:
        for index in range(3):
            response = client.post(
                "/api/v1/runs",
                json=request.model_dump(mode="json", exclude_unset=True),
                headers={**headers, "Idempotency-Key": f"SIMULATED-list-{index}"},
            )
            assert response.status_code == 202
            ids.append(UUID(response.json()["run_id"]))
        grant(environment, ids[0], "run.read")
        grant(environment, ids[2], "run.read")
        first = client.get("/api/v1/runs", params={"limit": 1}, headers=headers)
        assert first.status_code == 200
        page = first.json()
        assert len(page["items"]) == 1 and page["next_cursor"] is not None
        second = client.get(
            "/api/v1/runs", params={"limit": 1, "cursor": page["next_cursor"]}, headers=headers
        )
        assert second.status_code == 200
        all_ids = {UUID(page["items"][0]["run_id"]), UUID(second.json()["items"][0]["run_id"])}
        assert all_ids == {ids[0], ids[2]}
        assert second.json()["next_cursor"] is None
        wrong_query = client.get(
            "/api/v1/runs",
            params={"limit": 1, "cursor": page["next_cursor"], "execution_state": "Running"},
            headers=headers,
        )
        assert wrong_query.status_code == 403
    service.engine.dispose()


def test_expired_http_cursor_refreshes_snapshot_at_same_watermark(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    simulated_retention = timedelta(seconds=10)
    service.stream.retention = simulated_retention
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-cursor-expiry",
    }
    with client:
        created = client.post(
            "/api/v1/runs",
            json=request.model_dump(mode="json", exclude_unset=True),
            headers=headers,
        )
        assert created.status_code == 202
        run_id = UUID(created.json()["run_id"])
        grant(environment, run_id, "run.read")
        original = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
        cursor = original["run"]["cursor"]
        scope = RunScope(
            UUID(original["run"]["environment_id"]),
            UUID(original["run"]["organization_id"]),
            run_id,
        )
        with service.engine.begin() as connection:
            position = (
                connection.execute(
                    text(
                        "SELECT cursor,expires_at FROM runtime.stream_head "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id"
                    ),
                    scope.parameters(),
                )
                .mappings()
                .one()
            )
        time.sleep(max(0.0, (position["expires_at"] - datetime.now(UTC)).total_seconds()))
        with service.engine.begin() as connection:
            expired = connection.scalar(
                text(
                    "SELECT expires_at<=statement_timestamp() FROM runtime.stream_cursor "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND cursor=:position"
                ),
                {**scope.parameters(), "position": position["cursor"]},
            )
        assert expired is True
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor", params={"cursor": cursor}, headers=headers
            ).status_code
            == 410
        )
        current = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
        assert current["run"]["cursor"] != cursor
        assert current["run"]["version"] == original["run"]["version"]
        assert current["run"]["snapshot_sequence"] == original["run"]["snapshot_sequence"]
        assert current["resources"] == original["resources"]
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor",
                params={"cursor": current["run"]["cursor"]},
                headers=headers,
            ).status_code
            == 204
        )
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor", params={"cursor": cursor}, headers=headers
            ).status_code
            == 410
        )
        service.activate(scope, int(current["run"]["version"]), authorized=True)
        with service.engine.begin() as connection:
            head = service.stream.snapshot(connection, scope)
            assert head.run.execution_state.value == "Running"
            rows = (
                connection.execute(
                    text(
                        "SELECT event FROM runtime.stream_event "
                        "WHERE run_id=:run AND sequence>:sequence"
                    ),
                    {"run": run_id, "sequence": int(current["run"]["snapshot_sequence"])},
                )
                .scalars()
                .all()
            )
            assert len(rows) == 1
            assert rows[0]["event_type"] == "run.state_changed"
    service.engine.dispose()
