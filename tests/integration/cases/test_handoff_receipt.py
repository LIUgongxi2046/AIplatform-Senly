from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from httpx2 import Response
from psycopg.errors import InsufficientPrivilege
from senly.cases.handoff_receipts import HandoffReceipts, install_handoff_receipts
from senly.cases.handoffs import CaseHandoffs
from senly.governance.audit import AuditStore
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.integration.cases.test_case_migration import case_database
from tests.integration.cases.test_case_reader import CaseReadEnvironment, case_read_environment
from tests.security.test_request_identity import start_browser_login

__all__ = ["case_database", "case_read_environment"]


@pytest.fixture
def receipt_environment(
    case_read_environment: CaseReadEnvironment,
) -> Iterator[CaseReadEnvironment]:
    environment = case_read_environment
    record = environment.identity.identity
    environment.identity.identity = record.model_copy(
        update={
            "grants": (
                *record.grants,
                record.grants[0].model_copy(
                    update={
                        "grant_id": uuid4(),
                        "resource_id": environment.handoff_id,
                        "action": "handoff.accept",
                    }
                ),
            ),
            "policy_version": "4",
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    reader = environment.reader
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=record.environment_id,
        organization_id=record.memberships[0].organization_id,
        retention_policy_id=uuid4(),
        source_ref="urn:senly:simulation:FR30:audit-retention:1",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
    )
    service = CaseHandoffs(
        reader, AuditStore(reader.schemas), SimulatedRetentionPolicySource((policy,))
    )

    def authorize(
        request: Request,
        resource_id: UUID,
        action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        authenticated = reader.authority.authenticate(request, credentials)
        context = reader.authority.authorize(
            authenticated,
            AccessRequest(
                environment_id=record.environment_id,
                organization_id=record.memberships[0].organization_id,
                resource_id=resource_id,
                action=action,
                purpose="SIMULATED-FR30",
            ),
        )
        return authenticated, context

    install_handoff_receipts(
        cast(FastAPI, environment.client.app), HandoffReceipts(service), authorize
    )
    yield environment


def accept(
    environment: CaseReadEnvironment, *, version: str = '"1"', key: str = "receipt"
) -> Response:
    return environment.client.post(
        f"/api/v1/handoffs/{environment.handoff_id}/accept",
        headers={
            **environment.headers(),
            "Idempotency-Key": "SIMULATED-handoff-" + key,
            "If-Match": version,
        },
        json={
            "reason": "SIMULATED本人确认接收跨岗交接",
            "result_refs": ["urn:senly:simulation:FR30:handoff-receipt-input:1"],
        },
    )


def test_receiver_accepts_handoff_and_original_receipt_is_readable(
    receipt_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = receipt_environment
    response = accept(environment)
    assert response.status_code == 200, response.text
    received = response.json()
    assert received["handoff_id"] == str(environment.handoff_id)
    assert received["status"] == "Accepted"
    assert received["version"] == "2" and response.headers["ETag"] == '"2"'
    assert received["decision_ref"] is not None
    read = environment.client.get(
        f"/api/v1/handoffs/{environment.handoff_id}", headers=environment.headers()
    )
    assert read.status_code == 200 and read.json() == received
    repeated = accept(environment)
    assert repeated.status_code == 200 and repeated.json() == received
    with case_database.connect() as connection:
        assert connection.scalar(
            text(
                "SELECT count(*) FROM cases.business_event "
                "WHERE handoff_id=:handoff AND event_type='acceptHandoff'"
            ),
            {"handoff": environment.handoff_id},
        ) == 1
        row = (
            connection.execute(
                text(
                    "SELECT h.decision_ref,a.event_type,a.actor_id,r.payload "
                    "FROM cases.handoff h JOIN governance.audit_event a "
                    "ON (a.environment_id,a.organization_id,a.event_id)="
                    "(h.environment_id,h.organization_id,h.decision_ref) "
                    "JOIN cases.resource_revision r "
                    "ON (r.environment_id,r.organization_id,r.resource_id,r.version)="
                    "(h.environment_id,h.organization_id,h.handoff_id,h.version) "
                    "WHERE h.handoff_id=:handoff AND r.resource_kind='handoff'"
                ),
                {"handoff": environment.handoff_id},
            )
            .mappings()
            .one()
        )
        assert row["event_type"] == "acceptHandoff"
        assert row["actor_id"] == environment.identity.identity.principal.principal_id
        assert row["payload"]["acceptance"]["reason"] == "SIMULATED本人确认接收跨岗交接"
        assert row["payload"]["acceptance"]["result_refs"] == [
            "urn:senly:simulation:FR30:handoff-receipt-input:1"
        ]
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE resource_id=:handoff"),
                {"handoff": environment.handoff_id},
            )
            == 1
        )
        parent = connection.execute(
            text("SELECT status,business_state FROM cases.business_case WHERE case_id=:case"),
            {"case": environment.case_id},
        ).one()
        assert parent.status == "AwaitingReceipt"
        assert parent.business_state["state"] == "AwaitingReceipt"


@pytest.mark.parametrize("change", ["version", "receiver", "purpose", "terminal", "revoked"])
def test_handoff_receipt_rejects_invalid_current_conditions_without_writes(
    receipt_environment: CaseReadEnvironment, case_database: Engine, change: str
) -> None:
    environment = receipt_environment
    expected = 409
    version = '"1"'
    if change == "version":
        version = '"2"'
    elif change == "receiver":
        original = environment.identity.identity
        second = original.principal.model_copy(update={"principal_id": uuid4()})
        environment.identity.store.put_identity(
            original.model_copy(
                update={
                    "principal": second,
                    "subject": "SIMULATED-other-receiver-" + uuid4().hex,
                    "grants": (),
                }
            )
        )
        with case_database.begin() as connection:
            connection.execute(
                text("UPDATE cases.handoff SET receiver_id=:receiver WHERE handoff_id=:handoff"),
                {"receiver": second.principal_id, "handoff": environment.handoff_id},
            )
        expected = 403
    elif change == "purpose":
        with case_database.begin() as connection:
            connection.execute(
                text("UPDATE cases.business_case SET purpose=:purpose WHERE case_id=:case"),
                {"purpose": "SIMULATED-another-purpose", "case": environment.case_id},
            )
        expected = 404
    elif change == "terminal":
        with case_database.begin() as connection:
            connection.execute(
                text("UPDATE cases.business_case SET status='Cancelled' WHERE case_id=:case"),
                {"case": environment.case_id},
            )
    else:
        current = environment.identity.identity
        environment.identity.identity = current.model_copy(
            update={"grants": (), "policy_version": "5"}
        )
        environment.identity.store.put_identity(environment.identity.identity)
        expected = 403
    response = accept(environment, version=version)
    assert response.status_code == expected, response.text
    with case_database.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT version FROM cases.handoff WHERE handoff_id=:handoff"),
                {"handoff": environment.handoff_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE resource_id=:handoff"),
                {"handoff": environment.handoff_id},
            )
            == 0
        )


