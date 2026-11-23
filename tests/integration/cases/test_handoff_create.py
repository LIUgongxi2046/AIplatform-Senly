from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from psycopg.errors import InsufficientPrivilege
from senly.cases.handoffs import CaseHandoffs, install_handoff_creation
from senly.contracts.case_models import HandoffCreateInput, HandoffView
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
def handoff_environment(
    case_read_environment: CaseReadEnvironment,
) -> Iterator[CaseReadEnvironment]:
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
                        "action": "handoff.create",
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
    service = CaseHandoffs(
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
                action="handoff.create",
                purpose="SIMULATED-FR30",
            ),
        )
        return authenticated, context

    install_handoff_creation(cast(FastAPI, environment.client.app), service, authorize)
    yield environment


def body(environment: CaseReadEnvironment) -> dict[str, object]:
    return {
        "case_id": str(environment.case_id),
        "receiver_id": str(environment.identity.identity.principal.principal_id),
        "receiver_role": "SIMULATED接收岗位",
        "scope_ref": str(uuid4()),
        "deadline_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "reason": "SIMULATED发起交接核验",
        "result_refs": ["urn:senly:simulation:handoff:1"],
    }


def test_create_handoff_records_original_response_revision_and_audit(
    handoff_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = handoff_environment
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-handoff-create"}
    document = body(environment)
    response = environment.client.post("/api/v1/handoffs", json=document, headers=headers)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "AwaitingReceipt"
    assert created["case_id"] == str(environment.case_id)
    assert created["sender_id"] == str(environment.identity.identity.principal.principal_id)
    assert created["receiver_role"] == "SIMULATED接收岗位"
    assert response.headers["ETag"] == '"1"'
    repeated = environment.client.post("/api/v1/handoffs", json=document, headers=headers)
    assert repeated.status_code == 201 and repeated.json() == created
    changed = environment.client.post(
        "/api/v1/handoffs", json={**document, "reason": "SIMULATED另一项交接"}, headers=headers
    )
    assert changed.status_code == 409, changed.text
    with case_database.connect() as connection:
        key = {"resource": UUID(created["handoff_id"])}
        assert connection.scalar(
            text(
                "SELECT count(*) FROM cases.business_event "
                "WHERE handoff_id=:resource AND event_type='createHandoff'"
            ),
            key,
        ) == 1
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.handoff WHERE handoff_id=:resource"), key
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
                        "resource_id": UUID(created["handoff_id"]),
                        "action": "handoff.read",
                    }
                ),
            ),
            "policy_version": "4",
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    read = environment.client.get(
        "/api/v1/handoffs/" + created["handoff_id"], headers=environment.headers()
    )
    assert read.status_code == 200 and read.json() == created


@pytest.mark.parametrize(
    "change", ["unknown-case", "unknown-receiver", "terminal-case", "wrong-purpose", "revoked"]
)
def test_handoff_creation_rejects_invalid_current_business_state_without_writes(
    handoff_environment: CaseReadEnvironment, case_database: Engine, change: str
) -> None:
    environment = handoff_environment
    document = body(environment)
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-denied-handoff"}
    expected = 403
    if change == "unknown-case":
        document["case_id"] = str(uuid4())
        expected = 404
    elif change == "unknown-receiver":
        document["receiver_id"] = str(uuid4())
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
        before = connection.scalar(text("SELECT count(*) FROM cases.handoff"))
    response = environment.client.post("/api/v1/handoffs", json=document, headers=headers)
    assert response.status_code == expected, response.text
    with case_database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM cases.handoff")) == before
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE idempotency_key=:key"),
                {"key": headers["Idempotency-Key"]},
            )
            == 0
        )


def test_handoff_creation_requires_actual_authenticated_identity_after_route_authorization(
    handoff_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = handoff_environment
    reader = environment.reader
    original = CaseHandoffs.create

    def create_after_disable(
        service: CaseHandoffs,
        request: HandoffCreateInput,
        key: str,
        authenticated: AuthenticatedIdentity,
        context: TrustedExecutionContext,
    ) -> HandoffView:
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
        patch.setattr(CaseHandoffs, "create", create_after_disable)
        response = environment.client.post(
            "/api/v1/handoffs",
            json=body(environment),
            headers={**environment.headers(), "Idempotency-Key": "SIMULATED-authenticated-revoke"},
        )
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "IDENTITY_DISABLED"
    with case_database.connect() as connection:
        assert (
            connection.execute(
                select(reader.tables["handoffs"]).where(
                    reader.tables["handoffs"].c.case_id == environment.case_id,
                    reader.tables["handoffs"].c.reason == "SIMULATED发起交接核验",
                )
            ).first()
            is None
        )


def test_concurrent_identical_handoff_requests_share_one_persistent_result(
    handoff_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = handoff_environment
    document = body(environment)
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-concurrent-handoff"}

    def create() -> dict[str, object]:
        response = environment.client.post("/api/v1/handoffs", json=document, headers=headers)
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


def test_audit_write_failure_aborts_the_entire_handoff_transaction(
    handoff_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = handoff_environment
    with case_database.begin() as connection:
        connection.exec_driver_sql("REVOKE INSERT ON governance.audit_event FROM senly_fr30_cases")
    try:
        with pytest.raises(DBAPIError) as denied:
            environment.client.post(
                "/api/v1/handoffs",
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
                select(environment.reader.tables["handoffs"]).where(
                    environment.reader.tables["handoffs"].c.case_id == environment.case_id,
                    environment.reader.tables["handoffs"].c.reason == "SIMULATED发起交接核验",
                )
            ).first()
            assert saved is None
    finally:
        with case_database.begin() as connection:
            connection.exec_driver_sql("GRANT INSERT ON governance.audit_event TO senly_fr30_cases")


def test_browser_handoff_creation_requires_current_login_origin_and_csrf(
    handoff_environment: CaseReadEnvironment,
) -> None:
    environment = handoff_environment
    client = environment.client
    document = body(environment)
    headers = {"Idempotency-Key": "SIMULATED-browser-handoff"}
    assert client.post("/api/v1/handoffs", json=document, headers=headers).status_code == 401
    callback = start_browser_login(environment.identity, client)
    response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
    assert response.status_code == 303, response.text
    assert client.post("/api/v1/handoffs", json=document, headers=headers).status_code == 403
    protected = {
        **headers,
        "Origin": str(environment.identity.settings.web_origin).rstrip("/"),
        "X-CSRF-Token": client.cookies["senly_csrf"],
    }
    response = client.post("/api/v1/handoffs", json=document, headers=protected)
    assert response.status_code == 201, response.text
    repeated = client.post("/api/v1/handoffs", json=document, headers=protected)
    assert repeated.status_code == 201 and repeated.json() == response.json()
