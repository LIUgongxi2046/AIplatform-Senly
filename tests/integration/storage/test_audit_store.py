import json
import os
from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from senly.contracts.registry import SchemaRegistry
from senly.governance.audit import AuditConflict, AuditEventDraft, AuditNotFound, AuditStore
from senly.identity.models import TrustedExecutionContext
from sqlalchemy import MetaData, Table, create_engine, null, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError, IntegrityError
from test_runtime_queue import seed_job


@dataclass(frozen=True)
class AuditEnvironment:
    engine: Engine
    store: AuditStore
    context: TrustedExecutionContext
    run_id: UUID
    step_id: UUID


@pytest.fixture
def audit_environment() -> Iterator[AuditEnvironment]:
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    values = seed_job(engine)
    now = datetime.now(UTC)
    principal = Table("principal", MetaData(), schema="identity", autoload_with=engine)
    with engine.begin() as connection:
        connection.execute(
            principal.insert().values(
                environment_id=values["environment_id"],
                principal_id=values["principal_id"],
                issuer="https://simulated-audit.example",
                subject=str(values["principal_id"]),
                kind="EMPLOYEE",
                display_name="SIMULATED审计员工",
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
        connection.execute(text("GRANT USAGE ON SCHEMA governance,identity TO senly_c03_runtime"))
        connection.execute(
            text("GRANT SELECT,INSERT ON governance.audit_event TO senly_c03_runtime")
        )
        connection.execute(
            text("GRANT SELECT,INSERT,UPDATE ON governance.audit_sequence TO senly_c03_runtime")
        )
        connection.execute(
            text("GRANT SELECT,INSERT ON identity.employee_identity TO senly_c03_runtime")
        )
    context = TrustedExecutionContext(
        environment_id=values["environment_id"],
        organization_id=values["organization_id"],
        resource_id=values["principal_id"],
        action="identity_mapping.update",
        purpose="SIMULATED-C03-audit",
        initiator_id=values["principal_id"],
        executor_id=values["principal_id"],
        department_id=None,
        responsible_employee_id=None,
        cost_center_id=None,
        budget_scope_id=None,
        delegation_id=None,
        delegation_approval_ref=None,
        grant_id=uuid4(),
        approval_ref=uuid4(),
        policy_version="1",
        initiator_policy_version="1",
        checked_at=now,
    )
    root = Path(__file__).parents[3]
    schemas = SchemaRegistry(
        json.loads((root / "design/lld/governance.schema.json").read_text()),
        [
            json.loads((root / f"design/lld/{name}.schema.json").read_text())
            for name in ("shared", "core")
        ],
    )
    yield AuditEnvironment(
        engine, AuditStore(schemas), context, values["run_id"], values["step_id"]
    )
    engine.dispose()


@contextmanager
def audit_connection(state: AuditEnvironment) -> Generator[Connection]:
    with state.engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_c03_runtime"))
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(state.context.environment_id),
                "organization": str(state.context.organization_id),
            },
        )
        role = connection.execute(
            text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).one()
        assert not role.rolsuper and not role.rolbypassrls
        yield connection


def draft(state: AuditEnvironment) -> AuditEventDraft:
    return AuditEventDraft.model_validate(
        {
            "event_id": uuid4(),
            "resource_id": state.context.resource_id,
            "event_type": "identity.principal.observed",
            "run_id": None,
            "step_id": None,
            "trace_id": None,
            "span_id": None,
            "parent_span_id": None,
            "occurred_at": datetime.now(UTC),
            "object_ref": "urn:senly:principal:" + str(state.context.resource_id),
            "object_version": "1",
            "outcome": "Succeeded",
            "evidence_refs": [],
            "retention_policy_id": uuid4(),
            "correction_of": None,
            "correction_reason": None,
            "integrity_state": "Complete",
        }
    )


def test_audit_append_is_durable_idempotent_and_scope_bound(
    audit_environment: AuditEnvironment,
) -> None:
    state, event = audit_environment, draft(audit_environment)
    with audit_connection(state) as connection:
        first = state.store.append(connection, state.context, event)
    assert first.sequence == "1" and first.version == "1"
    assert first.actor_id == state.context.executor_id
    with audit_connection(state) as connection:
        assert state.store.get(connection, state.context, first.event_id) == first
        assert state.store.append(connection, state.context, event) == first
    changed = AuditEventDraft.model_validate({**event.model_dump(), "outcome": "Unknown"})
    with pytest.raises(AuditConflict), audit_connection(state) as connection:
        state.store.append(connection, state.context, changed)
    with audit_connection(state) as connection:
        second = state.store.append(connection, state.context, draft(state))
        assert second.sequence == "2"
    for field in ("environment_id", "organization_id"):
        other = TrustedExecutionContext.model_validate(
            {**state.context.model_dump(), field: uuid4()}
        )
        with pytest.raises(AuditNotFound), audit_connection(state) as connection:
            state.store.get(connection, other, first.event_id)


