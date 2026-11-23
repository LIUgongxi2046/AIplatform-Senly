import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb


@pytest.mark.integration
def test_notification_export_uses_scoped_persistent_records() -> None:
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        assert connection.execute(
            "SELECT to_regclass('personal.notification_export') IS NOT NULL, "
            "to_regclass('personal.notification_export_item') IS NOT NULL"
        ).fetchone() == (True, True)
        relations = connection.execute("""
            SELECT relname, relrowsecurity, relforcerowsecurity
            FROM pg_class
            WHERE oid IN ('personal.notification_export'::regclass,
                          'personal.notification_export_item'::regclass)
            ORDER BY relname
        """).fetchall()
        assert relations == [("notification_export", True, True),
                             ("notification_export_item", True, True)]
        foreign_keys = connection.execute("""
            SELECT conname, pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE contype = 'f' AND conrelid IN ('personal.notification_export'::regclass,
                                                 'personal.notification_export_item'::regclass)
        """).fetchall()
        assert dict(foreign_keys) == {
            "notification_export_session_fk":
                "FOREIGN KEY (environment_id, session_digest, principal_id) "
                "REFERENCES identity.session(environment_id, session_digest, principal_id)",
            "notification_export_job_fk":
                "FOREIGN KEY (environment_id, organization_id, run_id, step_id, job_id) "
                "REFERENCES runtime.job(environment_id, organization_id, run_id, step_id, job_id)",
            "notification_export_result_fk":
                "FOREIGN KEY (environment_id, organization_id, run_id, result_ref) "
                "REFERENCES runtime.result(environment_id, organization_id, run_id, result_ref)",
            "notification_export_item_parent_fk":
                "FOREIGN KEY (environment_id, organization_id, export_id, receiver_id) "
                "REFERENCES personal.notification_export(environment_id, organization_id, "
                "export_id, principal_id)",
            "notification_export_item_message_fk":
                "FOREIGN KEY (environment_id, organization_id, notification_id, receiver_id) "
                "REFERENCES personal.notification_message(environment_id, organization_id, "
                "notification_id, receiver_id)",
        }
        privileges = connection.execute("""
            SELECT
                has_table_privilege('senly_personal_notification',
                                    'personal.notification_export_item', 'INSERT'),
                has_table_privilege('senly_personal_notification',
                                    'personal.notification_export_item', 'UPDATE,DELETE'),
                has_column_privilege('senly_personal_notification',
                                     'personal.notification_export', 'state', 'UPDATE'),
                has_column_privilege('senly_personal_notification',
                                     'personal.notification_export', 'session_scope', 'UPDATE')
        """).fetchone()
        assert privileges == (True, False, True, False)
        triggers = connection.execute("""
            SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN (
                'personal.notification_export'::regclass,
                'personal.notification_export_item'::regclass
            ) ORDER BY tgname
        """).fetchall()
        assert triggers == [("notification_export_guard",), ("notification_export_item_guard",)]


