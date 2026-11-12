import hashlib
import os
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import MetaData, Table, create_engine, null, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError, IntegrityError


@contextmanager
def identity_connection(engine: Engine, environment_id: UUID) -> Generator[Connection]:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr12_identity"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(environment_id)},
        )
        yield connection


def test_membership_scope_foreign_keys_and_business_uniqueness() -> None:
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    metadata = MetaData()
    principal_table = Table("principal", metadata, schema="identity", autoload_with=engine)
    membership_table = Table("membership", metadata, schema="identity", autoload_with=engine)
    session_table = Table("session", metadata, schema="identity", autoload_with=engine)
    scope_table = Table("session_scope", metadata, schema="identity", autoload_with=engine)
    command_table = Table("command", metadata, schema="identity", autoload_with=engine)
    environment_id, principal_id, organization_id = uuid4(), uuid4(), uuid4()
    membership_id, position_id, second_membership, second_position = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    now = datetime.now(UTC)
    digest = hashlib.sha256(uuid4().bytes).hexdigest()
    with identity_connection(engine, environment_id) as connection:
        connection.execute(
            principal_table.insert().values(
                environment_id=environment_id,
                principal_id=principal_id,
                issuer="https://simulated-membership.example",
                subject=str(principal_id),
                kind="EMPLOYEE",
                display_name="SIMULATED多岗位员工",
                status="Active",
                enabled=True,
                authentication_version=1,
                tokens_valid_after=now,
                allowed_client_ids=["SIMULATED-client"],
                policy_version=1,
                service_ownership=null(),
                delegations=[],
            )
        )
        connection.execute(
            membership_table.insert(),
            [
                {
                    "environment_id": environment_id,
                    "principal_id": principal_id,
                    "organization_id": organization_id,
                    "membership_id": member,
                    "position_id": position,
                    "role_ids": [uuid4()],
                    "valid_from": now,
                    "valid_until": None,
                }
                for member, position in [
                    (membership_id, position_id),
                    (second_membership, second_position),
                ]
            ],
        )
        rows = connection.execute(membership_table.select()).mappings().all()
        assert len(rows) == 2
        assert len({row["membership_row_id"] for row in rows}) == 2
        connection.execute(
            session_table.insert().values(
                environment_id=environment_id,
                session_digest=digest,
                csrf_digest=hashlib.sha256(uuid4().bytes).hexdigest(),
                principal_id=principal_id,
                issuer="https://simulated-membership.example",
                subject=str(principal_id),
                client_id="SIMULATED-client",
                authentication_version=1,
                created_at=now,
                expires_at=now + timedelta(hours=1),
                revoked_at=None,
            )
        )
    with pytest.raises(IntegrityError), identity_connection(engine, environment_id) as connection:
        connection.execute(
            membership_table.insert().values(
                environment_id=environment_id,
                principal_id=principal_id,
                organization_id=uuid4(),
                membership_id=membership_id,
                position_id=uuid4(),
                role_ids=[],
                valid_from=now + timedelta(seconds=1),
                valid_until=None,
            )
        )
    for wrong_field in ("principal_id", "organization_id", "membership_id", "position_id"):
        with (
            pytest.raises(IntegrityError),
            identity_connection(engine, environment_id) as connection,
        ):
            values = {
                "environment_id": environment_id,
                "session_digest": digest,
                "principal_id": principal_id,
                "scope_id": uuid4(),
                "scope_version": 1,
                "organization_id": organization_id,
                "membership_id": membership_id,
                "position_id": position_id,
                "purpose": "SIMULATED-FR14",
                "policy_version": 1,
                "selected_at": now,
                "expires_at": now + timedelta(minutes=30),
            }
            values[wrong_field] = uuid4()
            connection.execute(scope_table.insert().values(**values))
    with identity_connection(engine, environment_id) as connection:
        connection.execute(
            scope_table.insert().values(
                environment_id=environment_id,
                session_digest=digest,
                principal_id=principal_id,
                scope_id=uuid4(),
                scope_version=1,
                organization_id=organization_id,
                membership_id=membership_id,
                position_id=position_id,
                purpose="SIMULATED-FR14",
                policy_version=1,
                selected_at=now,
                expires_at=now + timedelta(minutes=30),
            )
        )
        assert len(connection.execute(scope_table.select()).all()) == 1
        connection.execute(
            command_table.insert().values(
                environment_id=environment_id,
                organization_id=organization_id,
                principal_id=principal_id,
                session_digest=digest,
                operation_id="SIMULATED-database-check",
                client_key="SIMULATED-original-command",
                request_hash=hashlib.sha256(b"SIMULATED-command").hexdigest(),
                result={"scope_version": "1"},
            )
        )
    with pytest.raises(DBAPIError), identity_connection(engine, environment_id) as connection:
        connection.execute(command_table.update().values(client_key="SIMULATED-changed"))
    with pytest.raises(DBAPIError), identity_connection(engine, environment_id) as connection:
        connection.execute(command_table.delete())
    with identity_connection(engine, uuid4()) as connection:
        assert connection.execute(scope_table.select()).all() == []
    engine.dispose()
