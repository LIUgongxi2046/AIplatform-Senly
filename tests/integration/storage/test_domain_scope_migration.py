import os
import uuid

import psycopg
import pytest
from psycopg import sql

SCHEMAS = (
    "acceptance", "adoption", "data", "fulfillment", "ontology", "operations",
    "opportunities", "pharmacy", "semantics", "suppliers", "tooling",
)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_domain_scope(schema: str) -> None:
    role = f"simulated_c03_{schema}_{uuid.uuid4().hex[:8]}"
    connection_string = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(connection_string, autocommit=True) as administrator:
        with administrator.cursor() as cursor:
            cursor.execute(
                sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(
                    sql.Identifier(role)
                )
            )
            cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                sql.Identifier(schema), sql.Identifier(role)
            ))
            cursor.execute(sql.SQL("GRANT SELECT, INSERT ON {}.command TO {}").format(
                sql.Identifier(schema), sql.Identifier(role)
            ))
    environment = str(uuid.uuid4())
    organization = str(uuid.uuid4())
    request_key = str(uuid.uuid4())
    columns = [
        "environment_id", "organization_id", "operation", "idempotency_key", "parameter_hash",
        "resource_id", "result_version", "response", "created_at",
    ]
    values = [
        environment, organization, "scope_check", request_key, "a" * 64, "scope-check", 1, "{}",
    ]
    if schema != "tooling":
        columns.insert(2, "command_id")
        values.insert(2, str(uuid.uuid4()))
    statement = sql.SQL("INSERT INTO {}.command ({}) VALUES ({}, now())").format(
        sql.Identifier(schema), sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() for _ in values),
    )
    with psycopg.connect(connection_string, user=role) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('senly.environment_id', %s, true), "
                "set_config('senly.organization_id', %s, true)", (environment, organization)
            )
            cursor.execute(statement, values)
            query = sql.SQL("SELECT count(*) FROM {}.command WHERE idempotency_key = %s").format(
                sql.Identifier(schema)
            )
            cursor.execute(query, (request_key,))
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT set_config('senly.organization_id', %s, true)", (str(uuid.uuid4()),)
            )
            cursor.execute(query, (request_key,))
            assert cursor.fetchone()[0] == 0
            cursor.execute(
                "SELECT set_config('senly.environment_id', %s, true)", (str(uuid.uuid4()),)
            )
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cursor.execute(statement, values)
        connection.rollback()
