from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from joserfc.jwk import RSAKey
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from sqlalchemy import MetaData, Table, create_engine, text
from sqlalchemy.engine import Engine

from tests.integration.cases.test_case_migration import case_database
from tests.security.test_request_identity import (
    IdentityEnvironment,
    authorized_resource,
    create_environment,
)

__all__ = ["case_database"]


def test_case_write_rechecks_signed_employee_in_same_restricted_transaction(
    case_database: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    with case_database.begin() as connection:
        connection.exec_driver_sql(
            "CREATE ROLE senly_fr30_identity LOGIN NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE NOINHERIT NOBYPASSRLS"
        )
        connection.exec_driver_sql("GRANT USAGE ON SCHEMA identity TO senly_fr30_identity")
        connection.exec_driver_sql(
            "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA identity "
            "TO senly_fr30_identity"
        )
    monkeypatch.setenv(
        "SENLY_IDENTITY_DATABASE_URL",
        case_database.url.set(username="senly_fr30_identity").render_as_string(hide_password=False),
    )
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    scenario = cast(
        Generator[IdentityEnvironment, None, None], create_environment(key, use_postgres=True)
    )
    environment = next(scenario)
    role = create_engine(case_database.url.set(username="senly_fr30_cases"), hide_parameters=True)
    try:
        original = environment.identity
        organization = original.memberships[0].organization_id
        grant = original.grants[0].model_copy(
            update={
                "resource_id": organization,
                "action": "case.create",
                "purpose": "SIMULATED-FR30",
            }
        )
        environment.identity = original.model_copy(
            update={"grants": (grant,), "policy_version": "2"}
        )
        environment.store.put_identity(environment.identity)
        client = environment.client()
        service = cast(IdentityService, cast(FastAPI, client.app).state.identity_service)
        authenticated = service.authenticate(
            Request({"type": "http", "headers": []}),
            HTTPAuthorizationCredentials(
                scheme="Bearer", credentials=environment.token(sub=environment.identity.subject)
            ),
        )
        context = service.authorize(authenticated, authorized_resource(environment))
        client.close()
        store = cast(PostgresIdentityStore, environment.store)
        resource = Table("business_case", MetaData(), schema="cases", autoload_with=case_database)
        now = datetime.now(UTC)
        case_id = uuid4()
        values = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
            "case_id": case_id,
            "version": 1,
            "created_at": now,
            "created_by": context.executor_id,
            "updated_at": now,
            "case_type": "SIMULATED-authorization-consumer",
            "business_key": str(uuid4()),
            "title": "SIMULATED当前授权事项",
            "purpose": context.purpose,
            "owner_id": context.executor_id,
            "status": "AwaitingAssignment",
            "priority": "Normal",
            "deadline_at": now + timedelta(hours=1),
            "authority": "PLATFORM_CASE",
            "business_state": {
                "authority": "PLATFORM_CASE",
                "object_id": str(case_id),
                "state": "AwaitingAssignment",
                "version": "1",
                "evidence_refs": ["urn:senly:simulation:case-authorization:1"],
                "not_applicable_reason": None,
            },
            "completion_rule_id": uuid4(),
            "rule_version": 1,
            "source_refs": ["urn:senly:simulation:case-authorization:1"],
        }
        scope_sql = text(
            "SELECT set_config('senly.environment_id',:environment,true),"
            "set_config('senly.organization_id',:organization,true)"
        )
        scope = {"environment": str(context.environment_id), "organization": str(organization)}
        with role.begin() as connection:
            connection.execute(scope_sql, scope)
            require_current_authorization(
                connection,
                store,
                service,
                context,
                organization,
                "case.create",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            connection.execute(resource.insert().values(**values))
        association = (
            (store.external_identity.c.environment_id == context.environment_id)
            & (store.external_identity.c.issuer == authenticated.issuer)
            & (store.external_identity.c.external_subject == authenticated.subject)
        )
        with store.transaction() as connection:
            connection.execute(
                store.external_identity.update().where(association).values(enabled=False)
            )
        with pytest.raises(IdentityFailure) as disabled_association:
            with role.begin() as connection:
                connection.execute(scope_sql, scope)
                require_current_authorization(
                    connection,
                    store,
                    service,
                    context,
                    organization,
                    "case.create",
                    restricted_locks=True,
                    authenticated_identity=authenticated,
                )
        assert disabled_association.value.code == "IDENTITY_DISABLED"
        with store.transaction() as connection:
            connection.execute(
                store.external_identity.update().where(association).values(enabled=True)
            )
        environment.store.put_identity(
            environment.identity.model_copy(update={"grants": (), "policy_version": "3"})
        )
        with pytest.raises(IdentityFailure):
            with role.begin() as connection:
                connection.execute(scope_sql, scope)
                require_current_authorization(
                    connection,
                    store,
                    service,
                    context,
                    organization,
                    "case.create",
                    restricted_locks=True,
                    authenticated_identity=authenticated,
                )
                connection.execute(resource.insert().values(**{**values, "case_id": uuid4()}))
        with role.begin() as connection:
            connection.execute(scope_sql, scope)
            rows = connection.execute(resource.select()).mappings().all()
            assert len(rows) == 1 and rows[0]["case_id"] == case_id
            assert rows[0]["created_by"] == context.executor_id
    finally:
        role.dispose()
        scenario.close()
