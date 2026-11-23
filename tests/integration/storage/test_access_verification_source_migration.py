import os
import uuid

import psycopg
import pytest
from psycopg import sql


def test_access_source_scope_binding_and_immutability() -> None:
    environment, organization, principal, resource, scope_ref, verification, source_check = (
        str(uuid.uuid4()) for _ in range(7)
    )
    other_kind_resource = str(uuid.uuid4())
    role = f"simulated_access_source_{uuid.uuid4().hex[:8]}"
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(
            sql.Identifier(role)
        ))
        admin.execute(sql.SQL("GRANT USAGE ON SCHEMA identity TO {}").format(sql.Identifier(role)))
        admin.execute(sql.SQL(
            "GRANT SELECT, INSERT, UPDATE ON identity.access_verification_source_revision TO {}"
        ).format(sql.Identifier(role)))
        admin.execute(
            "INSERT INTO identity.principal "
            "(environment_id,principal_id,issuer,subject,kind,display_name,status,enabled,"
            "authentication_version,tokens_valid_after,allowed_client_ids,policy_version,"
            "delegations) VALUES (%s,%s,'issuer',%s,'EMPLOYEE','owner','ACTIVE',true,1,now(),"
            "ARRAY['client'],1,'[]')", (environment, principal, principal),
        )
        admin.execute(
            "INSERT INTO identity.managed_resource "
            "(environment_id,organization_id,resource_id,resource_kind,version,payload,created_by,"
            "created_at,updated_at) SELECT %s,%s,%s,'resource-authorizations',1,"
            "jsonb_build_object('environment_id',%s::text,'organization_id',%s::text,"
            "'resource_id',%s::text,'version','1','created_by',%s::text,'created_at',"
            "statement_timestamp(),'updated_at',statement_timestamp()),%s,"
            "statement_timestamp(),statement_timestamp()",
            (environment, organization, resource, environment, organization, resource, principal,
             principal),
        )
        admin.execute(
            "INSERT INTO identity.managed_revision "
            "(environment_id,organization_id,resource_id,version,payload,actor_id,operation_id,"
            "request_hash,created_at) SELECT environment_id,organization_id,resource_id,version,"
            "payload,created_by,'create',%s,now() FROM identity.managed_resource "
            "WHERE environment_id=%s AND organization_id=%s AND resource_id=%s",
            ("a" * 64, environment, organization, resource),
        )
        admin.execute(
            "INSERT INTO identity.managed_resource "
            "(environment_id,organization_id,resource_id,resource_kind,version,payload,created_by,"
            "created_at,updated_at) SELECT %s,%s,%s,'organizations',1,"
            "jsonb_build_object('environment_id',%s::text,'organization_id',%s::text,"
            "'resource_id',%s::text,'version','1','created_by',%s::text,'created_at',"
            "statement_timestamp(),'updated_at',statement_timestamp()),%s,"
            "statement_timestamp(),statement_timestamp()",
            (environment, organization, other_kind_resource, environment, organization,
             other_kind_resource, principal, principal),
        )
        admin.execute(
            "INSERT INTO identity.managed_revision "
            "(environment_id,organization_id,resource_id,version,payload,actor_id,operation_id,"
            "request_hash,created_at) SELECT environment_id,organization_id,resource_id,version,"
            "payload,created_by,'create',%s,now() FROM identity.managed_resource "
            "WHERE environment_id=%s AND organization_id=%s AND resource_id=%s",
            ("a" * 64, environment, organization, other_kind_resource),
        )
    with psycopg.connect(dsn, user=role) as connection:
        connection.execute(
            "SELECT set_config('senly.environment_id',%s,true), "
            "set_config('senly.organization_id',%s,true)", (environment, organization),
        )
        statement = (
            "INSERT INTO identity.access_verification_source_revision "
            "(environment_id,organization_id,resource_id,approved_scope_ref,verification_ref,"
            "source_check_ref,kind,source_record_ref,source_version,resource_version,"
            "definition_digest,approved_expires_at,policy_version,verified_at,expires_at,"
            "created_at,mode) "
            "VALUES (%s,%s,%s,%s,%s,%s,'resource-authorizations','source',1,1,%s,"
            "now()+interval '2 days','1',now(),now()+interval '1 day',now(),'SIMULATED')"
        )
        values = (
            environment, organization, resource, scope_ref, verification, source_check, "a" * 64
        )
        connection.execute(statement, values)
        connection.execute(
            "INSERT INTO identity.access_verification_source_revision "
            "(environment_id,organization_id,resource_id,approved_scope_ref,verification_ref,"
            "source_check_ref,kind,source_record_ref,source_version,resource_version,"
            "definition_digest,approved_expires_at,policy_version,verified_at,expires_at,"
            "revoked_at,created_at,mode) SELECT environment_id,organization_id,resource_id,"
            "approved_scope_ref,verification_ref,source_check_ref,kind,source_record_ref,"
            "source_version+1,resource_version,definition_digest,approved_expires_at,policy_version,"
            "verified_at,expires_at,now(),now(),mode FROM identity.access_verification_source_revision "
            "WHERE environment_id=%s AND organization_id=%s AND resource_id=%s",
            (environment, organization, resource),
        )
        connection.execute("SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(statement, values)
        connection.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            connection.execute(statement.replace("'source',1,1,%s", "'source',3,2,%s"), values)
        connection.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            connection.execute(statement, (
                environment, organization, other_kind_resource, scope_ref, verification,
                source_check, "a" * 64,
            ))
        connection.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(statement, (*values[:-1], "invalid"))
        connection.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(statement.replace("interval '2 days'", "interval '1 hour'"), values)
        connection.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(
                "UPDATE identity.access_verification_source_revision SET revoked_at=now()"
            )
        connection.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(statement, (
                environment, str(uuid.uuid4()), resource, scope_ref, verification, source_check,
                "a" * 64,
            ))
        connection.rollback()
