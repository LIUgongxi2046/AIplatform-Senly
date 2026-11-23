import os
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege
from sqlalchemy import MetaData, Table, create_engine, inspect, null, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError

from deploy.database import ManagedPostgres, require_success
from deploy.evidence import RecordedCommand, record_command

ROOT = Path(__file__).resolve().parents[3]
TABLES = (
    "business_case",
    "work_item",
    "handoff",
    "case_run",
    "resource_revision",
    "command",
    "business_event",
    "notification_outbox",
    "work_dependency",
)


@pytest.fixture(scope="module")
def case_database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    output = tmp_path_factory.mktemp("case-database")
    environment = dict(os.environ)

    def record(name: str, command: tuple[str, ...]) -> RecordedCommand:
        return record_command(ROOT, output, name, command, environment)

    database = ManagedPostgres(ROOT, output, uuid4(), record)
    try:
        database.start()
        url = database.url(database.admin)
        environment["SENLY_DATABASE_URL"] = url.render_as_string(hide_password=False)
        require_success(record("migrate", (sys.executable, "-m", "alembic", "upgrade", "head")))
        engine = create_engine(url, hide_parameters=True)
        try:
            with engine.begin() as connection:
                connection.exec_driver_sql((ROOT / "deploy/roles/fr30-cases.sql").read_text())
            yield engine
        finally:
            engine.dispose()
    finally:
        database.stop()


def test_case_storage_contains_all_persistent_workflow_relations(case_database: Engine) -> None:
    assert set(TABLES).issubset(inspect(case_database).get_table_names(schema="cases"))


def test_case_storage_enforces_scope_on_every_relation(case_database: Engine) -> None:
    with case_database.connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,"
                    "EXISTS(SELECT 1 FROM pg_policy p WHERE p.polrelid=c.oid) AS policy "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname='cases' AND c.relkind='r'"
                )
            )
            .mappings()
            .all()
        )
    assert {row["relname"] for row in rows} == set(TABLES)
    assert all(
        row["relrowsecurity"] and row["relforcerowsecurity"] and row["policy"] for row in rows
    )


def test_case_role_reads_required_identity_columns_and_rejects_csrf_digest(
    case_database: Engine,
) -> None:
    role = create_engine(case_database.url.set(username="senly_fr30_cases"), hide_parameters=True)
    try:
        with role.connect() as connection:
            connection.execute(
                text(
                    "SELECT environment_id,session_digest,principal_id,authentication_version,"
                    "expires_at,revoked_at FROM identity.session LIMIT 0"
                )
            )
            connection.execute(
                text(
                    "SELECT environment_id,issuer,token_digest FROM identity.revoked_token LIMIT 0"
                )
            )
        for statement in (
            "SELECT csrf_digest FROM identity.session LIMIT 0",
            "SELECT * FROM identity.session LIMIT 0",
        ):
            with pytest.raises(DBAPIError) as denied:
                with role.connect() as connection:
                    connection.execute(text(statement))
            assert isinstance(denied.value.orig, InsufficientPrivilege)
    finally:
        role.dispose()


def test_case_links_bind_full_scope_and_original_run(case_database: Engine) -> None:
    schema = inspect(case_database)
    for name in ("work_item", "handoff", "case_run", "work_dependency"):
        constraints = schema.get_foreign_keys(name, schema="cases")
        assert any(
            row["referred_schema"] == "cases"
            and row["referred_table"] == "business_case"
            and row["constrained_columns"][:3] == ["environment_id", "organization_id", "case_id"]
            for row in constraints
        )
    assert any(
        row["referred_schema"] == "runtime"
        and row["referred_table"] == "run"
        and row["constrained_columns"] == ["environment_id", "organization_id", "run_id"]
        for row in schema.get_foreign_keys("case_run", schema="cases")
    )


