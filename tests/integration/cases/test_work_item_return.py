from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from httpx2 import Response
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.integration.cases.test_case_reader import CaseReadEnvironment, case_read_environment
from tests.integration.cases.test_work_item_create import case_database, work_environment
from tests.integration.cases.test_work_item_receipt import accept, receipt_environment
from tests.security.test_request_identity import start_browser_login

__all__ = ["case_database", "case_read_environment", "work_environment", "receipt_environment"]


@pytest.fixture
def return_environment(receipt_environment: CaseReadEnvironment) -> Iterator[CaseReadEnvironment]:
    environment = receipt_environment
    original = environment.identity.identity
    environment.identity.identity = original.model_copy(
        update={
            "grants": (
                *original.grants,
                original.grants[0].model_copy(
                    update={
                        "grant_id": uuid4(),
                        "resource_id": environment.item_id,
                        "action": "work_item.return",
                    }
                ),
            ),
            "policy_version": "5",
        }
    )
    environment.identity.store.put_identity(environment.identity.identity)
    yield environment


def return_item(environment: CaseReadEnvironment, *, key: str = "return-current") -> Response:
    return environment.client.post(
        f"/api/v1/work-items/{environment.item_id}/return",
        json={"reason": "SIMULATED补充原来源字段，当前本人按原期限继续负责", "result_refs": []},
        headers={
            **environment.headers(),
            "If-Match": '"1"',
            "Idempotency-Key": "SIMULATED-" + key,
        },
    )