def test_receipt_requires_version_and_conflicts_on_changed_original_request(
    receipt_environment: CaseReadEnvironment,
) -> None:
    environment = receipt_environment
    path = f"/api/v1/handoffs/{environment.handoff_id}/accept"
    document: dict[str, object] = {"reason": "SIMULATED本人接收", "result_refs": []}
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-handoff-receipt-version"}
    assert environment.client.post(path, json=document, headers=headers).status_code == 428
    headers["If-Match"] = '"1"'
    assert environment.client.post(path, json=document, headers=headers).status_code == 200
    changed = environment.client.post(
        path, json={**document, "reason": "SIMULATED不同接收理由"}, headers=headers
    )
    assert changed.status_code == 409
    headers["If-Match"] = '"2"'
    assert environment.client.post(path, json=document, headers=headers).status_code == 409
    headers["Idempotency-Key"] = "SIMULATED-second-handoff-receipt"
    assert environment.client.post(path, json=document, headers=headers).status_code == 409


def test_concurrent_receipts_share_one_original_decision(
    receipt_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = receipt_environment
    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(accept, environment) for _ in range(2)]
        first, second = [request.result() for request in requests]
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    with case_database.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM governance.audit_event WHERE resource_id=:handoff"),
                {"handoff": environment.handoff_id},
            )
            == 1
        )


def test_receipt_audit_failure_aborts_state_revision_and_command(
    receipt_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = receipt_environment
    with case_database.begin() as connection:
        connection.exec_driver_sql("REVOKE INSERT ON governance.audit_event FROM senly_fr30_cases")
    try:
        with pytest.raises(DBAPIError) as denied:
            accept(environment)
        assert isinstance(denied.value.orig, InsufficientPrivilege)
        with case_database.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT version,decision_ref,status FROM cases.handoff WHERE handoff_id=:id"
                ),
                {"id": environment.handoff_id},
            ).one()
            assert row.version == 1 and row.decision_ref is None
            assert row.status == "AwaitingReceipt"
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM cases.command WHERE resource_id=:id"),
                    {"id": environment.handoff_id},
                )
                == 0
            )
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM cases.resource_revision WHERE resource_id=:id"),
                    {"id": environment.handoff_id},
                )
                == 0
            )
    finally:
        with case_database.begin() as connection:
            connection.exec_driver_sql("GRANT INSERT ON governance.audit_event TO senly_fr30_cases")


def test_browser_receipt_requires_original_login_and_csrf(
    receipt_environment: CaseReadEnvironment,
) -> None:
    environment = receipt_environment
    client = environment.client
    path = f"/api/v1/handoffs/{environment.handoff_id}/accept"
    headers = {"Idempotency-Key": "SIMULATED-browser-handoff-receipt", "If-Match": '"1"'}
    document: dict[str, object] = {"reason": "SIMULATED本人浏览器接收", "result_refs": []}
    assert client.post(path, json=document, headers=headers).status_code == 401
    callback = start_browser_login(environment.identity, client)
    assert (
        client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
        == 303
    )
    assert client.post(path, json=document, headers=headers).status_code == 403
    protected = {
        **headers,
        "Origin": str(environment.identity.settings.web_origin).rstrip("/"),
        "X-CSRF-Token": client.cookies["senly_csrf"],
    }
    response = client.post(path, json=document, headers=protected)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "Accepted"
    repeated = client.post(path, json=document, headers=protected)
    assert repeated.status_code == 200 and repeated.json() == response.json()
