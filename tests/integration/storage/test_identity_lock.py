import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import psycopg.errors
import pytest
from fastapi import FastAPI
from joserfc.jwk import RSAKey
from senly.identity.service import IdentityService
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.security.test_request_identity import IdentityEnvironment, create_environment


@pytest.fixture
def identity_environment() -> Iterator[IdentityEnvironment]:
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    yield from create_environment(key, use_postgres=True)


def test_restricted_role_locks_current_principal_without_identity_write(
    identity_environment: IdentityEnvironment,
) -> None:
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    environment_id = identity_environment.settings.environment_id
    principal_id = identity_environment.identity.principal.principal_id
    values = {"environment": environment_id, "principal": principal_id}
    with engine.connect() as connection:
        assert not connection.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_proc p, "
                "LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a "
                "WHERE p.oid='identity.lock_principal(uuid,uuid)'::regprocedure "
                "AND a.grantee=0 AND a.privilege_type='EXECUTE')"
            )
        )
    with engine.connect() as lock_connection:
        with lock_connection.begin():
            lock_connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            lock_connection.execute(
                text("SELECT set_config('senly.environment_id',:environment,true)"),
                {"environment": str(environment_id)},
            )
            assert (
                lock_connection.scalar(
                    text("SELECT identity.lock_principal(:environment,:principal)"), values
                )
                is True
            )
            assert (
                lock_connection.scalar(
                    text("SELECT identity.lock_principal(:environment,:principal)"),
                    {**values, "principal": uuid4()},
                )
                is False
            )
            with pytest.raises(DBAPIError) as blocked, engine.begin() as concurrent:
                concurrent.execute(text("SET LOCAL lock_timeout='250ms'"))
                concurrent.execute(
                    text(
                        "UPDATE identity.principal SET enabled=false "
                        "WHERE environment_id=:environment AND principal_id=:principal"
                    ),
                    values,
                )
            assert isinstance(blocked.value.orig, psycopg.errors.LockNotAvailable)
    with pytest.raises(DBAPIError) as denied, engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        connection.execute(
            text(
                "UPDATE identity.principal SET enabled=false "
                "WHERE environment_id=:environment AND principal_id=:principal"
            ),
            values,
        )
    assert isinstance(denied.value.orig, psycopg.errors.InsufficientPrivilege)
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        connection.scalar(
            text("SELECT identity.lock_principal(:environment,:principal)"),
            {**values, "environment": uuid4()},
        )
    with engine.begin() as connection:
        changed = connection.execute(
            text(
                "UPDATE identity.principal SET enabled=false "
                "WHERE environment_id=:environment AND principal_id=:principal RETURNING enabled"
            ),
            values,
        ).scalar_one()
        assert changed is False
    engine.dispose()


def test_restricted_role_locks_exact_external_identity_without_write(
    identity_environment: IdentityEnvironment,
) -> None:
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    environment_id = identity_environment.settings.environment_id
    values = {
        "environment": environment_id,
        "issuer": identity_environment.identity.issuer,
        "subject": identity_environment.identity.subject,
    }
    lock_statement = text("SELECT identity.lock_external_identity(:environment,:issuer,:subject)")
    update_statement = text(
        "UPDATE identity.external_identity SET enabled=false,version=version+1 "
        "WHERE environment_id=:environment AND issuer=:issuer AND external_subject=:subject"
    )
    with engine.connect() as connection:
        assert not connection.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_proc p, "
                "LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a "
                "WHERE p.oid='identity.lock_external_identity(uuid,text,text)'::regprocedure "
                "AND a.grantee=0 AND a.privilege_type='EXECUTE')"
            )
        )
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            connection.execute(
                text("SELECT set_config('senly.environment_id',:environment,true)"),
                {"environment": str(environment_id)},
            )
            assert connection.scalar(lock_statement, values) is True
            assert connection.scalar(lock_statement, {**values, "subject": str(uuid4())}) is False
            with pytest.raises(DBAPIError) as blocked, engine.begin() as concurrent:
                concurrent.execute(text("SET LOCAL lock_timeout='250ms'"))
                concurrent.execute(update_statement, values)
            assert isinstance(blocked.value.orig, psycopg.errors.LockNotAvailable)
    with pytest.raises(DBAPIError) as denied, engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        connection.execute(update_statement, values)
    assert isinstance(denied.value.orig, psycopg.errors.InsufficientPrivilege)
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        connection.scalar(lock_statement, {**values, "environment": uuid4()})
    with engine.begin() as connection:
        result = connection.execute(update_statement, values)
        assert result.rowcount == 1
    engine.dispose()


