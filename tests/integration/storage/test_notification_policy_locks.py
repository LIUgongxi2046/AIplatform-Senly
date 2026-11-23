import os
import uuid

import psycopg
import pytest
from psycopg import sql


def set_scope(connection: psycopg.Connection, environment: str, organization: str) -> None:
    connection.execute(
        "SELECT set_config('senly.environment_id',%s,true), "
        "set_config('senly.organization_id',%s,true)", (environment, organization),
    )


def test_policy_lock_scope_permissions_and_exclusion() -> None:
    environment, organization, policy = (str(uuid.uuid4()) for _ in range(3))
    dsn = os.environ["SENLY_SCOPE_TEST_DSN"]
    role = f"simulated_policy_verifier_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(dsn, autocommit=True) as administrator:
        administrator.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS").format(sql.Identifier(role))
        )
        administrator.execute(sql.SQL("GRANT USAGE ON SCHEMA personal TO {}").format(
            sql.Identifier(role)
        ))
        administrator.execute(sql.SQL(
            "GRANT EXECUTE ON FUNCTION "
            "personal.lock_notification_policy_shared(uuid,uuid,uuid) TO {}"
        ).format(sql.Identifier(role)))
    with psycopg.connect(dsn, user=role) as verifier, psycopg.connect(dsn) as writer:
        set_scope(verifier, environment, organization)
        set_scope(writer, environment, organization)
        verifier.execute(
            "SELECT personal.lock_notification_policy_shared(%s,%s,%s)",
            (environment, organization, policy),
        )
        verifier.execute("SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            verifier.execute(
                "SELECT personal.lock_notification_policy_exclusive(%s,%s,%s)",
                (environment, organization, policy),
            )
        verifier.execute("ROLLBACK TO SAVEPOINT rejected")
        with pytest.raises(psycopg.errors.RaiseException):
            verifier.execute(
                "SELECT personal.lock_notification_policy_shared(%s,%s,%s)",
                (environment, str(uuid.uuid4()), policy),
            )
        verifier.execute("ROLLBACK TO SAVEPOINT rejected")
        writer.execute("SET LOCAL lock_timeout='100ms'")
        writer.execute("SAVEPOINT blocked")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            writer.execute(
                "SELECT personal.lock_notification_policy_exclusive(%s,%s,%s)",
                (environment, organization, policy),
            )
        writer.execute("ROLLBACK TO SAVEPOINT blocked")
        verifier.rollback()
        writer.execute(
            "SELECT personal.lock_notification_policy_exclusive(%s,%s,%s)",
            (environment, organization, policy),
        )
        writer.rollback()


def test_policy_lock_upgrade_is_rejected() -> None:
    environment, organization, policy = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        set_scope(connection, environment, organization)
        connection.execute(
            "SELECT personal.lock_notification_policy_shared(%s,%s,%s)",
            (environment, organization, policy),
        )
        with pytest.raises(psycopg.errors.RaiseException):
            connection.execute(
                "SELECT personal.lock_notification_policy_exclusive(%s,%s,%s)",
                (environment, organization, policy),
            )
        connection.rollback()
