import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.contracts.registry import SchemaRegistry
from senly.runtime.queue import JobLease, RuntimeQueue
from senly.runtime.results import ResultStore, RunScope
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url


@pytest.fixture
def engine() -> Iterator[Engine]:
    database = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    yield database
    database.dispose()


def seed_job(engine: Engine) -> dict[str, UUID]:
    values = {
        "environment_id": uuid4(),
        "organization_id": uuid4(),
        "run_id": uuid4(),
        "step_id": uuid4(),
        "job_id": uuid4(),
        "principal_id": uuid4(),
        "application_id": uuid4(),
        "manifest_id": uuid4(),
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.run "
                "(environment_id, organization_id, run_id, initiator_id, executor_id, "
                "application_id, manifest_id, client_key, request_hash, status, deadline_at) "
                "VALUES (:environment_id, :organization_id, :run_id, :principal_id, "
                ":principal_id, :application_id, :manifest_id, 'simulation-request', "
                "repeat('a', 64), 'Running', CURRENT_TIMESTAMP + INTERVAL '1 hour')"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO runtime.step (environment_id, organization_id, run_id, step_id, "
                "node_key, activation_no, status) VALUES (:environment_id, :organization_id, "
                ":run_id, :step_id, 'simulation-node', 0, 'Ready')"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO runtime.job (environment_id, organization_id, run_id, step_id, "
                "job_id, queue, available_at, status) VALUES (:environment_id, :organization_id, "
                ":run_id, :step_id, :job_id, 'simulation-compute', CURRENT_TIMESTAMP, 'Ready')"
            ),
            values,
        )
    return values


def persist_result(engine: Engine, lease: JobLease, result_ref: UUID) -> None:
    root = Path(__file__).parents[3]
    documents = [
        json.loads((root / "design/lld" / name).read_text())
        for name in (
            "shared.schema.json",
            "core.schema.json",
            "runtime.schema.json",
            "tools.schema.json",
            "metering.schema.json",
        )
    ]
    schema_id = "urn:senly:lld:runtime:1.0.0#/$defs/StepResult"
    store = ResultStore(
        SchemaRegistry(documents[2], [documents[0], documents[1], *documents[3:]]),
        {schema_id: "1.0.0"},
    )
    scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
    from datetime import UTC, datetime

    with engine.begin() as connection:
        store.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="step",
            object_id=lease.step_id,
            version=lease.step_version + 1,
            schema_id=schema_id,
            schema_version="1.0.0",
            content={
                "schema_version": "1.0.0",
                **{key: str(value) for key, value in scope.parameters().items()},
                "step_id": str(lease.step_id),
                "node_key": "simulation-node",
                "activation_no": 0,
                "status": "Succeeded",
                "version": str(lease.step_version + 1),
                "result_ref": None,
                "blockers": [],
                "started_at": None,
                "finished_at": datetime.now(UTC).isoformat(),
                "error": None,
            },
        )


def test_ac_c03_parallel_claim_has_one_current_owner(engine: Engine) -> None:
    values = seed_job(engine)
    queue = RuntimeQueue(engine)

    def claim(_index: int) -> JobLease | None:
        return queue.claim(
            values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
        )

    with ThreadPoolExecutor(max_workers=2) as executors:
        results = list(executors.map(claim, range(2)))
    assert sum(item is not None for item in results) == 1
    with engine.connect() as connection:
        count = connection.scalar(
            text("SELECT count(*) FROM runtime.step_attempt WHERE job_id = :job_id"), values
        )
        assert count == 1


def test_ac_c03_expired_owner_cannot_renew_or_complete(engine: Engine) -> None:
    values = seed_job(engine)
    queue = RuntimeQueue(engine)
    original = queue.claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 1
    )
    assert original is not None
    time.sleep(1.1)
    recovered = queue.claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
    )
    assert recovered is not None
    assert recovered.fence == original.fence + 1
    with pytest.raises(ValueError, match="执行资格"):
        queue.renew(original, 60)
    with pytest.raises(ValueError, match="执行资格"):
        queue.complete(original, uuid4(), original.run_version)
    result_ref = uuid4()
    persist_result(engine, recovered, result_ref)
    event_id = queue.complete(recovered, result_ref, recovered.run_version)
    next_lease = queue.claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
    )
    assert next_lease is None
    engine.dispose()
    with engine.connect() as connection:
        step = connection.execute(
            text("SELECT status, result_ref FROM runtime.step WHERE step_id = :step_id"), values
        ).one()
        assert step.status == "Succeeded"
        assert step.result_ref == result_ref
        stored_event_id = connection.scalar(
            text("SELECT event_id FROM runtime.outbox WHERE event_id = :event_id"),
            {"event_id": event_id},
        )
        assert stored_event_id == event_id
        attempts = connection.execute(
            text("SELECT status FROM runtime.step_attempt WHERE job_id = :job_id ORDER BY fence"),
            values,
        )
        statuses = attempts.scalars().all()
        assert statuses == ["Expired", "Succeeded"]


def test_ac_c03_wrong_scope_cannot_claim_job(engine: Engine) -> None:
    values = seed_job(engine)
    lease = RuntimeQueue(engine).claim(
        values["environment_id"], uuid4(), "simulation-compute", uuid4(), 60
    )
    assert lease is None