def test_case_role_reads_current_scope_and_rejects_foreign_writes(case_database: Engine) -> None:
    metadata = MetaData()
    principal = Table("principal", metadata, schema="identity", autoload_with=case_database)
    business_case = Table("business_case", metadata, schema="cases", autoload_with=case_database)
    environment, organization, employee, case_id = uuid4(), uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    with case_database.begin() as connection:
        connection.execute(
            principal.insert().values(
                environment_id=environment,
                principal_id=employee,
                issuer="https://simulated-cases.localhost",
                subject=str(employee),
                kind="EMPLOYEE",
                display_name="SIMULATED事项员工",
                status="Active",
                enabled=True,
                authentication_version=1,
                tokens_valid_after=now,
                allowed_client_ids=["SIMULATED-FR30"],
                policy_version=1,
                service_ownership=null(),
                delegations=[],
            )
        )
    values = {
        "environment_id": environment,
        "organization_id": organization,
        "case_id": case_id,
        "version": 1,
        "created_at": now,
        "created_by": employee,
        "updated_at": now,
        "case_type": "SIMULATED-coordination",
        "business_key": str(uuid4()),
        "title": "SIMULATED事项",
        "purpose": "SIMULATED-FR30",
        "owner_id": employee,
        "status": "AwaitingReceipt",
        "priority": "Normal",
        "deadline_at": now + timedelta(days=1),
        "authority": "PLATFORM_CASE",
        "source_system_id": None,
        "external_case_id": None,
        "business_state": {
            "authority": "PLATFORM_CASE",
            "object_id": str(case_id),
            "state": "AwaitingReceipt",
            "version": "1",
            "evidence_refs": ["urn:senly:simulation:cases:source:1"],
            "not_applicable_reason": None,
        },
        "completion_rule_id": uuid4(),
        "rule_version": 1,
        "source_refs": ["urn:senly:simulation:cases:source:1"],
    }
    role = create_engine(case_database.url.set(username="senly_fr30_cases"), hide_parameters=True)
    scope_sql = text(
        "SELECT set_config('senly.environment_id',:environment,true),"
        "set_config('senly.organization_id',:organization,true)"
    )
    scope = {"environment": str(environment), "organization": str(organization)}
    try:
        with role.begin() as connection:
            assert not any(
                connection.execute(
                    text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
                ).one()
            )
            connection.execute(scope_sql, scope)
            connection.execute(business_case.insert().values(**values))
            assert connection.execute(business_case.select()).mappings().one()["case_id"] == case_id
        with role.begin() as connection:
            assert connection.execute(business_case.select()).first() is None
            connection.execute(scope_sql, {**scope, "organization": str(uuid4())})
            assert connection.execute(business_case.select()).first() is None
        with pytest.raises(DBAPIError) as denied:
            with role.begin() as connection:
                connection.execute(scope_sql, scope)
                connection.execute(
                    business_case.insert().values(
                        **{**values, "case_id": uuid4(), "organization_id": uuid4()}
                    )
                )
        assert isinstance(denied.value.orig, InsufficientPrivilege)
        work_item = Table("work_item", metadata, schema="cases", autoload_with=case_database)
        item = {
            "environment_id": environment,
            "organization_id": organization,
            "work_item_id": uuid4(),
            "case_id": case_id,
            "owner_id": employee,
            "created_at": now,
            "created_by": employee,
            "updated_at": now,
            "version": 1,
            "title": "SIMULATED岗位任务",
            "status": "AwaitingReceipt",
            "required": True,
            "deadline_at": now + timedelta(days=1),
        }
        with pytest.raises(IntegrityError) as foreign_case:
            with role.begin() as connection:
                connection.execute(scope_sql, scope)
                connection.execute(work_item.insert().values(**{**item, "case_id": uuid4()}))
        assert isinstance(foreign_case.value.orig, ForeignKeyViolation)
        with pytest.raises(IntegrityError) as missing_result:
            with role.begin() as connection:
                connection.execute(scope_sql, scope)
                connection.execute(
                    work_item.insert().values(
                        **{
                            **item,
                            "status": "Completed",
                            "receipt_ref": uuid4(),
                            "result_ref": None,
                        }
                    )
                )
        assert isinstance(missing_result.value.orig, CheckViolation)
        with role.begin() as connection:
            connection.execute(scope_sql, scope)
            connection.execute(work_item.insert().values(**item))
            assert (
                connection.execute(work_item.select()).mappings().one()["status"]
                == "AwaitingReceipt"
            )
    finally:
        role.dispose()