@pytest.mark.integration
def test_notification_export_keeps_original_job_and_snapshot() -> None:
    environment, organization, employee, run, step, job, export_id, scope = (
        uuid4() for _ in range(8)
    )
    session = uuid4().hex + uuid4().hex
    digest = "a" * 64
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        connection.execute("""
            INSERT INTO identity.principal
                (environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,
                 authentication_version,tokens_valid_after,allowed_client_ids,policy_version,
                 delegations)
            VALUES (%s,%s,'SIMULATED',%s,'EMPLOYEE','SIMULATED','ACTIVE',true,
                    1,now(),ARRAY['SIMULATED'],1,'[]')
        """, (environment, employee, str(employee)))
        connection.execute("""
            INSERT INTO identity.session
                (environment_id,session_digest,csrf_digest,principal_id,issuer,subject,client_id,
                 authentication_version,created_at,expires_at)
            VALUES (%s,%s,%s,%s,'SIMULATED',%s,'SIMULATED',1,now(),now()+interval '1 hour')
        """, (environment, session, digest, employee, str(employee)))
        connection.execute("""
            INSERT INTO runtime.run
                (environment_id,organization_id,run_id,initiator_id,executor_id,application_id,
                 manifest_id,client_key,request_hash,status,deadline_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'SIMULATED-l04',%s,'Created',now()+interval '1 hour')
        """, (environment, organization, run, employee, employee, uuid4(), uuid4(), digest))
        connection.execute("""
            INSERT INTO runtime.step
                (environment_id,organization_id,run_id,step_id,node_key,activation_no,status)
            VALUES (%s,%s,%s,%s,'notification-export',0,'Ready')
        """, (environment, organization, run, step))
        connection.execute("""
            INSERT INTO runtime.job
                (environment_id,organization_id,run_id,step_id,job_id,queue,available_at,status)
            VALUES (%s,%s,%s,%s,%s,'notification-export',now(),'Ready')
        """, (environment, organization, run, step, job))
        connection.execute("SET LOCAL ROLE senly_personal_notification")
        connection.execute("""
            SELECT set_config('senly.environment_id',%s,true),
                   set_config('senly.organization_id',%s,true)
        """, (str(environment), str(organization)))
        insert_export = """
            INSERT INTO personal.notification_export
                (environment_id,organization_id,export_id,snapshot_id,run_id,step_id,job_id,
                 principal_id,scope_id,session_digest,scope_version,policy_version,request_key,
                 request_hash,authority_hash,purpose,as_of,created_at,filters,session_scope,
                 authenticated_identity,execution_context,item_count,state)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,1,'SIMULATED-l04-request',%s,%s,
                    'SIMULATED',now(),now(),%s,%s,%s,%s,0,'Pending')
        """
        snapshot = {"scope_id": str(scope), "scope_version": "1"}
        request = (
            environment, organization, export_id, uuid4(), run, step, job, employee, scope,
            session, digest, digest, Jsonb({}), Jsonb(snapshot),
            Jsonb({"transport": "SESSION", "principal_id": str(employee)}),
            Jsonb({"executor_id": str(employee)}),
        )
        wrong_job = (*request[:6], uuid4(), *request[7:])
        with pytest.raises(psycopg.errors.ForeignKeyViolation), connection.transaction():
            connection.execute(insert_export, wrong_job)
        connection.execute(insert_export, request)
        duplicate = (*request[:2], uuid4(), uuid4(), *request[4:])
        with pytest.raises(psycopg.errors.UniqueViolation), connection.transaction():
            connection.execute(insert_export, duplicate)

        connection.execute("UPDATE personal.notification_export SET sealed=true WHERE export_id=%s",
                           (export_id,))
        with pytest.raises(psycopg.errors.RaiseException), connection.transaction():
            connection.execute("UPDATE personal.notification_export SET sealed=false "
                               "WHERE export_id=%s", (export_id,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege), connection.transaction():
            connection.execute("UPDATE personal.notification_export SET session_scope='{}' "
                               "WHERE export_id=%s", (export_id,))
        with pytest.raises(psycopg.errors.ForeignKeyViolation), connection.transaction():
            connection.execute("""
                UPDATE personal.notification_export
                SET state='Ready', result_ref=%s, checksum=%s WHERE export_id=%s
            """, (uuid4(), digest, export_id))
        assert connection.execute("""
            SELECT run_id,job_id,scope_version,session_scope,state FROM personal.notification_export
            WHERE export_id=%s
        """, (export_id,)).fetchone() == (run, job, 1, snapshot, "Pending")
        connection.execute("SELECT set_config('senly.organization_id',%s,true)", (str(uuid4()),))
        assert connection.execute("SELECT export_id FROM personal.notification_export "
                                  "WHERE export_id=%s", (export_id,)).fetchone() is None