def test_ac_c03_version_conflict_preserves_job_step_and_outbox(engine: Engine) -> None:
    values = seed_job(engine)
    queue = RuntimeQueue(engine)
    lease = queue.claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
    )
    assert lease is not None
    result_ref = uuid4()
    persist_result(engine, lease, result_ref)
    with pytest.raises(ValueError, match="Run版本"):
        queue.complete(lease, result_ref, lease.run_version + 1)
    with engine.connect() as connection:
        status = connection.scalar(
            text("SELECT status FROM runtime.step WHERE step_id = :step_id"), values
        )
        assert status == "Running"
        job_status = connection.scalar(
            text("SELECT status FROM runtime.job WHERE job_id = :job_id"), values
        )
        assert job_status == "Leased"
        count = connection.scalar(
            text("SELECT count(*) FROM runtime.outbox WHERE aggregate_id = :step_id"), values
        )
        assert count == 0
    renewed = queue.renew(lease, 120)
    assert renewed.lease_until >= lease.lease_until
    queue.complete(renewed, result_ref, lease.run_version)
    with pytest.raises(ValueError, match="执行资格"):
        queue.complete(renewed, uuid4(), lease.run_version)


@pytest.mark.parametrize("state", ["Unknown", "Cancelled", "Expired"])
def test_ac_c03_current_run_state_blocks_new_work(engine: Engine, state: str) -> None:
    values = seed_job(engine)
    queue = RuntimeQueue(engine)
    lease = queue.claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
    )
    assert lease is not None
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE runtime.run SET status = :status, version = version + 1, "
                "finished_at = CASE WHEN CAST(:status AS varchar(24)) = 'Unknown' "
                "THEN NULL ELSE statement_timestamp() END "
                "WHERE run_id = :run_id"
            ),
            {"status": state, "run_id": values["run_id"]},
        )
    with pytest.raises(ValueError, match="执行资格"):
        queue.renew(lease, 60)
    with pytest.raises(ValueError, match="执行资格"):
        queue.complete(lease, uuid4(), lease.run_version)


def test_ac_c03_rls_requires_transaction_scope_and_clears_after_commit(engine: Engine) -> None:
    values = seed_job(engine)
    runtime_url = make_url(os.environ["SENLY_TEST_DATABASE_URL"]).set(username="senly_c03_runtime")
    runtime_engine = create_engine(runtime_url, hide_parameters=True, pool_size=1, max_overflow=0)
    with runtime_engine.begin() as connection:
        permissions = connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert permissions.rolsuper is permissions.rolbypassrls is False
        count = connection.scalar(text("SELECT count(*) FROM runtime.run"))
        assert count == 0
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :environment_id, true), "
                "set_config('senly.organization_id', :organization_id, true)"
            ),
            {name: str(values[name]) for name in ("environment_id", "organization_id")},
        )
        count = connection.scalar(text("SELECT count(*) FROM runtime.run"))
        assert count == 1
    with runtime_engine.begin() as connection:
        assert connection.scalar(text("SELECT count(*) FROM runtime.run")) == 0
    lease = RuntimeQueue(runtime_engine).claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
    )
    assert lease is not None
    result_ref = uuid4()
    persist_result(engine, lease, result_ref)
    RuntimeQueue(runtime_engine).complete(lease, result_ref, lease.run_version)
    runtime_engine.dispose()


def test_ac_c03_worker_process_termination_recovers_original_job(engine: Engine) -> None:
    values = seed_job(engine)
    command = [
        sys.executable,
        str(Path(__file__).with_name("worker_probe.py")),
        str(values["environment_id"]),
        str(values["organization_id"]),
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as worker:
        assert worker.stdout is not None
        original = JobLease.model_validate_json(worker.stdout.readline())
        worker.terminate()
        worker.wait(timeout=10)
    with engine.begin() as connection:
        persisted = connection.execute(
            text(
                "SELECT j.lease_until, j.fence, j.status AS job_status, "
                "s.status AS step_status, r.status AS run_status, "
                "r.deadline_at > statement_timestamp() AS before_deadline, "
                "EXTRACT(EPOCH FROM (j.lease_until - statement_timestamp())) AS seconds_remaining "
                "FROM runtime.job j JOIN runtime.step s "
                "USING(environment_id,organization_id,run_id,step_id) "
                "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                "WHERE j.environment_id=:environment_id AND j.organization_id=:organization_id "
                "AND j.run_id=:run_id AND j.job_id=:job_id"
            ),
            original.model_dump(),
        ).one()
        assert persisted.lease_until == original.lease_until
        assert persisted.fence == original.fence
        assert (persisted.job_status, persisted.step_status, persisted.run_status) == (
            "Leased",
            "Running",
            "Running",
        )
        assert persisted.before_deadline
        seconds_remaining = max(0.0, float(persisted.seconds_remaining))
    time.sleep(seconds_remaining + 0.02)
    with engine.begin() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT lease_until <= statement_timestamp() FROM runtime.job "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND job_id=:job_id"
                ),
                original.model_dump(),
            )
            is True
        )
    queue = RuntimeQueue(engine)
    recovered = queue.claim(
        values["environment_id"], values["organization_id"], "simulation-compute", uuid4(), 60
    )
    assert recovered is not None
    assert recovered.job_id == original.job_id
    assert recovered.fence == original.fence + 1
    with pytest.raises(ValueError, match="执行资格"):
        queue.complete(original, uuid4(), original.run_version)
    result_ref = uuid4()
    persist_result(engine, recovered, result_ref)
    queue.complete(recovered, result_ref, recovered.run_version)
