import os
import uuid

import psycopg
import pytest
from psycopg import sql


def test_notification_scope_receipts_and_original_event() -> None:
    environment, organization, owner, settings, event, source, message, attempt = (
        str(uuid.uuid4()) for _ in range(8)
    )
    role = f"simulated_c03_notification_{uuid.uuid4().hex[:8]}"
    delivery_run, delivery_step, delivery_job = (str(uuid.uuid4()) for _ in range(3))
    session_digest = uuid.uuid4().hex + uuid.uuid4().hex
    scope_id, membership_id, position_id = (str(uuid.uuid4()) for _ in range(3))
    other_owner = str(uuid.uuid4())
    other_digest = uuid.uuid4().hex + uuid.uuid4().hex
    other_environment = str(uuid.uuid4())
    foreign_digest = uuid.uuid4().hex + uuid.uuid4().hex
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(dsn, autocommit=True) as administrator:
        administrator.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(sql.Identifier(role))
        )
        administrator.execute(sql.SQL("GRANT USAGE ON SCHEMA personal TO {}").format(
            sql.Identifier(role)
        ))
        administrator.execute(sql.SQL(
            "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA personal TO {}"
        ).format(sql.Identifier(role)))
        administrator.execute(sql.SQL("GRANT USAGE ON SCHEMA governance TO {}").format(
            sql.Identifier(role)
        ))
        administrator.execute(sql.SQL(
            "GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence, "
            "governance.audit_event TO {}"
        ).format(sql.Identifier(role)))
        administrator.execute(
            "INSERT INTO identity.principal "
            "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
            "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
            "delegations) "
            "VALUES (%s,%s,'issuer',%s,'EMPLOYEE','owner','ACTIVE',true,1,now(),ARRAY['client'],"
            "1,'[]')", (environment, owner, owner),
        )
        administrator.execute(
            "INSERT INTO identity.session "
            "(environment_id,session_digest,csrf_digest,principal_id,issuer,subject,client_id,"
            "authentication_version,created_at,expires_at,scope_version) "
            "VALUES (%s,%s,%s,%s,'issuer',%s,'client',1,now(),now()+interval '1 day',1)",
            (environment, session_digest, "a" * 64, owner, owner),
        )
        administrator.execute(
            "INSERT INTO identity.membership "
            "(environment_id,principal_id,organization_id,membership_id,position_id,valid_from) "
            "VALUES (%s,%s,%s,%s,%s,now())",
            (environment, owner, organization, membership_id, position_id),
        )
        administrator.execute(
            "INSERT INTO identity.session_scope "
            "(environment_id,session_digest,principal_id,scope_id,scope_version,organization_id,"
            "membership_id,position_id,purpose,policy_version,selected_at,expires_at) "
            "VALUES (%s,%s,%s,%s,1,%s,%s,%s,'purpose',1,now(),now()+interval '1 day')",
            (environment, session_digest, owner, scope_id, organization, membership_id,
             position_id),
        )
        administrator.execute(
            "INSERT INTO identity.principal "
            "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
            "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
            "delegations) VALUES (%s,%s,'issuer',%s,'EMPLOYEE','other','ACTIVE',true,1,now(),"
            "ARRAY['client'],1,'[]')", (environment, other_owner, other_owner),
        )
        administrator.execute(
            "INSERT INTO identity.session "
            "(environment_id,session_digest,csrf_digest,principal_id,issuer,subject,client_id,"
            "authentication_version,created_at,expires_at) "
            "VALUES (%s,%s,%s,%s,'issuer',%s,'client',1,now(),now()+interval '1 day')",
            (environment, other_digest, "a" * 64, other_owner, other_owner),
        )
        administrator.execute(
            "INSERT INTO identity.principal "
            "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
            "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
            "delegations) VALUES (%s,%s,'issuer',%s,'EMPLOYEE','owner','ACTIVE',true,1,now(),"
            "ARRAY['client'],1,'[]')", (other_environment, owner, owner),
        )
        administrator.execute(
            "INSERT INTO identity.session "
            "(environment_id,session_digest,csrf_digest,principal_id,issuer,subject,client_id,"
            "authentication_version,created_at,expires_at) "
            "VALUES (%s,%s,%s,%s,'issuer',%s,'client',1,now(),now()+interval '1 day')",
            (other_environment, foreign_digest, "a" * 64, owner, owner),
        )
        administrator.execute(
            "INSERT INTO runtime.run "
            "(environment_id,organization_id,run_id,initiator_id,executor_id,application_id,"
            "manifest_id,client_key,request_hash,status,deadline_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'delivery',%s,'Created',now()+interval '1 day')",
            (environment, organization, delivery_run, owner, owner, str(uuid.uuid4()),
             str(uuid.uuid4()), "a" * 64),
        )
        administrator.execute(
            "INSERT INTO runtime.step "
            "(environment_id,organization_id,run_id,step_id,node_key,activation_no,status) "
            "VALUES (%s,%s,%s,%s,'delivery',0,'Ready')",
            (environment, organization, delivery_run, delivery_step),
        )
        administrator.execute(
            "INSERT INTO runtime.job "
            "(environment_id,organization_id,run_id,step_id,job_id,queue,available_at,status) "
            "VALUES (%s,%s,%s,%s,%s,'delivery',now(),'Ready')",
            (environment, organization, delivery_run, delivery_step, delivery_job),
        )
        original_job = administrator.execute(
            "SELECT to_jsonb(j) FROM runtime.job j WHERE job_id=%s", (delivery_job,)
        ).fetchone()[0]
    with psycopg.connect(dsn, user=role) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('senly.environment_id', %s, true), "
                "set_config('senly.organization_id', %s, true)", (environment, organization)
            )
            cursor.execute(
                "INSERT INTO personal.notification_settings "
                "(environment_id,organization_id,settings_id,owner_id,current_revision,"
                "dispatch_state,created_by,created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,1,'Enabled',%s,now(),now())",
                (environment, organization, settings, owner, owner),
            )
            cursor.execute(
                "INSERT INTO personal.notification_settings_revision "
                "(environment_id,organization_id,settings_id,owner_id,revision,definition,"
                "source_ref,created_by,created_at) VALUES (%s,%s,%s,%s,1,'{}','policy',%s,now())",
                (environment, organization, settings, owner, owner),
            )
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
            cursor.execute("SAVEPOINT missing_revision")
            cursor.execute(
                "INSERT INTO personal.notification_settings "
                "(environment_id,organization_id,settings_id,owner_id,current_revision,"
                "dispatch_state,created_by,created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,1,'Enabled',%s,now(),now())",
                (environment, organization, str(uuid.uuid4()), owner, owner),
            )
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("ROLLBACK TO SAVEPOINT missing_revision")
            message_sql = (
                "INSERT INTO personal.notification_message "
                "(environment_id,organization_id,notification_id,receiver_id,event_id,settings_id,"
                "source_resource_id,created_by,settings_revision,source_version,source_kind,"
                "event_type,source_occurred_at,deduplication_hash,channel,dispatch_state,"
                "delivery_status,presentation,content_ref,title,created_at,updated_at,version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,1,1,'CASE','HANDOFF_RECEIVED',now(),"
                "%s,'WORKBENCH','Enabled','Pending','FULL','content','title',now(),now(),1)"
            )
            values = (environment, organization, message, owner, event, settings, source, owner,
                      "a" * 64)
            cursor.execute(message_sql, values)
            audit_ref, outbox_event = str(uuid.uuid4()), str(uuid.uuid4())
            object_ref = f"personal.notification_message/{message}"
            cursor.execute(
                "INSERT INTO governance.audit_sequence "
                "(environment_id,organization_id,object_hash,object_ref,sequence) "
                "VALUES (%s,%s,sha256(convert_to(%s,'UTF8')),%s,1)",
                (environment, organization, object_ref, object_ref),
            )
            cursor.execute(
                "INSERT INTO governance.audit_event "
                "(environment_id,organization_id,resource_id,version,created_by,created_at,"
                "event_id,event_type,actor_id,occurred_at,sequence,object_ref,object_hash,"
                "object_version,outcome,evidence_refs,retention_policy_id,integrity_state,"
                "request_hash) VALUES (%s,%s,%s,1,%s,now(),%s,'notification.message.create',%s,"
                "now(),1,%s,sha256(convert_to(%s,'UTF8')),1,'Succeeded','[]',%s,'Complete',%s)",
                (environment, organization, message, owner, audit_ref, owner, object_ref,
                 object_ref, str(uuid.uuid4()), "a" * 64),
            )
            outbox = (
                "INSERT INTO personal.notification_outbox "
                "(environment_id,organization_id,event_id,notification_id,receiver_id,audit_ref,"
                "channel,message_version,event_type,delivery_status,schema_version,occurred_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,'WORKBENCH',1,'notification.message.create',"
                "'Pending','1.0.0',now())"
            )
            outbox_values = (environment, organization, outbox_event, message, owner, audit_ref)
            cursor.execute(outbox, outbox_values)
            cursor.execute("SAVEPOINT outbox_guard")
            with pytest.raises(psycopg.errors.UniqueViolation):
                cursor.execute(outbox, outbox_values)
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_outbox SET event_type='notification.read'"
                )
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(outbox, (
                    environment, organization, str(uuid.uuid4()), message, owner, str(uuid.uuid4()),
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(outbox.replace("notification.message.create", "notification.read"), (
                    environment, organization, str(uuid.uuid4()), message, owner, audit_ref,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(outbox.replace("'Pending'", "'Deferred'"), (
                    environment, organization, str(uuid.uuid4()), message, owner, audit_ref,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_guard")
            cursor.execute("UPDATE personal.notification_outbox SET delivered_at=now()")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute("UPDATE personal.notification_outbox SET delivered_at=now()")
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_guard")
            cursor.execute(
                "SELECT set_config('senly.organization_id',%s,true)", (str(uuid.uuid4()),)
            )
            assert cursor.execute(
                "SELECT count(*) FROM personal.notification_outbox"
            ).fetchone()[0] == 0
            cursor.execute("SELECT set_config('senly.organization_id',%s,true)", (organization,))
            cursor.execute(message_sql, (
                environment, organization, str(uuid.uuid4()), owner, event, settings,
                str(uuid.uuid4()), owner, "c" * 64,
            ))
            cursor.execute("SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.UniqueViolation):
                cursor.execute(message_sql, (
                    environment, organization, str(uuid.uuid4()), owner, event, settings,
                    source, owner, "a" * 64,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(message_sql, (
                    environment, organization, str(uuid.uuid4()), str(uuid.uuid4()), event,
                    settings, source, owner, "b" * 64,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    "INSERT INTO personal.notification_read_receipt "
                    "(environment_id,organization_id,receipt_id,notification_id,read_by,"
                    "evidence_ref,displayed_revision,read_at) VALUES (%s,%s,%s,%s,%s,%s,1,now())",
                    (environment, organization, str(uuid.uuid4()), message, str(uuid.uuid4()),
                     str(uuid.uuid4())),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.CheckViolation):
                cursor.execute(
                    "UPDATE personal.notification_message SET delivery_status='Delivered' "
                    "WHERE notification_id=%s", (message,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                cursor.execute(
                    "INSERT INTO personal.notification_delivery_attempt "
                    "(environment_id,organization_id,attempt_id,notification_id,receiver_id,channel,"
                    "status,started_at) VALUES (%s,%s,%s,%s,%s,'WORKBENCH','Sending',now())",
                    (environment, organization, attempt, message, owner),
                )
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            attempt_sql = (
                "INSERT INTO personal.notification_delivery_attempt "
                "(environment_id,organization_id,attempt_id,notification_id,receiver_id,channel,"
                "status,started_at,recipient_session_digest,delivery_run_id,delivery_step_id,"
                "delivery_job_id,recipient_scope_id,recipient_scope_version) "
                "VALUES (%s,%s,%s,%s,%s,'WORKBENCH','Sending',now(),%s,%s,%s,%s,%s,1)"
            )
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(attempt_sql, (
                    environment, organization, str(uuid.uuid4()), message, owner, None,
                    delivery_run, delivery_step, delivery_job, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(attempt_sql, (
                    environment, organization, str(uuid.uuid4()), message, owner, "b" * 64,
                    delivery_run, delivery_step, delivery_job, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(attempt_sql, (
                    environment, organization, str(uuid.uuid4()), message, owner, other_digest,
                    delivery_run, delivery_step, delivery_job, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(attempt_sql, (
                    environment, organization, str(uuid.uuid4()), message, owner, foreign_digest,
                    delivery_run, delivery_step, delivery_job, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(attempt_sql, (
                    environment, organization, str(uuid.uuid4()), message, owner, session_digest,
                    delivery_run, str(uuid.uuid4()), delivery_job, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(attempt_sql, (
                    environment, str(uuid.uuid4()), str(uuid.uuid4()), message, owner,
                    session_digest, delivery_run, delivery_step, delivery_job, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(attempt_sql, (
                    environment, organization, str(uuid.uuid4()), message, owner, session_digest,
                    None, None, None, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            cursor.execute(
                "INSERT INTO personal.notification_delivery_attempt "
                "(environment_id,organization_id,attempt_id,notification_id,receiver_id,channel,"
                "status,started_at,recipient_session_digest,delivery_run_id,delivery_step_id,"
                "delivery_job_id,recipient_scope_id,recipient_scope_version) "
                "VALUES (%s,%s,%s,%s,%s,'WORKBENCH','Sending',now(),%s,%s,%s,%s,%s,1)",
                (environment, organization, attempt, message, owner, session_digest,
                 delivery_run, delivery_step, delivery_job, scope_id),
            )
            cursor.execute(
                "UPDATE personal.notification_delivery_attempt SET source_request_ref='request' "
                "WHERE attempt_id=%s", (attempt,),
            )
            cursor.execute("SAVEPOINT attempt_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_delivery_attempt "
                    "SET recipient_session_digest=%s WHERE attempt_id=%s", ("b" * 64, attempt),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT attempt_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_delivery_attempt "
                    "SET recipient_scope_id=%s WHERE attempt_id=%s", (str(uuid.uuid4()), attempt),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT attempt_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_delivery_attempt SET source_request_ref='other' "
                    "WHERE attempt_id=%s", (attempt,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT attempt_guard")
            confirmation = (
                "INSERT INTO personal.notification_delivery_confirmation "
                "(environment_id,organization_id,confirmation_id,notification_id,receiver_id,"
                "attempt_id,channel,recipient_session_digest,source_request_ref,displayed_revision,"
                "idempotency_key,parameter_hash,received_at,recipient_scope_id,"
                "recipient_scope_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,'WORKBENCH',%s,%s,1,'confirm',%s,now(),%s,1)"
            )
            confirmation_values = (
                environment, organization, str(uuid.uuid4()), message, owner, attempt,
                session_digest, "request", "a" * 64, scope_id,
            )
            cursor.execute("SAVEPOINT confirmation_guard")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(confirmation, (
                    environment, organization, str(uuid.uuid4()), message, owner, attempt,
                    session_digest, "wrong-request", "a" * 64, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT confirmation_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(confirmation, (
                    environment, organization, str(uuid.uuid4()), message, owner, attempt,
                    other_digest, "request", "a" * 64, scope_id,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT confirmation_guard")
            cursor.execute(confirmation, confirmation_values)
            cursor.execute(
                "SELECT set_config('senly.organization_id',%s,true)", (str(uuid.uuid4()),)
            )
            assert cursor.execute(
                "SELECT count(*) FROM personal.notification_delivery_confirmation"
            ).fetchone()[0] == 0
            cursor.execute(
                "SELECT set_config('senly.organization_id',%s,true)", (organization,)
            )
            cursor.execute("SAVEPOINT confirmation_guard")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_delivery_confirmation SET received_at=now()"
                )
            cursor.execute("ROLLBACK TO SAVEPOINT confirmation_guard")
            with pytest.raises(psycopg.errors.UniqueViolation):
                cursor.execute(confirmation, confirmation_values)
            cursor.execute("ROLLBACK TO SAVEPOINT confirmation_guard")
            cursor.execute(
                "UPDATE personal.notification_delivery_attempt SET status='Unknown' "
                "WHERE attempt_id=%s", (attempt,),
            )
            cursor.execute("SAVEPOINT unknown_attempt")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_delivery_attempt SET status='Sending' "
                    "WHERE attempt_id=%s", (attempt,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT unknown_attempt")
            with pytest.raises(psycopg.errors.UniqueViolation):
                cursor.execute(
                    "INSERT INTO personal.notification_delivery_attempt "
                    "(environment_id,organization_id,attempt_id,notification_id,receiver_id,"
                    "channel,status,started_at,recipient_session_digest,delivery_run_id,"
                    "delivery_step_id,delivery_job_id,recipient_scope_id,recipient_scope_version) "
                    "VALUES (%s,%s,%s,%s,%s,'WORKBENCH','Sending',now(),%s,%s,%s,%s,%s,1)",
                    (environment, organization, str(uuid.uuid4()), message, owner, session_digest,
                     delivery_run, delivery_step, delivery_job, scope_id),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT attempt_guard")
            cursor.execute(
                "UPDATE personal.notification_delivery_attempt SET status='Failed' "
                "WHERE attempt_id=%s", (attempt,),
            )
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute(
                    "UPDATE personal.notification_delivery_attempt SET error='{}' "
                    "WHERE attempt_id=%s", (attempt,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT attempt_guard")
            cursor.execute(
                "INSERT INTO personal.notification_delivery_receipt "
                "(environment_id,organization_id,receipt_id,notification_id,receiver_id,attempt_id,"
                "channel,status,started_at,finished_at,source_receipt_ref,evidence_refs) "
                "VALUES (%s,%s,%s,%s,%s,%s,'WORKBENCH','Delivered',now(),now(),'receipt',"
                "'[\"e\"]')",
                (environment, organization, str(uuid.uuid4()), message, owner, attempt),
            )
            cursor.execute("SAVEPOINT delivery_check")
            with pytest.raises(psycopg.errors.CheckViolation):
                cursor.execute(
                    "UPDATE personal.notification_message SET delivery_status='Sent' "
                    "WHERE notification_id=%s", (message,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT delivery_check")
            with pytest.raises(psycopg.errors.CheckViolation):
                cursor.execute(
                    "UPDATE personal.notification_message SET delivery_status='Delivered', "
                    "delivered_at=now() WHERE notification_id=%s", (message,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT delivery_check")
            with pytest.raises(psycopg.errors.CheckViolation):
                cursor.execute(
                    "UPDATE personal.notification_message SET delivery_status='Delivered', "
                    "receipt_ref='receipt' WHERE notification_id=%s", (message,),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT delivery_check")
            cursor.execute(
                "UPDATE personal.notification_message SET delivery_status='Delivered', "
                "receipt_ref='receipt', delivered_at=now() WHERE notification_id=%s", (message,),
            )
            assert cursor.execute(
                "SELECT sent_at FROM personal.notification_message WHERE notification_id=%s",
                (message,),
            ).fetchone()[0] is None
            with psycopg.connect(dsn) as inspector:
                assert inspector.execute(
                    "SELECT to_jsonb(j) FROM runtime.job j WHERE job_id=%s", (delivery_job,)
                ).fetchone()[0] == original_job
            cursor.execute(
                "INSERT INTO personal.notification_read_receipt "
                "(environment_id,organization_id,receipt_id,notification_id,read_by,evidence_ref,"
                "displayed_revision,read_at) VALUES (%s,%s,%s,%s,%s,%s,1,now())",
                (environment, organization, str(uuid.uuid4()), message, owner, str(uuid.uuid4())),
            )
            cursor.execute("SAVEPOINT immutable")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute("UPDATE personal.notification_settings_revision SET definition='{}'")
            cursor.execute("ROLLBACK TO SAVEPOINT immutable")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute("UPDATE personal.notification_message SET source_version=2")
            cursor.execute("ROLLBACK TO SAVEPOINT immutable")
            cursor.execute(
                "SELECT set_config('senly.organization_id',%s,true)", (str(uuid.uuid4()),)
            )
            assert cursor.execute(
                "SELECT count(*) FROM personal.notification_message"
            ).fetchone()[0] == 0
        connection.commit()
    with psycopg.connect(dsn) as administrator:
        administrator.execute(
            "SELECT set_config('senly.environment_id',%s,true), "
            "set_config('senly.organization_id',%s,true)", (environment, organization),
        )
        administrator.execute("SELECT identity.lock_session(%s,%s)", (environment, session_digest))
        administrator.execute(
            "UPDATE identity.session SET scope_version=2 "
            "WHERE environment_id=%s AND session_digest=%s", (environment, session_digest),
        )
        administrator.execute(
            "UPDATE identity.session_scope SET scope_id=%s,scope_version=2 "
            "WHERE environment_id=%s AND session_digest=%s",
            (str(uuid.uuid4()), environment, session_digest),
        )
    with psycopg.connect(dsn, user=role) as connection:
        connection.execute(
            "SELECT set_config('senly.environment_id',%s,true), "
            "set_config('senly.organization_id',%s,true)", (environment, organization),
        )
        with pytest.raises(psycopg.errors.RaiseException, match="scope is not current"):
            connection.execute(confirmation, confirmation_values)
