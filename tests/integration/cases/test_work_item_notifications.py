from uuid import UUID, uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.integration.cases.test_case_reader import CaseReadEnvironment, case_read_environment
from tests.integration.cases.test_work_item_create import body, case_database, work_environment
from tests.integration.cases.test_work_item_receipt import accept, receipt_environment
from tests.integration.cases.test_work_item_return import return_environment, return_item

__all__ = [
    "case_database",
    "case_read_environment",
    "work_environment",
    "receipt_environment",
    "return_environment",
]


def read_notification(
    database: Engine, environment: CaseReadEnvironment, item_id: UUID, event_type: str
) -> None:
    with database.connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT e.event_type,e.source_ref,e.source_event_key,e.case_version,"
                    "e.evidence_refs,n.recipient_id,n.purpose,n.status,n.delivery_run_id,"
                    "n.delivery_ref,n.receipt_ref FROM cases.business_event e "
                    "JOIN cases.notification_outbox n USING"
                    "(environment_id,organization_id,event_id) "
                    "WHERE e.environment_id=:environment AND e.organization_id=:organization "
                    "AND e.case_id=:case AND e.event_type=:event"
                ),
                {
                    "environment": environment.identity.identity.environment_id,
                    "organization": environment.identity.identity.memberships[0].organization_id,
                    "case": environment.case_id,
                    "event": event_type,
                },
            )
            .mappings()
            .all()
        )
    assert len(rows) == 1
    row = rows[0]
    assert row["event_type"] == event_type
    assert str(item_id) in row["source_ref"] and str(item_id) in row["source_event_key"]
    assert row["case_version"] == 1 and row["evidence_refs"]
    assert row["recipient_id"] == environment.identity.identity.principal.principal_id
    assert row["purpose"] == "SIMULATED-FR30" and row["status"] == "Pending"
    assert row["delivery_run_id"] is None
    assert row["delivery_ref"] is None and row["receipt_ref"] is None


def test_create_records_one_pending_notification_with_original_command(
    work_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = work_environment
    headers = {**environment.headers(), "Idempotency-Key": "SIMULATED-create-notification"}
    document = body(environment)
    response = environment.client.post("/api/v1/work-items", json=document, headers=headers)
    assert response.status_code == 201, response.text
    repeated = environment.client.post("/api/v1/work-items", json=document, headers=headers)
    assert repeated.status_code == 201 and repeated.json() == response.json()
    read_notification(
        case_database, environment, UUID(response.json()["work_item_id"]), "createWorkItem"
    )


def test_accept_records_one_pending_notification_without_claiming_delivery(
    receipt_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = receipt_environment
    response = accept(environment)
    assert response.status_code == 200, response.text
    repeated = accept(environment)
    assert repeated.status_code == 200 and repeated.json() == response.json()
    read_notification(case_database, environment, environment.item_id, "acceptWorkItem")


def test_return_records_one_pending_notification_without_changing_responsibility(
    return_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = return_environment
    response = return_item(environment)
    assert response.status_code == 200, response.text
    repeated = return_item(environment)
    assert repeated.status_code == 200 and repeated.json() == response.json()
    read_notification(case_database, environment, environment.item_id, "returnWorkItem")


def test_notification_recipients_include_current_case_owner_once(
    receipt_environment: CaseReadEnvironment, case_database: Engine
) -> None:
    environment = receipt_environment
    original = environment.identity.identity
    other = original.principal.model_copy(update={"principal_id": uuid4()})
    environment.identity.store.put_identity(
        original.model_copy(
            update={
                "principal": other,
                "subject": "SIMULATED-case-notification-owner-" + uuid4().hex,
                "grants": (),
            }
        )
    )
    with case_database.begin() as connection:
        connection.execute(
            text("UPDATE cases.business_case SET owner_id=:owner WHERE case_id=:case"),
            {"owner": other.principal_id, "case": environment.case_id},
        )
    response = accept(environment)
    assert response.status_code == 200, response.text
    with case_database.connect() as connection:
        recipients = connection.scalars(
            text("SELECT recipient_id FROM cases.notification_outbox WHERE case_id=:case"),
            {"case": environment.case_id},
        ).all()
        events = connection.scalar(
            text("SELECT count(*) FROM cases.business_event WHERE case_id=:case"),
            {"case": environment.case_id},
        )
    assert len(recipients) == 2
    assert set(recipients) == {original.principal.principal_id, other.principal_id}
    assert events == 1


def counts(database: Engine, environment: CaseReadEnvironment) -> dict[str, int]:
    tables = (
        "cases.work_item",
        "cases.resource_revision",
        "cases.command",
        "cases.business_event",
        "cases.notification_outbox",
        "governance.audit_event",
    )
    with database.connect() as connection:
        return {
            name: int(
                connection.scalar(
                    text("SELECT count(*) FROM " + name + " WHERE environment_id=:environment"),
                    {"environment": environment.identity.identity.environment_id},
                )
            )
            for name in tables
        }


@pytest.mark.parametrize("table", ["business_event", "notification_outbox"])
def test_notification_storage_failure_aborts_original_business_transaction(
    work_environment: CaseReadEnvironment, case_database: Engine, table: str
) -> None:
    environment = work_environment
    before = counts(case_database, environment)
    with case_database.begin() as connection:
        connection.exec_driver_sql("REVOKE INSERT ON cases." + table + " FROM senly_fr30_cases")
    try:
        with pytest.raises(DBAPIError) as denied:
            environment.client.post(
                "/api/v1/work-items",
                json=body(environment),
                headers={
                    **environment.headers(),
                    "Idempotency-Key": "SIMULATED-notification-storage-" + table,
                },
            )
        assert isinstance(denied.value.orig, InsufficientPrivilege)
        assert counts(case_database, environment) == before
    finally:
        with case_database.begin() as connection:
            connection.exec_driver_sql("GRANT INSERT ON cases." + table + " TO senly_fr30_cases")
