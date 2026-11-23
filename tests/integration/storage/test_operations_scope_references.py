import os
import uuid

import psycopg
import pytest


def test_operations_reference_scope() -> None:
    environment, organization, case, recommendation = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO operations.inventory_exception "
                "(environment_id,organization_id,case_id,created_at,created_by,updated_at,"
                "case_number,sku,product_name,store_id,store_name,exception_type,current_stock,"
                "safety_stock,unit,batch,daily_sales,unit_price,data_as_of,source,source_version,"
                "rule_version,owner_id,owner_name,status,synced_at) VALUES "
                "(%s,%s,%s,now(),'owner',now(),'number','sku','product','store','store','type',"
                "1,1,'unit','batch',1,1,now(),'source','v1','v1','owner','owner','open',now())",
                (environment, organization, case),
            )
            recommendation_sql = (
                "INSERT INTO operations.inventory_recommendation "
                "(environment_id,organization_id,recommendation_id,case_id,created_at,created_by,"
                "updated_at,revision,quantity,unit,basis,rule_version,snapshot_version,source_as_of,"
                "valid_until,status,modification_reason) VALUES "
                "(%s,%s,%s,%s,now(),'owner',now(),1,1,'unit','basis','v1','v1',now(),now(),"
                "'ready','reason')"
            )
            cursor.execute(recommendation_sql, (environment, organization, recommendation, case))
            approval_sql = (
                "INSERT INTO operations.approval_application "
                "(environment_id,organization_id,approval_id,case_id,recommendation_id,"
                "created_at,created_by,updated_at,recommendation_revision,approval_number,quantity,"
                "unit,unit_price,amount,applicant_id,applicant_name,approver_id,approver_name,"
                "original_flow,reason,valid_until,parameter_digest,status,external_ref,"
                "resource_check,submitted_at) VALUES (%s,%s,%s,%s,%s,now(),'owner',now(),1,"
                "'approval',1,'unit',1,1,'owner','owner','owner','owner','flow','reason',now(),"
                "'digest','ready','external','check',now())"
            )
            cursor.execute(
                approval_sql, (environment, organization, str(uuid.uuid4()), case, recommendation)
            )
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute(
                "DELETE FROM operations.approval_application WHERE environment_id=%s "
                "AND organization_id=%s AND approval_number='approval'",
                (environment, organization),
            )
            cursor.execute("SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), str(uuid.uuid4()), case, recommendation),
                (str(uuid.uuid4()), organization, str(uuid.uuid4()), case, recommendation),
                (environment, organization, str(uuid.uuid4()), str(uuid.uuid4()), recommendation),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(approval_sql, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), str(uuid.uuid4()), case),
                (str(uuid.uuid4()), organization, str(uuid.uuid4()), case),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(recommendation_sql, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
        connection.rollback()
