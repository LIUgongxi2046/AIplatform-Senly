import os
import uuid

import psycopg
import pytest


@pytest.mark.parametrize("statement", [
    "INSERT INTO adoption.adoption_task "
    "(environment_id,organization_id,record_id,task_cohort_id,recorded_by,recorded_at,business_key,"
    "source_task_ref,eligible,entered_ai,adoption,business_complete,quality_accepted,reason,"
    "evidence_refs,occurred_at) VALUES (%s,%s,%s,%s,'owner',now(),'key','source',true,true,"
    "'adopted',true,true,'reason','[]',now())",
    "INSERT INTO adoption.support_item "
    "(environment_id,organization_id,support_item_id,task_cohort_id,created_at,created_by,"
    "updated_at,category,description,scope_ref,contact_ref,requester_id,state) VALUES "
    "(%s,%s,%s,%s,now(),'owner',now(),'category','description','scope','contact','owner','open')",
])
def test_adoption_cohort_reference_scope(statement: str) -> None:
    environment, organization, cohort = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO adoption.adoption_cohort "
                "(environment_id,organization_id,cohort_id,created_at,created_by,updated_at,"
                "name,scope_ref,start_at,end_at,task_set_snapshot_ref,eligibility_rule_version,"
                "measurement_policy_ref) VALUES (%s,%s,%s,now(),'owner',now(),'cohort','scope',"
                "now(),now(),'snapshot','v1','policy')", (environment, organization, cohort),
            )
            cursor.execute(statement, (environment, organization, str(uuid.uuid4()), cohort))
            if statement.startswith("INSERT INTO adoption.support_item"):
                cursor.execute(statement, (environment, organization, str(uuid.uuid4()), None))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), str(uuid.uuid4()), cohort),
                (str(uuid.uuid4()), organization, str(uuid.uuid4()), cohort),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(statement, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
        connection.rollback()