def test_same_object_concurrent_audit_events_receive_unique_sequences(
    audit_environment: AuditEnvironment,
) -> None:
    state = audit_environment
    ready = Barrier(4)

    def append(index: int) -> str:
        event = draft(state)
        ready.wait()
        with audit_connection(state) as connection:
            return state.store.append(connection, state.context, event).sequence

    with ThreadPoolExecutor(max_workers=4) as executor:
        sequences = list(executor.map(append, range(4)))
    assert sorted(int(value) for value in sequences) == [1, 2, 3, 4]


def test_identity_write_and_audit_append_commit_in_the_same_transaction(
    audit_environment: AuditEnvironment,
) -> None:
    state, event = audit_environment, draft(audit_environment)
    employee = Table("employee_identity", MetaData(), schema="identity", autoload_with=state.engine)
    link = {
        "environment_id": state.context.environment_id,
        "source_system_id": uuid4(),
        "employee_id": "SIMULATED-AUDIT-HR-001",
        "principal_id": state.context.executor_id,
    }
    with (
        pytest.raises(RuntimeError, match="SIMULATED事务终止"),
        audit_connection(state) as connection,
    ):
        connection.execute(employee.insert().values(**link))
        state.store.append(connection, state.context, event)
        raise RuntimeError("SIMULATED事务终止")
    with audit_connection(state) as connection:
        assert connection.execute(employee.select()).all() == []
        with pytest.raises(AuditNotFound):
            state.store.get(connection, state.context, event.event_id)
        connection.execute(employee.insert().values(**link))
        committed = state.store.append(connection, state.context, event)
        assert committed.sequence == "1"
    with audit_connection(state) as connection:
        assert (
            connection.execute(employee.select()).mappings().one()["principal_id"]
            == link["principal_id"]
        )
        assert state.store.get(connection, state.context, event.event_id) == committed


def test_audit_corrections_append_and_original_records_reject_mutation(
    audit_environment: AuditEnvironment,
) -> None:
    state, event = audit_environment, draft(audit_environment)
    with audit_connection(state) as connection:
        first = state.store.append(connection, state.context, event)
    correction = AuditEventDraft.model_validate(
        {
            **event.model_dump(),
            "event_id": uuid4(),
            "correction_of": first.event_id,
            "correction_reason": "SIMULATED补充来源依据",
            "evidence_refs": ["urn:senly:run:" + str(state.run_id)],
        }
    )
    with audit_connection(state) as connection:
        changed = state.store.append(connection, state.context, correction)
        assert changed.sequence == "2" and changed.correction_of == first.event_id
        assert state.store.get(connection, state.context, first.event_id) == first
    for statement in (
        "UPDATE governance.audit_event SET outcome='Failed' WHERE event_id=:event",
        "DELETE FROM governance.audit_event WHERE event_id=:event",
    ):
        with pytest.raises(DBAPIError), state.engine.begin() as connection:
            connection.execute(text(statement), {"event": first.event_id})


def test_audit_requires_original_run_step_scope_and_caller_transaction(
    audit_environment: AuditEnvironment,
) -> None:
    state = audit_environment
    event = AuditEventDraft.model_validate(
        {**draft(state).model_dump(), "run_id": state.run_id, "step_id": state.step_id}
    )
    with audit_connection(state) as connection:
        stored = state.store.append(connection, state.context, event)
        assert stored.run_id == state.run_id and stored.step_id == state.step_id
    other = seed_job(state.engine)
    wrong = AuditEventDraft.model_validate(
        {**event.model_dump(), "event_id": uuid4(), "step_id": other["step_id"]}
    )
    with pytest.raises(IntegrityError), audit_connection(state) as connection:
        state.store.append(connection, state.context, wrong)
    with state.engine.connect() as connection, pytest.raises(ValueError, match="事务"):
        state.store.append(connection, state.context, draft(state))


def test_full_length_unicode_object_reference_keeps_its_own_sequence(
    audit_environment: AuditEnvironment,
) -> None:
    state = audit_environment
    reference = "模拟" + "".join(uuid4().hex for _ in range(125))[:3998]
    event = AuditEventDraft.model_validate({**draft(state).model_dump(), "object_ref": reference})
    with audit_connection(state) as connection:
        first = state.store.append(connection, state.context, event)
        assert first.object_ref == reference and len(first.object_ref) == 4000
        assert first.sequence == "1"
    following = AuditEventDraft.model_validate({**event.model_dump(), "event_id": uuid4()})
    with audit_connection(state) as connection:
        second = state.store.append(connection, state.context, following)
        assert second.sequence == "2"
        assert state.store.get(connection, state.context, first.event_id).object_ref == reference
