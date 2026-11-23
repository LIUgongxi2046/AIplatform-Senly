import secrets
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr
from senly.cases.listing import CaseLists, install_case_lists
from senly.contracts.resource_api import ResourceApi
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.runtime.cursors import CursorCodec
from senly.runtime.errors import CursorUnavailable
from sqlalchemy import select
from sqlalchemy.engine import Engine

from tests.integration.cases.test_case_migration import case_database
from tests.integration.cases.test_case_reader import (
    ROOT,
    CaseReadEnvironment,
    case_read_environment,
)
from tests.integration.cases.test_work_item_create import body, work_environment
from tests.integration.cases.test_work_item_receipt import receipt_environment
from tests.security.test_request_identity import start_browser_login

__all__ = ["case_database", "case_read_environment", "work_environment", "receipt_environment"]


@pytest.fixture
def listing_environment(case_read_environment: CaseReadEnvironment) -> CaseReadEnvironment:
    environment = case_read_environment
    reader = environment.reader
    catalog = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/cases.resources.json").read_bytes()
    )
    service = CaseLists(reader, catalog, CursorCodec(SecretStr(secrets.token_urlsafe(48)), 3600))

    def authorize(
        request: Request, action: str, credentials: HTTPAuthorizationCredentials | None
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        authenticated = reader.authority.authenticate(request, credentials)
        context = reader.authority.authorize(
            authenticated,
            AccessRequest(
                environment_id=environment.identity.identity.environment_id,
                organization_id=environment.identity.identity.memberships[0].organization_id,
                resource_id=environment.identity.identity.memberships[0].organization_id,
                action=action,
                purpose="SIMULATED-FR30",
            ),
        )
        return authenticated, context

    install_case_lists(cast(FastAPI, environment.client.app), service, authorize)
    return environment


def grant_collection(environment: CaseReadEnvironment, name: str) -> None:
    identity = environment.identity.identity
    permission = {
        "cases": "case.read",
        "work-items": "work_item.read",
        "handoffs": "handoff.read",
    }[name]
    environment.identity.identity = identity.model_copy(
        update={
            "policy_version": str(int(identity.policy_version) + 1),
            "grants": (
                *identity.grants,
                identity.grants[0].model_copy(
                    update={
                        "grant_id": uuid4(),
                        "resource_id": identity.memberships[0].organization_id,
                        "action": permission,
                    }
                ),
            ),
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)


@pytest.mark.parametrize(
    ("name", "identifier", "key"),
    [
        ("cases", "case_id", "case_id"),
        ("work-items", "item_id", "work_item_id"),
        ("handoffs", "handoff_id", "handoff_id"),
    ],
)
def test_case_lists_read_current_authorized_resources_through_actual_http(
    listing_environment: CaseReadEnvironment,
    name: str,
    identifier: str,
    key: str,
) -> None:
    environment = listing_environment
    grant_collection(environment, name)
    response = environment.client.get("/api/v1/" + name, headers=environment.headers())
    assert response.status_code == 200, response.text
    result = response.json()
    assert set(result) == {"items", "next_cursor", "as_of"}
    assert [item[key] for item in result["items"]] == [str(getattr(environment, identifier))]
    for field in ("created_at", "updated_at", "deadline_at"):
        assert result["items"][0][field].endswith("Z")
    detail = environment.client.get(
        f"/api/v1/{name}/{getattr(environment, identifier)}", headers=environment.headers()
    )
    assert detail.status_code == 200 and detail.json() == result["items"][0]
    assert result["next_cursor"] is None
    assert result["as_of"]
    assert response.headers["Cache-Control"] == "no-store"


def test_case_lists_validate_filters_and_current_resource_grants(
    listing_environment: CaseReadEnvironment,
) -> None:
    environment = listing_environment
    client = environment.client
    assert client.get("/api/v1/cases").status_code == 401
    assert client.get("/api/v1/cases", headers=environment.headers()).status_code == 403
    grant_collection(environment, "cases")
    for query in (
        "owner_id=invalid",
        "status=",
        "search=unregistered",
        "status=InProgress&status=Completed",
        "limit=0",
        "limit=101",
    ):
        response = client.get("/api/v1/cases?" + query, headers=environment.headers())
        assert response.status_code == 422, response.text
    response = client.get("/api/v1/cases?status=unknown", headers=environment.headers())
    assert response.status_code == 200 and response.json()["items"] == []
    owner = environment.identity.identity.principal.principal_id
    response = client.get(
        "/api/v1/cases",
        params={"owner_id": str(owner).upper(), "status": "AwaitingReceipt"},
        headers=environment.headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["case_id"] == str(environment.case_id)
    assert (
        client.get(
            "/api/v1/cases", params={"owner_id": str(uuid4())}, headers=environment.headers()
        ).json()["items"]
        == []
    )
    current = environment.identity.identity
    environment.identity.identity = current.model_copy(
        update={
            "policy_version": str(int(current.policy_version) + 1),
            "grants": tuple(
                grant for grant in current.grants if grant.resource_id != environment.case_id
            ),
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    response = client.get("/api/v1/cases?limit=1", headers=environment.headers())
    assert response.status_code == 200 and response.json()["items"] == []
    assert response.json()["next_cursor"] is None


def test_case_lists_keep_other_purposes_and_ungranted_records_private(
    listing_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = listing_environment
    grant_collection(environment, "cases")
    table = environment.reader.tables["cases"]
    private_id, ungranted_id = uuid4(), uuid4()
    with case_database.begin() as connection:
        original = dict(
            connection.execute(select(table).where(table.c.case_id == environment.case_id))
            .mappings()
            .one()
        )
        for identifier, purpose in (
            (private_id, "SIMULATED-another-purpose"),
            (ungranted_id, "SIMULATED-FR30"),
        ):
            document = {
                **original,
                "case_id": identifier,
                "business_key": str(identifier),
                "purpose": purpose,
                "business_state": {**original["business_state"], "object_id": str(identifier)},
            }
            connection.execute(table.insert().values(**document))
    current = environment.identity.identity
    environment.identity.identity = current.model_copy(
        update={
            "policy_version": str(int(current.policy_version) + 1),
            "grants": (
                *current.grants,
                current.grants[0].model_copy(
                    update={"grant_id": uuid4(), "resource_id": private_id}
                ),
            ),
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    response = environment.client.get("/api/v1/cases?limit=1", headers=environment.headers())
    assert response.status_code == 200, response.text
    assert [item["case_id"] for item in response.json()["items"]] == [str(environment.case_id)]
    assert response.json()["next_cursor"] is None


def test_work_item_pages_preserve_snapshot_and_bind_original_filters(
    listing_environment: CaseReadEnvironment, receipt_environment: CaseReadEnvironment
) -> None:
    environment = listing_environment
    assert environment is receipt_environment
    created: list[UUID] = []
    for index in range(2):
        response = environment.client.post(
            "/api/v1/work-items",
            json=body(environment),
            headers={
                **environment.headers(),
                "Idempotency-Key": "SIMULATED-list-create-" + str(index),
            },
        )
        assert response.status_code == 201, response.text
        created.append(UUID(response.json()["work_item_id"]))
    current = environment.identity.identity
    extra = [
        current.grants[0].model_copy(
            update={"grant_id": uuid4(), "resource_id": identifier, "action": action}
        )
        for identifier in created
        for action in ("work_item.read", "work_item.accept")
    ]
    environment.identity.identity = current.model_copy(
        update={"grants": (*current.grants, *extra), "policy_version": "5"}
    )
    grant_collection(environment, "work-items")
    query = {"limit": 1, "case_id": str(environment.case_id), "status": "AwaitingReceipt"}
    first = environment.client.get(
        "/api/v1/work-items", params=query, headers=environment.headers()
    )
    assert first.status_code == 200, first.text
    original = first.json()
    assert original["items"][0]["work_item_id"] == str(environment.item_id)
    cursor = original["next_cursor"]
    assert cursor
    response = environment.client.post(
        f"/api/v1/work-items/{created[0]}/accept",
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-list-accept",
            "If-Match": '"1"',
        },
        json={"reason": "SIMULATED本人接收", "result_refs": []},
    )
    assert response.status_code == 200, response.text
    second = environment.client.get(
        "/api/v1/work-items", params={**query, "cursor": cursor}, headers=environment.headers()
    )
    assert second.status_code == 200, second.text
    assert second.json()["as_of"] == original["as_of"]
    assert second.json()["items"][0]["work_item_id"] == str(created[0])
    assert second.json()["items"][0]["version"] == "1"
    assert second.json()["items"][0]["status"] == "AwaitingReceipt"
    current_view = environment.client.get(
        f"/api/v1/work-items/{created[0]}", headers=environment.headers()
    )
    assert current_view.json()["status"] == "InProgress" and current_view.json()["version"] == "2"
    third = environment.client.get(
        "/api/v1/work-items",
        params={**query, "cursor": second.json()["next_cursor"]},
        headers=environment.headers(),
    )
    assert third.status_code == 200, third.text
    assert third.json()["items"][0]["work_item_id"] == str(created[1])
    assert third.json()["next_cursor"] is None
    for changes in ({"limit": 2}, {"status": "InProgress"}):
        with pytest.raises(PermissionError):
            environment.client.get(
                "/api/v1/work-items",
                params={**query, **changes, "cursor": cursor},
                headers=environment.headers(),
            )
    with pytest.raises(CursorUnavailable):
        environment.client.get(
            "/api/v1/work-items",
            params={**query, "cursor": "invalid"},
            headers=environment.headers(),
        )


def test_case_list_requires_current_cookie_scope_and_rechecks_scope_version(
    listing_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = listing_environment
    grant_collection(environment, "cases")
    other_id = uuid4()
    table = environment.reader.tables["cases"]
    with case_database.begin() as connection:
        original = dict(
            connection.execute(select(table).where(table.c.case_id == environment.case_id))
            .mappings()
            .one()
        )
        connection.execute(
            table.insert().values(
                **{
                    **original,
                    "case_id": other_id,
                    "business_key": str(other_id),
                    "business_state": {**original["business_state"], "object_id": str(other_id)},
                }
            )
        )
    record = environment.identity.identity
    environment.identity.identity = record.model_copy(
        update={
            "policy_version": str(int(record.policy_version) + 1),
            "grants": (
                *record.grants,
                record.grants[0].model_copy(update={"grant_id": uuid4(), "resource_id": other_id}),
            ),
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    client = environment.client
    callback = start_browser_login(environment.identity, client)
    assert (
        client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
        == 303
    )
    assert client.get("/api/v1/cases").status_code == 403
    current = client.get("/api/v1/session").json()
    membership = current["memberships"][0]
    scope = {
        "environment_id": str(environment.identity.identity.environment_id),
        "organization_id": membership["organization_id"],
        "membership_id": membership["membership_id"],
        "position_id": membership["position_id"],
        "purpose": "SIMULATED-FR30",
        "policy_version": current["policy_version"],
        "expected_scope_version": None,
    }
    response = client.post(
        "/api/v1/session/scope",
        json=scope,
        headers={
            "Origin": str(environment.identity.settings.web_origin).rstrip("/"),
            "X-CSRF-Token": client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-list-scope",
        },
    )
    assert response.status_code == 200, response.text
    response = client.get("/api/v1/cases")
    assert response.status_code == 200, response.text
    assert {item["case_id"] for item in response.json()["items"]} == {
        str(environment.case_id),
        str(other_id),
    }
    first = client.get("/api/v1/cases?limit=1")
    assert first.status_code == 200 and first.json()["next_cursor"]
    selected = client.get("/api/v1/session").json()["current_scope"]
    response = client.post(
        "/api/v1/session/scope",
        json={**scope, "expected_scope_version": selected["scope_version"]},
        headers={
            "Origin": str(environment.identity.settings.web_origin).rstrip("/"),
            "X-CSRF-Token": client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-list-scope-version",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["current_scope"]["scope_version"] != selected["scope_version"]
    with pytest.raises(PermissionError):
        client.get("/api/v1/cases", params={"limit": 1, "cursor": first.json()["next_cursor"]})
