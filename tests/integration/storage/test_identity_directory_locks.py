import os
import uuid

import psycopg
import pytest
from psycopg import sql

KINDS = (
    "organizations", "identity-mappings", "authorization-roles", "service-identities",
    "workspaces", "resource-authorizations", "credential-references",
)


def scope(connection: psycopg.Connection, environment: str, organization: str) -> None:
    connection.execute(
        "SELECT set_config('senly.environment_id', %s, true), "
        "set_config('senly.organization_id', %s, true)", (environment, organization),
    )


@pytest.mark.parametrize("kind", KINDS)
def test_directory_lock_accepts_supported_kinds(kind: str) -> None:
    environment, organization = str(uuid.uuid4()), str(uuid.uuid4())
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        scope(connection, environment, organization)
        connection.execute(
            "SELECT identity.lock_directory_shared(%s,%s,%s)", (environment, organization, kind)
        )
        connection.rollback()


def test_directory_lock_scope_and_kind() -> None:
    environment, organization = str(uuid.uuid4()), str(uuid.uuid4())
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(
                "SELECT identity.lock_directory_shared(%s,%s,%s)",
                (environment, organization, "organizations"),
            )
        connection.rollback()
        scope(connection, environment, organization)
        for values in (
            (str(uuid.uuid4()), organization, "organizations"),
            (environment, str(uuid.uuid4()), "organizations"),
            (environment, organization, "unknown"),
            (None, organization, "organizations"),
        ):
            connection.execute("SAVEPOINT rejected")
            with pytest.raises(psycopg.errors.RaiseException):
                connection.execute("SELECT identity.lock_directory_shared(%s,%s,%s)", values)
            connection.execute("ROLLBACK TO SAVEPOINT rejected")
        connection.rollback()


def test_directory_shared_and_exclusive_transaction_locks() -> None:
    environment, organization = str(uuid.uuid4()), str(uuid.uuid4())
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(dsn) as first, psycopg.connect(dsn) as second:
        scope(first, environment, organization)
        scope(second, environment, organization)
        first.execute(
            "SELECT identity.lock_directory_shared(%s,%s,%s)",
            (environment, organization, "organizations"),
        )
        second.execute("SET LOCAL lock_timeout='100ms'")
        second.execute(
            "SELECT identity.lock_directory_exclusive(%s,%s,%s)",
            (environment, organization, "workspaces"),
        )
        second.execute(
            "SELECT identity.lock_directory_shared(%s,%s,%s)",
            (environment, organization, "organizations"),
        )
        second.execute("SAVEPOINT blocked")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            second.execute(
                "SELECT identity.lock_directory_exclusive(%s,%s,%s)",
                (environment, organization, "organizations"),
            )
        second.execute("ROLLBACK TO SAVEPOINT blocked")
        first.rollback()
        second.execute(
            "SELECT identity.lock_directory_exclusive(%s,%s,%s)",
            (environment, organization, "organizations"),
        )
        second.rollback()


def test_directory_lock_function_permissions() -> None:
    environment, organization = str(uuid.uuid4()), str(uuid.uuid4())
    role = f"simulated_c03_export_{uuid.uuid4().hex[:8]}"
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    with psycopg.connect(dsn, autocommit=True) as administrator:
        administrator.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(sql.Identifier(role))
        )
        administrator.execute(sql.SQL("GRANT USAGE ON SCHEMA identity TO {}").format(
            sql.Identifier(role)
        ))
        administrator.execute(sql.SQL(
            "GRANT EXECUTE ON FUNCTION identity.lock_directory_shared(uuid, uuid, text) TO {}"
        ).format(sql.Identifier(role)))
    with psycopg.connect(dsn, user=role) as connection:
        scope(connection, environment, organization)
        connection.execute(
            "SELECT identity.lock_directory_shared(%s,%s,%s)",
            (environment, organization, "organizations"),
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "SELECT identity.lock_directory_exclusive(%s,%s,%s)",
                (environment, organization, "organizations"),
            )
        connection.rollback()