def test_owner_returns_original_version_and_retains_current_responsibility(
    return_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = return_environment
    path = f"/api/v1/work-items/{environment.item_id}"
    before = environment.client.get(path, headers=environment.headers())
    assert before.status_code == 200
    parent = environment.client.get(
        f"/api/v1/cases/{environment.case_id}", headers=environment.headers()
    )
    assert parent.status_code == 200
    document = {
        "reason": "SIMULATED补充当前版本对应的原业务编号，当前责任人按原期限继续处理",
        "result_refs": ["urn:senly:simulation:FR30:return-evidence:1"],
    }
    headers = {
        **environment.headers(),
        "If-Match": '"1"',
        "Idempotency-Key": "SIMULATED-return-original-work-item",
    }
    response = environment.client.post(path + "/return", json=document, headers=headers)
    assert response.status_code == 200, response.text
    returned = response.json()
    assert returned["status"] == "AwaitingAssignment"
    assert returned["owner_id"] == before.json()["owner_id"]
    assert returned["deadline_at"] == before.json()["deadline_at"]
    assert returned["version"] == "2" and response.headers["ETag"] == '"2"'
    assert returned["result_ref"] == before.json()["result_ref"]
    repeated = environment.client.post(path + "/return", json=document, headers=headers)
    assert repeated.status_code == 200 and repeated.json() == returned
    read = environment.client.get(path, headers=environment.headers())
    assert read.status_code == 200 and read.json() == returned
    current_parent = environment.client.get(
        f"/api/v1/cases/{environment.case_id}", headers=environment.headers()
    )
    assert current_parent.status_code == 200 and current_parent.json() == parent.json()
    with case_database.connect() as connection:
        record = (
            connection.execute(
                text(
                    "SELECT r.payload,a.event_type,a.actor_id FROM cases.resource_revision r "
                    "JOIN cases.work_item w ON w.environment_id=r.environment_id "
                    "AND w.organization_id=r.organization_id AND w.work_item_id=r.resource_id "
                    "JOIN governance.audit_event a ON a.environment_id=w.environment_id "
                    "AND a.organization_id=w.organization_id AND a.event_id=w.receipt_ref "
                    "WHERE r.resource_id=:item AND r.version=2 AND r.resource_kind='work_item'"
                ),
                {"item": environment.item_id},
            )
            .mappings()
            .one()
        )
        assert record["payload"]["return_request"] == document
        assert record["event_type"] == "returnWorkItem"
        assert record["actor_id"] == environment.identity.identity.principal.principal_id
        commands = connection.scalar(
            text("SELECT count(*) FROM cases.command WHERE resource_id=:item"),
            {"item": environment.item_id},
        )
        assert commands == 1


def test_accepted_work_item_can_be_returned_without_changing_original_result(
    return_environment: CaseReadEnvironment,
) -> None:
    environment = return_environment
    accepted = accept(environment)
    assert accepted.status_code == 200, accepted.text
    response = environment.client.post(
        f"/api/v1/work-items/{environment.item_id}/return",
        json={"reason": "SIMULATED补充原来源字段，当前本人继续负责", "result_refs": []},
        headers={
            **environment.headers(),
            "If-Match": '"2"',
            "Idempotency-Key": "SIMULATED-return-in-progress",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "AwaitingAssignment"
    assert response.json()["version"] == "3"
    assert response.json()["owner_id"] == accepted.json()["owner_id"]
    assert response.json()["result_ref"] == accepted.json()["result_ref"]


@pytest.mark.parametrize("change", ["version", "state", "purpose", "terminal", "revoked"])
def test_return_rejects_invalid_current_conditions_without_writes(
    return_environment: CaseReadEnvironment, case_database: Engine, change: str
) -> None:
    environment = return_environment
    expected = 409
    if change == "revoked":
        environment.identity.identity = environment.identity.identity.model_copy(
            update={"grants": (), "policy_version": "6"}
        )
        environment.identity.store.put_identity(environment.identity.identity)
        expected = 403
    else:
        statements = {
            "version": "UPDATE cases.work_item SET version=2 WHERE work_item_id=:item",
            "state": "UPDATE cases.work_item SET status='Cancelled' WHERE work_item_id=:item",
            "purpose": (
                "UPDATE cases.business_case SET purpose='SIMULATED-other' WHERE case_id=:case"
            ),
            "terminal": "UPDATE cases.business_case SET status='Cancelled' WHERE case_id=:case",
        }
        with case_database.begin() as connection:
            connection.execute(
                text(statements[change]),
                {"item": environment.item_id, "case": environment.case_id},
            )
        if change == "purpose":
            expected = 404
    response = return_item(environment)
    assert response.status_code == expected, response.text
    with case_database.connect() as connection:
        commands = connection.scalar(
            text("SELECT count(*) FROM cases.command WHERE resource_id=:item"),
            {"item": environment.item_id},
        )
        revisions = connection.scalar(
            text("SELECT count(*) FROM cases.resource_revision WHERE resource_id=:item"),
            {"item": environment.item_id},
        )
        assert commands == 0 and revisions == 0


def test_concurrent_return_requests_receive_one_original_decision(
    return_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = return_environment
    with ThreadPoolExecutor(max_workers=2) as executor:
        calls = [executor.submit(return_item, environment) for _ in range(2)]
        responses = [call.result() for call in calls]
    assert all(response.status_code == 200 for response in responses)
    assert responses[0].json() == responses[1].json()
    with case_database.connect() as connection:
        commands = connection.scalar(
            text("SELECT count(*) FROM cases.command WHERE resource_id=:item"),
            {"item": environment.item_id},
        )
        revisions = connection.scalar(
            text("SELECT count(*) FROM cases.resource_revision WHERE resource_id=:item"),
            {"item": environment.item_id},
        )
        assert commands == 1 and revisions == 1


def test_return_audit_failure_aborts_state_revision_and_command(
    return_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = return_environment
    with case_database.begin() as connection:
        connection.exec_driver_sql("REVOKE INSERT ON governance.audit_event FROM senly_fr30_cases")
    try:
        with pytest.raises(DBAPIError) as denied:
            return_item(environment)
        assert isinstance(denied.value.orig, InsufficientPrivilege)
        with case_database.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT version,status,receipt_ref FROM cases.work_item WHERE work_item_id=:id"
                ),
                {"id": environment.item_id},
            ).one()
            assert row.version == 1 and row.status == "AwaitingReceipt" and row.receipt_ref is None
            commands = connection.scalar(
                text("SELECT count(*) FROM cases.command WHERE resource_id=:item"),
                {"item": environment.item_id},
            )
            revisions = connection.scalar(
                text("SELECT count(*) FROM cases.resource_revision WHERE resource_id=:item"),
                {"item": environment.item_id},
            )
            assert commands == 0 and revisions == 0
    finally:
        with case_database.begin() as connection:
            connection.exec_driver_sql("GRANT INSERT ON governance.audit_event TO senly_fr30_cases")


def test_return_requires_current_owner_even_with_resource_permission(
    return_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = return_environment
    original = environment.identity.identity
    other = original.principal.model_copy(update={"principal_id": uuid4()})
    environment.identity.store.put_identity(
        original.model_copy(
            update={
                "principal": other,
                "subject": "SIMULATED-return-other-owner-" + uuid4().hex,
                "grants": (),
            }
        )
    )
    with case_database.begin() as connection:
        connection.execute(
            text("UPDATE cases.work_item SET owner_id=:owner WHERE work_item_id=:item"),
            {"owner": other.principal_id, "item": environment.item_id},
        )
    response = return_item(environment)
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "WORK_ITEM_RECEIVER_REQUIRED"
    with case_database.connect() as connection:
        current = connection.execute(
            text("SELECT owner_id,version,status FROM cases.work_item WHERE work_item_id=:item"),
            {"item": environment.item_id},
        ).one()
        assert current.owner_id == other.principal_id and current.version == 1
        assert current.status == "AwaitingReceipt"


def test_return_rejects_changed_original_request_and_new_request_after_return(
    return_environment: CaseReadEnvironment,
) -> None:
    environment = return_environment
    original = return_item(environment)
    assert original.status_code == 200, original.text
    path = f"/api/v1/work-items/{environment.item_id}/return"
    changed = environment.client.post(
        path,
        json={"reason": "SIMULATED不同的补充要求", "result_refs": []},
        headers={
            **environment.headers(),
            "If-Match": '"1"',
            "Idempotency-Key": "SIMULATED-return-current",
        },
    )
    assert changed.status_code == 409, changed.text
    assert changed.json()["code"] == "IDEMPOTENCY_CONFLICT"
    repeated_state = environment.client.post(
        path,
        json={"reason": "SIMULATED再次退回原任务", "result_refs": []},
        headers={
            **environment.headers(),
            "If-Match": '"2"',
            "Idempotency-Key": "SIMULATED-return-second-request",
        },
    )
    assert repeated_state.status_code == 409, repeated_state.text
    assert repeated_state.json()["code"] == "WORK_ITEM_STATE_CONFLICT"


def test_return_requires_original_version_and_valid_reason(
    return_environment: CaseReadEnvironment,
) -> None:
    environment = return_environment
    path = f"/api/v1/work-items/{environment.item_id}/return"
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-return-headers"}
    document: dict[str, object] = {"reason": "SIMULATED补充原业务来源", "result_refs": []}
    assert environment.client.post(path, json=document, headers=headers).status_code == 428
    headers["If-Match"] = "1"
    assert environment.client.post(path, json=document, headers=headers).status_code == 422
    headers["If-Match"] = '"1"'
    response = environment.client.post(
        path, json={"reason": "  ", "result_refs": []}, headers=headers
    )
    assert response.status_code == 422, response.text


def test_browser_return_requires_original_login_origin_and_csrf(
    return_environment: CaseReadEnvironment,
) -> None:
    environment = return_environment
    client = environment.client
    path = f"/api/v1/work-items/{environment.item_id}/return"
    headers = {"Idempotency-Key": "SIMULATED-browser-return", "If-Match": '"1"'}
    document: dict[str, object] = {"reason": "SIMULATED本人浏览器提出补充要求", "result_refs": []}
    assert client.post(path, json=document, headers=headers).status_code == 401
    callback = start_browser_login(environment.identity, client)
    response = client.get("/api/v1/auth/callback", params=callback, follow_redirects=False)
    assert response.status_code == 303
    assert client.post(path, json=document, headers=headers).status_code == 403
    protected = {
        **headers,
        "Origin": str(environment.identity.settings.web_origin).rstrip("/"),
        "X-CSRF-Token": client.cookies["senly_csrf"],
    }
    response = client.post(path, json=document, headers=protected)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "AwaitingAssignment"
    repeated = client.post(path, json=document, headers=protected)
    assert repeated.status_code == 200 and repeated.json() == response.json()
