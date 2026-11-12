import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError


@pytest.fixture
def engine() -> Iterator[Engine]:
    database = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    yield database
    database.dispose()


def test_ac_c03_migrated_runtime_tables_survive_reconnection(engine: Engine) -> None:
    assert engine.dialect.name == "postgresql"
    expected = {"run", "step", "job", "step_attempt", "outbox", "inbox"}
    assert expected <= set(inspect(engine).get_table_names(schema="runtime"))
    engine.dispose()
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) is not None
        assert 180000 <= int(connection.scalar(text("SHOW server_version_num"))) < 190000


def test_ac_c03_step_composite_reference_rejects_other_organization(engine: Engine) -> None:
    environment_id, organization_id, run_id = uuid4(), uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.run "
                "(environment_id, organization_id, run_id, initiator_id, executor_id, "
                "application_id, manifest_id, client_key, request_hash, status, deadline_at) "
                "VALUES (:environment_id, :organization_id, :run_id, :principal_id, "
                ":principal_id, :application_id, :manifest_id, :client_key, :request_hash, "
                "'Created', CURRENT_TIMESTAMP + INTERVAL '1 hour')"
            ),
            {
                "environment_id": environment_id,
                "organization_id": organization_id,
                "run_id": run_id,
                "principal_id": uuid4(),
                "application_id": uuid4(),
                "manifest_id": uuid4(),
                "client_key": str(uuid4()),
                "request_hash": "a" * 64,
            },
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.step "
                "(environment_id, organization_id, run_id, step_id, node_key, "
                "activation_no, status) "
                "VALUES (:environment_id, :organization_id, :run_id, :step_id, "
                "'simulation-node', 0, 'Ready')"
            ),
            {
                "environment_id": environment_id,
                "organization_id": uuid4(),
                "run_id": run_id,
                "step_id": uuid4(),
            },
        )


def test_ac_c03_job_and_attempt_constraints_preserve_full_scope(engine: Engine) -> None:
    inspector = inspect(engine)
    job_references = inspector.get_foreign_keys("job", schema="runtime")
    assert any(
        item["constrained_columns"] == ["environment_id", "organization_id", "run_id", "step_id"]
        and item["referred_table"] == "step"
        for item in job_references
    )
    attempt_references = inspector.get_foreign_keys("step_attempt", schema="runtime")
    assert any(
        item["constrained_columns"] == ["environment_id", "organization_id", "job_id"]
        and item["referred_table"] == "job"
        for item in attempt_references
    )
    assert inspector.get_check_constraints("job", schema="runtime")
