import hashlib
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.contracts.identity_models import OrganizationView
from senly.contracts.signing import parameter_digest
from sqlalchemy import MetaData, Table, create_engine, inspect, null, text
from sqlalchemy.engine import Engine, RowMapping
from sqlalchemy.exc import DBAPIError, IntegrityError

ROOT = Path(__file__).parents[3]


@dataclass(frozen=True)
class MigrationEnvironment:
    engine: Engine
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    session_before: RowMapping


@pytest.fixture
def migrated_identity(tmp_path: Path) -> Iterator[MigrationEnvironment]:
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    database_name = "senly_c03_identity_" + uuid4().hex
    url = admin.url.set(database=database_name)
    engine = create_engine(url, hide_parameters=True)

    def upgrade(target: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", target],
            cwd=ROOT,
            env={**os.environ, "SENLY_DATABASE_URL": url.render_as_string(hide_password=False)},
            capture_output=True,
            text=True,
            check=True,
        )
        (tmp_path / (target + ".log")).write_text(result.stdout + result.stderr)

    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as control:
        control.exec_driver_sql(f"CREATE DATABASE {database_name}")
        try:
            upgrade("0014_model_verification")
            metadata = MetaData()
            principal = Table("principal", metadata, schema="identity", autoload_with=engine)
            session = Table("session", metadata, schema="identity", autoload_with=engine)
            environment_id, organization_id, principal_id = uuid4(), uuid4(), uuid4()
            now = datetime.now(UTC)
            with engine.begin() as connection:
                connection.execute(
                    principal.insert().values(
                        environment_id=environment_id,
                        principal_id=principal_id,
                        issuer="https://simulated-migration.example",
                        subject=str(principal_id),
                        kind="EMPLOYEE",
                        display_name="SIMULATED身份迁移员工",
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
                    session.insert().values(
                        environment_id=environment_id,
                        session_digest=hashlib.sha256(uuid4().bytes).hexdigest(),
                        csrf_digest=hashlib.sha256(uuid4().bytes).hexdigest(),
                        principal_id=principal_id,
                        issuer="https://simulated-migration.example",
                        subject=str(principal_id),
                        client_id="SIMULATED-client",
                        authentication_version=1,
                        created_at=now,
                        expires_at=now + timedelta(hours=1),
                        revoked_at=None,
                    )
                )
                before = connection.execute(session.select()).mappings().one()
            upgrade("head")
            with engine.begin() as connection:
                connection.execute(text("GRANT USAGE ON SCHEMA identity TO senly_c03_runtime"))
                connection.execute(
                    text(
                        "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES "
                        "IN SCHEMA identity TO senly_c03_runtime"
                    )
                )
            yield MigrationEnvironment(
                engine, environment_id, organization_id, principal_id, before
            )
        finally:
            engine.dispose()
            control.exec_driver_sql(f"DROP DATABASE {database_name}")
    admin.dispose()


def test_legacy_session_and_unknown_hr_fields_survive_external_identity_migration(
    migrated_identity: MigrationEnvironment,
) -> None:
    state = migrated_identity
    assert "external_identity" in inspect(state.engine).get_table_names(schema="identity")
    metadata = MetaData()
    principal = Table("principal", metadata, schema="identity", autoload_with=state.engine)
    employee = Table("employee_identity", metadata, schema="identity", autoload_with=state.engine)
    session = Table("session", metadata, schema="identity", autoload_with=state.engine)
    external = Table("external_identity", metadata, schema="identity", autoload_with=state.engine)
    with state.engine.connect() as connection:
        after = connection.execute(session.select()).mappings().one()
        assert dict(after) == dict(state.session_before)
        association = connection.execute(external.select()).mappings().one()
        assert association["principal_id"] == state.principal_id
        assert association["issuer"] == after["issuer"]
        assert association["external_subject"] == after["subject"]
        assert association["source_system_id"] is None
        assert association["employee_id"] is None
        assert association["identity_provider_id"] is None
        original = dict(connection.execute(principal.select()).mappings().one())
    source_system, other_principal = uuid4(), uuid4()
    employee_link = {
        "environment_id": state.environment_id,
        "source_system_id": source_system,
        "employee_id": "SIMULATED-HR-001",
        "principal_id": state.principal_id,
    }
    alias = {
        **employee_link,
        "issuer": "https://simulated-second-provider.example",
        "external_subject": "SIMULATED-second-login",
        "identity_provider_id": uuid4(),
        "enabled": True,
    }
    with state.engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_c03_runtime"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(state.environment_id)},
        )
        connection.execute(employee.insert().values(**employee_link))
        connection.execute(external.insert().values(**alias))
        connection.execute(
            session.insert().values(
                **{
                    **state.session_before,
                    "session_digest": hashlib.sha256(uuid4().bytes).hexdigest(),
                    "csrf_digest": hashlib.sha256(uuid4().bytes).hexdigest(),
                    "issuer": alias["issuer"],
                    "subject": alias["external_subject"],
                }
            )
        )
        connection.execute(
            principal.insert().values(
                **{
                    **original,
                    "principal_id": other_principal,
                    "subject": str(other_principal),
                    "service_ownership": null(),
                }
            )
        )
        assert len(connection.execute(external.select()).all()) == 3
    with pytest.raises(DBAPIError), state.engine.begin() as connection:
        connection.execute(employee.update().values(principal_id=other_principal))
    with pytest.raises(IntegrityError), state.engine.begin() as connection:
        connection.execute(
            employee.insert().values(**{**employee_link, "principal_id": other_principal})
        )
    with pytest.raises(IntegrityError), state.engine.begin() as connection:
        connection.execute(
            external.insert().values(
                **{
                    **alias,
                    "external_subject": "SIMULATED-wrong-owner",
                    "principal_id": other_principal,
                }
            )
        )


