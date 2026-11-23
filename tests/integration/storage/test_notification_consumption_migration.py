import os
import uuid

import psycopg
import pytest
from psycopg import sql


def test_notification_consumption_job_scope_and_identity() -> None:
    environment, organization, run, step, job, event, receiver, source = (
        str(uuid.uuid4()) for _ in range(8)
    )
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO runtime.run "
                "(environment_id,organization_id,run_id,initiator_id,executor_id,application_id,"
                "manifest_id,client_key,request_hash,status,deadline_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,'key',%s,'Created',now()+interval '1 day')",
                (environment, organization, run, receiver, receiver, str(uuid.uuid4()),
                 str(uuid.uuid4()), "a" * 64),
            )
            cursor.execute(
                "INSERT INTO runtime.step "
                "(environment_id,organization_id,run_id,step_id,node_key,activation_no,status) "
                "VALUES (%s,%s,%s,%s,'notify',0,'Ready')", (environment, organization, run, step),
            )
            cursor.execute(
                "INSERT INTO runtime.job "
                "(environment_id,organization_id,run_id,step_id,job_id,queue,available_at,status) "
                "VALUES (%s,%s,%s,%s,%s,'notify',now(),'Ready')",
                (environment, organization, run, step, job),
            )
            statement = (
                "INSERT INTO personal.notification_consumption "
                "(environment_id,organization_id,event_id,receiver_id,source_resource_id,run_id,"
                "step_id,job_id,source_kind,source_version,state,created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'CASE',1,'QUEUED',now(),now())"
            )
            values = (environment, organization, event, receiver, source, run, step, job)
            cursor.execute(statement, values)
            cursor.execute("SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.UniqueViolation):
                cursor.execute(statement, values)
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(statement, (
                    environment, organization, str(uuid.uuid4()), receiver, source, run,
                    str(uuid.uuid4()), job,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_consumption SET job_id=%s", (uuid.uuid4(),)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.CheckViolation):
                cursor.execute("UPDATE personal.notification_consumption SET state='FAILED'")
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            cursor.execute("UPDATE personal.notification_consumption SET state='UNKNOWN'")
            cursor.execute("SAVEPOINT unknown_state")
            for state in ("QUEUED", "RUNNING"):
                with pytest.raises(psycopg.errors.RaiseException):
                    cursor.execute(
                        "UPDATE personal.notification_consumption SET state=%s", (state,)
                    )
                cursor.execute("ROLLBACK TO SAVEPOINT unknown_state")
            cursor.execute("UPDATE personal.notification_consumption SET state='SUCCEEDED'")
        connection.rollback()


def test_notification_consumption_scope() -> None:
    environment, organization = str(uuid.uuid4()), str(uuid.uuid4())
    role = f"simulated_c03_consumer_{uuid.uuid4().hex[:8]}"
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(dsn, autocommit=True) as administrator:
        administrator.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(sql.Identifier(role))
        )
        administrator.execute(sql.SQL("GRANT USAGE ON SCHEMA personal TO {}").format(
            sql.Identifier(role)
        ))
        administrator.execute(sql.SQL(
            "GRANT SELECT, INSERT ON personal.notification_consumption TO {}"
        ).format(sql.Identifier(role)))
    with psycopg.connect(dsn, user=role) as connection:
        connection.execute(
            "SELECT set_config('senly.environment_id',%s,true), "
            "set_config('senly.organization_id',%s,true)", (environment, organization),
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "INSERT INTO personal.notification_consumption "
                "(environment_id,organization_id,event_id,receiver_id,source_resource_id,run_id,"
                "step_id,job_id,source_kind,source_version,state,created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'CASE',1,'QUEUED',now(),now())",
                (environment, str(uuid.uuid4()), *(uuid.uuid4() for _ in range(6))),
            )
        connection.rollback()
