import os
import uuid

import psycopg
import pytest


@pytest.mark.parametrize("statement", [
    "INSERT INTO tooling.tool_version "
    "(environment_id,organization_id,tool_id,tool_version,registered_at,actor,change_note,status) "
    "VALUES (%s,%s,%s,'v1',now(),'owner','note','ready')",
    "INSERT INTO tooling.call_record "
    "(environment_id,organization_id,tool_id,call_id,kind,decision,decision_reason,outcome,"
    "parameter_fingerprint,idempotency_key,is_error,reused,actor_id,actor_name,created_at) "
    "VALUES (%s,%s,%s,'call','kind','allow','reason','done','hash','key',false,false,"
    "'owner','owner',now())",
    "INSERT INTO tooling.api_version "
    "(environment_id,organization_id,api_id,api_version,registered_at,actor,change_note,status) "
    "VALUES (%s,%s,%s,'v1',now(),'owner','note','ready')",
    "INSERT INTO tooling.access_grant "
    "(environment_id,organization_id,api_id,grant_id,project_name,consumer,grant_environment,"
    "scope,rpm,daily_budget,expires_at,status,applicant,reason,history,created_at,updated_at) "
    "VALUES (%s,%s,%s,'grant','project','consumer','env','scope',1,1,current_date,'ready',"
    "'owner','reason','[]',now(),now())",
    "INSERT INTO tooling.mcp_capability "
    "(environment_id,organization_id,service_id,kind,name,title,description,discovered_at) "
    "VALUES (%s,%s,%s,'tool','name','title','description',now())",
    "INSERT INTO tooling.verification_run "
    "(environment_id,organization_id,tool_id,run_id,tool_version,case_code,scenario,parameters,"
    "check_result,conclusion,executed_at) "
    "VALUES (%s,%s,%s,'run','v1','case','scenario','{}','result','ready',now())",
])
def test_tooling_reference_scope(statement: str) -> None:
    environment, organization, parent = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tooling.tool "
                "(environment_id,organization_id,tool_id,created_at,created_by,updated_at,name,"
                "category,system_name,protocol,operation,mode,tool_version,status,scope,"
                "resource_scope,credential_ref,owner_name,input_schema,output_schema,policy,"
                "verification_state) VALUES (%s,%s,%s,now(),'owner',now(),'name','category',"
                "'system','HTTP','operation','mode','v1','ready','scope','scope','credential',"
                "'owner','{}','{}','{}','ready')", (environment, organization, parent),
            )
            cursor.execute(
                "INSERT INTO tooling.api_registry "
                "(environment_id,organization_id,api_id,created_at,created_by,updated_at,name,"
                "category,direction,project_name,system_name,method,path,operation_id,api_version,"
                "stage,owner_name,scope,description,api_environment) VALUES "
                "(%s,%s,%s,now(),'owner',now(),'name','category','in','project','system','GET',"
                "'/path','operation','v1','stage','owner','scope','description','env')",
                (environment, organization, parent),
            )
            cursor.execute(
                "INSERT INTO tooling.mcp_service "
                "(environment_id,organization_id,service_id,name,protocol_version,transport,"
                "endpoint,credential_ref,scope,test_role,supported_versions,status,created_at,"
                "created_by,updated_at) VALUES (%s,%s,%s,'name','v1','http','endpoint',"
                "'credential','scope','role','[]','ready',now(),'owner',now())",
                (environment, organization, parent),
            )
            if statement.startswith("INSERT INTO tooling.verification_run"):
                cursor.execute(
                    "INSERT INTO tooling.tool_version "
                    "(environment_id,organization_id,tool_id,tool_version,registered_at,actor,"
                    "change_note,status) VALUES (%s,%s,%s,'v1',now(),'owner','note','ready')",
                    (environment, organization, parent),
                )
            cursor.execute(statement, (environment, organization, parent))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), parent),
                (str(uuid.uuid4()), organization, parent),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(statement, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
        connection.rollback()
