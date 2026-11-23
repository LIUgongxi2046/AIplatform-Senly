from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from psycopg.errors import InsufficientPrivilege
from senly.cases.work_items import CaseWorkItems, install_work_item_creation
from senly.contracts.case_models import WorkItemCreateInput, WorkItemView
from senly.governance.audit import AuditStore
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.integration.cases.test_case_migration import case_database
from tests.integration.cases.test_case_reader import CaseReadEnvironment, case_read_environment
from tests.security.test_request_identity import start_browser_login

__all__ = ["case_database", "case_read_environment"]


@pytest.fixture
def work_environment(case_read_environment: CaseReadEnvironment) -> Iterator[CaseReadEnvironment]:
    environment = case_read_environment
    original = environment.identity.identity
    organization = original.memberships[0].organization_id
    environment.identity.identity = original.model_copy(
        update={
            "grants": (
                *original.grants,
                original.grants[0].model_copy(
                    update={
                        "grant_id": uuid4(),
                        "resource_id": organization,
                        "action": "work_item.create",
                    }
                ),
            ),
            "policy_version": "3",
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    reader = environment.reader
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=original.environment_id,
        organization_id=organization,
        retention_policy_id=uuid4(),
        source_ref="urn:senly:simulation:FR30:audit-retention:1",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
    )
    service = CaseWorkItems(
        reader, AuditStore(reader.schemas), SimulatedRetentionPolicySource((policy,))
    )

    def authorize(
        request: Request, credentials: HTTPAuthorizationCredentials | None
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        authenticated = reader.authority.authenticate(request, credentials)
        context = reader.authority.authorize(
            authenticated,
            AccessRequest(
                environment_id=original.environment_id,
                organization_id=organization,
                resource_id=organization,
                action="work_item.create",
                purpose="SIMULATED-FR30",
            ),
        )
        return authenticated, context

    install_work_item_creation(cast(FastAPI, environment.client.app), service, authorize)
    yield environment


def body(environment: CaseReadEnvironment) -> dict[str, object]:
    return {
        "case_id": str(environment.case_id),
        "owner_id": str(environment.identity.identity.principal.principal_id),
        "title": "SIMULATED核查原业务记录",
        "required": True,
        "deadline_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    }


def test_create_work_item_records_original_response_revision_and_audit(
    work_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = work_environment
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-work-item-create"}
    document = body(environment)
    response = environment.client.post("/api/v1/work-items", json=document, headers=headers)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "AwaitingReceipt"
    assert created["case_id"] == str(environment.case_id)
    assert created["required"] is True
    assert response.headers["ETag"] == '"1"'
    repeated = environment.client.post("/api/v1/work-items", json=document, headers=headers)
    assert repeated.status_code == 201 and repeated.json() == created
    changed = environment.client.post(
        "/api/v1/work-items", json={**document, "title": "SIMULATED另一任务"}, headers=headers
    )
    assert changed.status_code == 409, changed.text
    with case_database.connect() as connection:
        key = {"resource": UUID(created["work_item_id"])}
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.work_item WHERE work_item_id=:resource"), key
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.resource_revision WHERE resource_id=:resource"),
                key,
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE resource_id=:resource"), key
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM governance.audit_event WHERE resource_id=:resource"), key
            )
            == 1
        )
    record = environment.identity.identity
    environment.identity.identity = record.model_copy(
        update={
            "grants": (
                *record.grants,
                record.grants[0].model_copy(
                    update={
                        "grant_id": uuid4(),
                        "resource_id": UUID(created["work_item_id"]),
                        "action": "work_item.read",
                    }
                ),
            ),
            "policy_version": "4",
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    read = environment.client.get(
        "/api/v1/work-items/" + created["work_item_id"], headers=environment.headers()
    )
    assert read.status_code == 200 and read.json() == created


@pytest.mark.parametrize(
    "change", ["unknown-case", "unknown-owner", "terminal-case", "wrong-purpose", "revoked"]
)
def test_work_item_creation_rejects_invalid_current_business_state_without_writes(
    work_environment: CaseReadEnvironment, case_database: Engine, change: str
) -> None:
    environment = work_environment
    document = body(environment)
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-denied-work-item"}
    expected = 403
    if change == "unknown-case":
        document["case_id"] = str(uuid4())
        expected = 404
    elif change == "unknown-owner":
        document["owner_id"] = str(uuid4())
    elif change == "terminal-case":
        with case_database.begin() as connection:
            connection.execute(
                text("UPDATE cases.business_case SET status='Cancelled' WHERE case_id=:case"),
                {"case": environment.case_id},
            )
        expected = 409
    elif change == "wrong-purpose":
        with case_database.begin() as connection:
            connection.execute(
                text("UPDATE cases.business_case SET purpose=:purpose WHERE case_id=:case"),
                {"case": environment.case_id, "purpose": "SIMULATED-other-purpose"},
            )
        expected = 404
    else:
        original = environment.identity.identity
        environment.identity.identity = original.model_copy(
            update={"grants": (), "policy_version": "4"}
        )
        environment.identity.store.put_identity(environment.identity.identity)
    with case_database.connect() as connection:
        before = connection.scalar(text("SELECT count(*) FROM cases.work_item"))
    response = environment.client.post("/api/v1/work-items", json=document, headers=headers)
    assert response.status_code == expected, response.text
    with case_database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM cases.work_item")) == before
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE idempotency_key=:key"),
                {"key": headers["Idempotency-Key"]},
            )
            == 0
        )


def test_work_item_creation_requires_actual_authenticated_identity_after_route_authorization(
    work_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = work_environment
    reader = environment.reader
    original = CaseWorkItems.create

    def create_after_disable(
        service: CaseWorkItems,
        request: WorkItemCreateInput,
        key: str,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> WorkItemView:
        with reader.store.transaction() as connection:
            connection.execute(
                reader.store.external_identity.update()
                .where(
                    reader.store.external_identity.c.environment_id == context.environment_id,
                    reader.store.external_identity.c.issuer == authenticated.issuer,
                    reader.store.external_identity.c.external_subject == authenticated.subject,
                )
                .values(enabled=False)
            )
        return original(service, request, key, authenticated, context)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(CaseWorkItems, "create", create_after_disable)
        response = environment.client.post(
            "/api/v1/work-items",
            json=body(environment),
            headers={**environment.headers(), "Idempotency-Key": "SIMULATED-authenticated-revoke"},
        )
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "IDENTITY_DISABLED"
    with case_database.connect() as connection:
        assert (
            connection.execute(
                select(reader.tables["work-items"]).where(
                    reader.tables["work-items"].c.title == "SIMULATED核查原业务记录",
                    reader.tables["work-items"].c.case_id == environment.case_id,
                )
            ).first()
            is None
        )


def test_concurrent_identical_work_item_requests_share_one_persistent_result(
    work_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = work_environment
    document = body(environment)
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-concurrent-work-item"}

    def create() -> dict[str, object]:
        response = environment.client.post("/api/v1/work-items", json=document, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(create) for _ in range(2)]
        first, second = (request.result() for request in requests)
    assert first == second
    with case_database.connect() as connection:
        count = connection.scalar(
            text("SELECT count(*) FROM cases.command WHERE idempotency_key=:key"),
            {"key": headers["Idempotency-Key"]},
        )
        assert count == 1


def test_audit_write_failure_aborts_the_entire_work_item_transaction(
    work_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = work_environment
    with case_database.begin() as connection:
        connection.exec_driver_sql("REVOKE INSERT ON governance.audit_event FROM senly_fr30_cases")
    try:
        with pytest.raises(DBAPIError) as denied:
            environment.client.post(
                "/api/v1/work-items",
                json=body(environment),
                headers={**environment.headers(), "Idempotency-Key": "SIMULATED-audit-denied"},
            )
        assert isinstance(denied.value.orig, InsufficientPrivilege)
        with case_database.connect() as connection:
            count = connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE idempotency_key=:key"),
                {"key": "SIMULATED-audit-denied"},
            )
            assert count == 0
            saved = connection.execute(
                select(environment.reader.tables["work-items"]).where(
                    environment.reader.tables["work-items"].c.case_id == environment.case_id,
                    environment.reader.tables["work-items"].c.title == "SIMULATED核查原业务记录",
                )
            ).first()
            assert saved is None
    finally:
        with case_database.begin() as connection:
            connection.exec_driver_sql("GRANT INSERT ON governance.audit_event TO senly_fr30_cases")


def test_browser_work_item_creation_requires_current_login_origin_and_csrf(
    work_environment: CaseReadEnvironment,
) -> None:
    environment = work_environment
    client = environment.client
    document = body(environment)
    headers = {"Idempotency-Key": "SIMULATED-browser-work-item"}
    assert client.post("/api/v1/work-items", json=document, headers=headers).status_code == 401
    callback = start_browser_login(environment.identity, client)
    response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
    assert response.status_code == 303, response.text
    assert client.post("/api/v1/work-items", json=document, headers=headers).status_code == 403
    protected = {
        **headers,
        "Origin": str(environment.identity.settings.web_origin).rstrip("/"),
        "X-CSRF-Token": client.cookies["senly_csrf"],
    }
    response = client.post("/api/v1/work-items", json=document, headers=protected)
    assert response.status_code == 201, response.text
    repeated = client.post("/api/v1/work-items", json=document, headers=protected)
    assert repeated.status_code == 201 and repeated.json() == response.json()
