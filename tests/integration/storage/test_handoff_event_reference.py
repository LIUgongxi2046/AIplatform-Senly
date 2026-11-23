import os
import uuid

import psycopg
import pytest


def test_handoff_event_reference() -> None:
    environment, organization, principal, case, other_case, handoff = (
        str(uuid.uuid4()) for _ in range(6)
    )
    second_principal = str(uuid.uuid4())
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO identity.principal "
                "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
                "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
                "delegations) VALUES (%s,%s,'issuer',%s,'EMPLOYEE','owner','ACTIVE',true,1,"
                "now(),ARRAY['client'],1,'[]')", (environment, principal, principal),
            )
            cursor.execute(
                "INSERT INTO identity.principal "
                "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
                "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
                "delegations) VALUES (%s,%s,'issuer',%s,'EMPLOYEE','other','ACTIVE',true,1,"
                "now(),ARRAY['client'],1,'[]')", (environment, second_principal, second_principal),
            )
            for case_id in (case, other_case):
                cursor.execute(
                    "INSERT INTO cases.business_case "
                    "(environment_id,organization_id,case_id,created_at,created_by,updated_at,"
                    "case_type,business_key,title,purpose,owner_id,status,priority,deadline_at,"
                    "authority,business_state,completion_rule_id,rule_version,source_refs) VALUES "
                    "(%s,%s,%s,now(),%s,now(),'type',%s,'title','purpose',%s,'InProgress',"
                    "'normal',now(),'PLATFORM_CASE','{\"authority\":\"PLATFORM_CASE\"}',%s,1,'[]')",
                    (environment, organization, case_id, principal, case_id, principal,
                     str(uuid.uuid4())),
                )
            cursor.execute(
                "INSERT INTO cases.handoff "
                "(environment_id,organization_id,handoff_id,created_at,created_by,updated_at,"
                "case_id,sender_id,receiver_id,receiver_role,scope_ref,deadline_at,status,reason,"
                "result_refs) VALUES (%s,%s,%s,now(),%s,now(),%s,%s,%s,'role',%s,now(),"
                "'AwaitingReceipt','reason','[]')",
                (environment, organization, handoff, principal, case, principal, principal,
                 str(uuid.uuid4())),
            )
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                cursor.execute(
                    "INSERT INTO cases.business_event "
                    "(environment_id,organization_id,event_id,created_at,created_by,updated_at,"
                    "case_id,source_ref,source_event_key,event_type,case_version,evidence_refs) "
                    "VALUES (%s,%s,%s,now(),%s,now(),%s,'source','legacy','handoff.created',"
                    "1,'[]')",
                    (environment, organization, str(uuid.uuid4()), principal, case),
                )
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            statement = (
                "INSERT INTO cases.business_event "
                "(environment_id,organization_id,event_id,created_at,created_by,updated_at,case_id,"
                "handoff_id,source_ref,source_event_key,event_type,case_version,evidence_refs) "
                "VALUES (%s,%s,%s,now(),%s,now(),%s,%s,'source',%s,'handoff.created',1,'[]')"
            )
            event = str(uuid.uuid4())
            cursor.execute(
                statement, (environment, organization, event, principal, case, handoff, event)
            )
            outbox_sql = (
                "INSERT INTO cases.notification_outbox "
                "(environment_id,organization_id,notification_id,created_at,created_by,updated_at,"
                "case_id,event_id,recipient_id,purpose,status) "
                "VALUES (%s,%s,%s,now(),%s,now(),%s,%s,%s,'purpose','Pending')"
            )
            cursor.execute(
                outbox_sql, (environment, organization, str(uuid.uuid4()), principal,
                             case, event, principal),
            )
            cursor.execute("SAVEPOINT outbox_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    outbox_sql, (environment, organization, str(uuid.uuid4()), principal,
                                 other_case, event, second_principal),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    outbox_sql, (environment, organization, str(uuid.uuid4()), principal,
                                 case, event, str(uuid.uuid4())),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT outbox_scope")
            cursor.execute("SAVEPOINT invalid_reference")
            bad_event = str(uuid.uuid4())
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement,
                    (environment, organization, bad_event, principal, other_case, handoff,
                     bad_event),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT invalid_reference")
            other_organization = str(uuid.uuid4())
            cursor.execute(
                "INSERT INTO cases.business_case "
                "(environment_id,organization_id,case_id,created_at,created_by,updated_at,"
                "case_type,business_key,title,purpose,owner_id,status,priority,deadline_at,"
                "authority,business_state,completion_rule_id,rule_version,source_refs) VALUES "
                "(%s,%s,%s,now(),%s,now(),'type','other','title','purpose',%s,'InProgress',"
                "'normal',now(),'PLATFORM_CASE','{\"authority\":\"PLATFORM_CASE\"}',%s,1,'[]')",
                (environment, other_organization, case, principal, principal, str(uuid.uuid4())),
            )
            cursor.execute("SAVEPOINT cross_organization")
            cross_event = str(uuid.uuid4())
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (environment, other_organization, cross_event, principal,
                                case, handoff, cross_event),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT cross_organization")
            other_environment = str(uuid.uuid4())
            cursor.execute(
                "INSERT INTO identity.principal "
                "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
                "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
                "delegations) VALUES (%s,%s,'issuer',%s,'EMPLOYEE','owner','ACTIVE',true,1,"
                "now(),ARRAY['client'],1,'[]')", (other_environment, principal, principal),
            )
            cursor.execute(
                "INSERT INTO cases.business_case "
                "(environment_id,organization_id,case_id,created_at,created_by,updated_at,"
                "case_type,business_key,title,purpose,owner_id,status,priority,deadline_at,"
                "authority,business_state,completion_rule_id,rule_version,source_refs) VALUES "
                "(%s,%s,%s,now(),%s,now(),'type','other','title','purpose',%s,'InProgress',"
                "'normal',now(),'PLATFORM_CASE','{\"authority\":\"PLATFORM_CASE\"}',%s,1,'[]')",
                (other_environment, organization, case, principal, principal, str(uuid.uuid4())),
            )
            cursor.execute("SAVEPOINT cross_environment")
            cross_event = str(uuid.uuid4())
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (other_environment, organization, cross_event, principal,
                                case, handoff, cross_event),
                )
            cursor.execute("ROLLBACK TO SAVEPOINT cross_environment")
            legacy_event = str(uuid.uuid4())
            cursor.execute(
                statement,
                (environment, organization, legacy_event, principal, case, None, legacy_event),
            )
        connection.rollback()