def test_session_and_token_locks_serialize_revocation(
    identity_environment: IdentityEnvironment,
) -> None:
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    environment_id = identity_environment.settings.environment_id
    app = cast(FastAPI, identity_environment.client().app)
    identity = cast(IdentityService, app.state.identity_service)
    browser = identity.create_browser_session(
        identity_environment.identity.issuer,
        identity_environment.identity.subject,
        datetime.now(UTC),
        None,
    )
    values = {
        "environment": environment_id,
        "session": browser.record.session_digest,
        "issuer": identity_environment.identity.issuer,
        "token": "a" * 64,
    }
    with engine.connect() as connection:
        assert not connection.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_proc p, "
                "LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a "
                "WHERE p.oid IN ('identity.lock_session(uuid,text)'::regprocedure,"
                "'identity.lock_token_revocation(uuid,text,text)'::regprocedure) "
                "AND a.grantee=0 AND a.privilege_type='EXECUTE')"
            )
        )
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            connection.execute(
                text("SELECT set_config('senly.environment_id',:environment,true)"),
                {"environment": str(environment_id)},
            )
            assert (
                connection.scalar(
                    text("SELECT identity.lock_session(:environment,:session)"), values
                )
                is True
            )
            connection.execute(
                text("SELECT identity.lock_token_revocation(:environment,:issuer,:token)"), values
            )
            with pytest.raises(DBAPIError) as blocked_session, engine.begin() as concurrent:
                concurrent.execute(text("SET LOCAL lock_timeout='250ms'"))
                concurrent.execute(
                    text(
                        "UPDATE identity.session SET revoked_at=now() WHERE "
                        "environment_id=:environment AND session_digest=:session"
                    ),
                    values,
                )
            assert isinstance(blocked_session.value.orig, psycopg.errors.LockNotAvailable)
            with pytest.raises(DBAPIError) as blocked_token, engine.begin() as concurrent:
                concurrent.execute(text("SET LOCAL lock_timeout='250ms'"))
                concurrent.execute(
                    text("SELECT set_config('senly.environment_id',:environment,true)"),
                    {"environment": str(environment_id)},
                )
                concurrent.execute(
                    text("SELECT identity.lock_token_revocation(:environment,:issuer,:token)"),
                    values,
                )
            assert isinstance(blocked_token.value.orig, psycopg.errors.LockNotAvailable)
    with pytest.raises(DBAPIError) as denied, engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            text(
                "UPDATE identity.session SET revoked_at=now() WHERE "
                "environment_id=:environment AND session_digest=:session"
            ),
            values,
        )
    assert isinstance(denied.value.orig, psycopg.errors.InsufficientPrivilege)
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        connection.execute(
            text("SELECT identity.lock_token_revocation(:environment,:issuer,:token)"),
            {**values, "environment": uuid4()},
        )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE identity.session SET revoked_at=now() WHERE "
                "environment_id=:environment AND session_digest=:session"
            ),
            values,
        )
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        connection.execute(
            text("SELECT identity.lock_token_revocation(:environment,:issuer,:token)"), values
        )
        connection.execute(
            text(
                "INSERT INTO identity.revoked_token(environment_id,issuer,token_digest) "
                "VALUES (:environment,:issuer,:token)"
            ),
            values,
        )
    engine.dispose()
