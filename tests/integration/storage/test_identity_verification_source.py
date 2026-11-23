import os
import uuid

import psycopg
import pytest
from psycopg import sql


def test_verification_source_scope_and_immutability() -> None:
    environment, organization, principal, resource, profile, verification = (
        str(uuid.uuid4()) for _ in range(6)
    )
    role = f"simulated_c03_verification_{uuid.uuid4().hex[:8]}"
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(dsn, autocommit=True) as administrator:
        administrator.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(sql.Identifier(role))
        )
        administrator.execute(sql.SQL("GRANT USAGE ON SCHEMA identity TO {}").format(
            sql.Identifier(role)
        ))
        administrator.execute(sql.SQL(
            "GRANT SELECT, INSERT, UPDATE ON identity.verification_source_revision TO {}"
        ).format(sql.Identifier(role)))
        administrator.execute(
            "INSERT INTO identity.principal "
            "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
            "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
            "delegations) "
            "VALUES (%s,%s,'issuer',%s,'EMPLOYEE','owner','ACTIVE',true,1,now(),ARRAY['client'],"
            "1,'[]')", (environment, principal, principal),
        )
        administrator.execute(
            "INSERT INTO identity.managed_resource "
            "(environment_id,organization_id,resource_id,resource_kind,version,payload,created_by,"
            "created_at,updated_at) SELECT %s,%s,%s,'organizations',1,"
            "jsonb_build_object('environment_id',%s::text,'organization_id',%s::text,"
            "'resource_id',%s::text,'version','1','created_by',%s::text,'created_at',"
            "statement_timestamp(),'updated_at',statement_timestamp()),%s,"
            "statement_timestamp(),statement_timestamp()",
            (environment, organization, resource, environment, organization, resource, principal,
             principal),
        )
    with psycopg.connect(dsn, user=role) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('senly.environment_id',%s,true), "
                "set_config('senly.organization_id',%s,true)", (environment, organization),
            )
            statement = (
                "INSERT INTO identity.verification_source_revision "
                "(environment_id,organization_id,resource_id,verification_profile_ref,"
                "verification_ref,kind,source_record_ref,source_version,expected_version,"
                "definition_digest,verified_at,expires_at,created_at) VALUES "
                "(%s,%s,%s,%s,%s,'organizations','source',1,1,%s,now(),"
                "now()+interval '1 day',now())"
            )
            values = (environment, organization, resource, profile, verification, "a" * 64)
            cursor.execute(statement, values)
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT rejected")
            mismatched = statement.replace("'organizations'", "'workspaces'")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(mismatched, values)
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                cursor.execute("UPDATE identity.verification_source_revision SET revoked_at=now()")
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cursor.execute(statement, (
                    environment, str(uuid.uuid4()), resource, profile, verification, "a" * 64,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cursor.execute(statement, (
                    str(uuid.uuid4()), organization, resource, profile, verification, "a" * 64,
                ))
            cursor.execute("ROLLBACK TO SAVEPOINT rejected")
            cursor.execute(
                "SELECT set_config('senly.organization_id',%s,true)", (str(uuid.uuid4()),)
            )
            assert cursor.execute(
                "SELECT count(*) FROM identity.verification_source_revision"
            ).fetchone()[0] == 0
        connection.rollback()