def test_management_resources_revisions_and_commands_keep_complete_references(
    migrated_identity: MigrationEnvironment,
) -> None:
    state = migrated_identity
    metadata = MetaData()
    resources = Table("managed_resource", metadata, schema="identity", autoload_with=state.engine)
    revisions = Table("managed_revision", metadata, schema="identity", autoload_with=state.engine)
    commands = Table("management_command", metadata, schema="identity", autoload_with=state.engine)
    now, resource_id = datetime.now(UTC), uuid4()
    document = OrganizationView.model_validate(
        {
            "environment_id": state.environment_id,
            "organization_id": state.organization_id,
            "resource_id": resource_id,
            "version": "1",
            "created_by": state.principal_id,
            "created_at": now,
            "updated_at": now,
            "definition": {
                "name": "SIMULATED组织",
                "code": "SIMULATED-ORG",
                "kind": "DEPARTMENT",
                "parent_organization_id": None,
                "legal_entity_id": None,
                "region_ref": None,
                "owner_id": state.principal_id,
                "source": {
                    "source_system_id": uuid4(),
                    "external_id": "SIMULATED-HR-ORG",
                    "source_version": "SIMULATED-v1",
                    "source_record_ref": "SIMULATED-source:organization",
                },
            },
            "status": "Pending",
            "verification_ref": None,
        }
    ).model_dump(mode="json")
    identity = {
        "environment_id": state.environment_id,
        "organization_id": state.organization_id,
        "resource_id": resource_id,
    }
    resource = {
        **identity,
        "resource_kind": "organizations",
        "version": 1,
        "payload": document,
        "created_by": state.principal_id,
        "created_at": now,
        "updated_at": now,
    }
    revision = {
        **identity,
        "version": 1,
        "payload": document,
        "actor_id": state.principal_id,
        "operation_id": "createOrganization",
        "request_hash": parameter_digest(document),
        "created_at": now,
    }
    command = {
        **identity,
        "principal_id": state.principal_id,
        "operation_id": "createOrganization",
        "client_key": "SIMULATED-create-organization",
        "request_hash": parameter_digest(document),
        "result_version": 1,
        "created_at": now,
    }
    with state.engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_c03_runtime"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(state.environment_id)},
        )
        connection.execute(resources.insert().values(**resource))
        connection.execute(revisions.insert().values(**revision))
        connection.execute(commands.insert().values(**command))
        assert connection.execute(revisions.select()).mappings().one()["payload"] == document
    for table in (revisions, commands):
        with pytest.raises(DBAPIError), state.engine.begin() as connection:
            connection.execute(table.delete())
        with pytest.raises(DBAPIError), state.engine.begin() as connection:
            connection.execute(
                table.update().values(request_hash=parameter_digest({"changed": True}))
            )
    with pytest.raises(IntegrityError), state.engine.begin() as connection:
        connection.execute(
            commands.insert().values(
                **{**command, "client_key": "SIMULATED-wrong-version", "result_version": 2}
            )
        )
    with pytest.raises(IntegrityError), state.engine.begin() as connection:
        connection.execute(
            resources.insert().values(
                **{**resource, "resource_id": uuid4(), "payload": {**document, "version": "2"}}
            )
        )
    with state.engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_c03_runtime"))
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true)"),
            {"environment": str(uuid4())},
        )
        assert connection.execute(resources.select()).all() == []
