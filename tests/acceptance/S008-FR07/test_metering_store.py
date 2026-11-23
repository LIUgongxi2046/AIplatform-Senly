import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from senly.contracts.metering_models import (
    MeteringUsageCategory,
    MeteringUsageRole,
    MeteringUsageState,
)
from senly.metering.budget import BudgetExceeded
from senly.metering.models import (
    BudgetDefinition,
    CallPreparation,
    HistoricalAttribution,
    NativeMeasurement,
    PriceDefinition,
    PriceRate,
    UsageEvidence,
)
from senly.metering.store import MeteringStore
from senly.runtime.queue import JobLease, RuntimeQueue
from senly.runtime.results import RunScope, set_scope
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.integration.storage.test_runtime_queue import seed_job


@pytest.fixture
def engine() -> Iterator[Engine]:
    database = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    yield database
    database.dispose()


def accounting_scenario(
    engine: Engine, *, root_limit: str = "10", leaf_limit: str = "10"
) -> tuple[MeteringStore, RunScope, JobLease, CallPreparation, UUID, UUID]:
    captured = datetime.now(UTC)
    values = seed_job(engine)
    scope = RunScope(values["environment_id"], values["organization_id"], values["run_id"])
    queue = RuntimeQueue(engine)
    store = MeteringStore()
    root, leaf, tariff = uuid4(), uuid4(), uuid4()
    lease = queue.claim(
        scope.environment_id, scope.organization_id, "simulation-compute", uuid4(), 600
    )
    assert lease is not None
    with engine.begin() as connection:
        for scope_id, parent, limit in ((root, None, root_limit), (leaf, root, leaf_limit)):
            store.create_budget(
                connection,
                scope,
                BudgetDefinition(
                    scope_id=scope_id,
                    parent_scope_id=parent,
                    currency="CNY",
                    limit_amount=Decimal(limit),
                    confirmed_amount=Decimal(0),
                    reserved_amount=Decimal(0),
                    valid_from=captured - timedelta(days=1),
                    valid_until=captured + timedelta(days=1),
                    approval_ref=uuid4(),
                ),
                values["principal_id"],
                "SIMULATED预算批准",
            )
        store.register_price(
            connection,
            scope,
            PriceDefinition(
                pricing_version=tariff,
                currency="CNY",
                source_ref=uuid4(),
                source_version="SIMULATED-tariff-1",
                usage_mapping_ref=uuid4(),
                rates=(
                    PriceRate(
                        source_field="input_tokens",
                        native_unit="token",
                        unit_amount=Decimal("1"),
                        unit_quantity=Decimal("1"),
                    ),
                ),
                rounding="ROUND_HALF_EVEN",
            ),
        )
        store.bind_run(
            connection,
            scope,
            leaf,
            HistoricalAttribution(
                organization_snapshot_ref=uuid4(),
                initiator_id=values["principal_id"],
                principal_kind="EMPLOYEE",
                membership_id=None,
                position_id=None,
                department_id=None,
                responsible_employee_id=None,
                cost_center_id=None,
                source_ref=uuid4(),
                source_version="SIMULATED-identity-1",
                captured_at=captured,
            ),
        )
    request = CallPreparation(
        call_id=uuid4(),
        run_id=scope.run_id,
        step_id=lease.step_id,
        invocation_key="SIMULATED-model-slot",
        request_hash="a" * 64,
        original_call_id=None,
        executor_id=values["principal_id"],
        model_id=uuid4(),
        model_revision=1,
        model_version="SIMULATED-model-1",
        pricing_version=tariff,
        trace_id=uuid4(),
        span_id=uuid4(),
        configuration={"mode": "SIMULATED"},
        native_unit="token",
        currency="CNY",
        reservation_amount=Decimal("4"),
    )
    return store, scope, lease, request, root, leaf


def balances(engine: Engine, scope: RunScope) -> dict[UUID, tuple[Decimal, Decimal]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT scope_id,confirmed_amount,reserved_amount FROM metering.budget_scope "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id"
            ),
            scope.parameters(),
        ).mappings()
        return {row["scope_id"]: (row["confirmed_amount"], row["reserved_amount"]) for row in rows}


def evidence(
    request: CallPreparation,
    *,
    source_key: str = "SIMULATED-usage-1",
    kind: str = "USAGE",
    actual: str | None = None,
    state: str = "Known",
    send: str = "Sent",
    quantity: str | None = "3",
) -> UsageEvidence:
    return UsageEvidence.model_validate(
        {
            "source_key": source_key,
            "kind": kind,
            "evidence_ref": str(uuid4()),
            "actor_id": str(request.executor_id),
            "reason": "SIMULATED原请求核对依据",
            "provider_request_id": f"SIMULATED-{request.call_id}" if send == "Sent" else None,
            "send_state": send,
            "usage_state": state,
            "native_usage": [
                NativeMeasurement(
                    source_field="input_tokens",
                    native_unit="token",
                    quantity=quantity,
                    state=(
                        MeteringUsageState.Known
                        if quantity is not None
                        else MeteringUsageState.Unknown
                    ),
                    included_in=[],
                    category=MeteringUsageCategory.INPUT,
                    accounting_role=MeteringUsageRole.INDEPENDENT,
                    evidence_ref="SIMULATED-native-usage",
                    reason=None if quantity is not None else "SIMULATED原响应未返回用量",
                ).model_dump(mode="json")
            ],
            "input_units": quantity,
            "output_units": None,
            "actual_amount": actual,
            "currency": "CNY",
            "raw_usage": {"mode": "SIMULATED", "input_tokens": quantity},
            "settlement_amount": None,
        }
    )


def test_reservation_is_atomic_for_every_parent_and_child_budget(engine: Engine) -> None:
    store, scope, _, request, root, leaf = accounting_scenario(
        engine, root_limit="3", leaf_limit="100"
    )
    with pytest.raises(BudgetExceeded), engine.begin() as connection:
        store.prepare(connection, scope, request)
    assert balances(engine, scope) == {
        root: (Decimal(0), Decimal(0)),
        leaf: (Decimal(0), Decimal(0)),
    }
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM metering.model_call WHERE run_id=:run_id"),
                scope.parameters(),
            )
            == 0
        )


def test_repeat_invocation_preserves_original_call_and_reserves_only_once(engine: Engine) -> None:
    store, scope, _, request, root, leaf = accounting_scenario(engine)
    with engine.begin() as connection:
        first = store.prepare(connection, scope, request)
    retry = request.model_copy(update={"call_id": uuid4()})
    with engine.begin() as connection:
        second = store.prepare(connection, scope, retry)
    assert first["call_id"] == second["call_id"] == request.call_id
    assert balances(engine, scope) == {
        root: (Decimal(0), Decimal(4)),
        leaf: (Decimal(0), Decimal(4)),
    }
    with pytest.raises(ValueError, match="其他请求"), engine.begin() as connection:
        store.prepare(connection, scope, retry.model_copy(update={"request_hash": "b" * 64}))


def test_sending_is_durable_and_cannot_grant_a_second_send(engine: Engine) -> None:
    store, scope, _, request, _, _ = accounting_scenario(engine)
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
    with engine.begin() as connection:
        sending = store.begin_send(connection, scope, request.call_id)
    engine.dispose()
    with engine.connect() as connection:
        assert store.call(connection, scope, request.call_id)["send_state"] == "Sending"
    assert sending["sending_at"] is not None
    with pytest.raises(ValueError, match="发送边界"), engine.begin() as connection:
        store.begin_send(connection, scope, request.call_id)


def test_unknown_send_and_usage_keep_open_reservations(engine: Engine) -> None:
    store, scope, _, request, root, leaf = accounting_scenario(engine)
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
        sending = store.begin_send(connection, scope, request.call_id)
    with engine.begin() as connection:
        unknown = store.mark_send_unknown(connection, scope, request.call_id, sending["version"])
    assert unknown["actual_amount"] is None and unknown["usage_state"] == "Unknown"
    assert balances(engine, scope) == {
        root: (Decimal(0), Decimal(4)),
        leaf: (Decimal(0), Decimal(4)),
    }
    with engine.begin() as connection:
        current = store.apply_evidence(
            connection, scope, request.call_id, evidence(request, quantity=None, state="Unknown"), 0
        )
    assert current["send_state"] == "Sent" and current["actual_amount"] is None
    assert balances(engine, scope)[leaf] == (Decimal(0), Decimal(4))
    with pytest.raises(PermissionError), engine.begin() as connection:
        store.prepare(
            connection,
            scope,
            request.model_copy(
                update={
                    "call_id": uuid4(),
                    "invocation_key": "SIMULATED-explicit-resend",
                    "original_call_id": request.call_id,
                }
            ),
        )


def test_real_usage_then_bill_corrections_settle_once_and_allow_actual_overrun(
    engine: Engine,
) -> None:
    store, scope, _, request, root, leaf = accounting_scenario(engine, leaf_limit="5")
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
        store.begin_send(connection, scope, request.call_id)
    usage = evidence(request)
    with engine.begin() as connection:
        known = store.apply_evidence(connection, scope, request.call_id, usage, 0)
    assert known["actual_amount"] == Decimal(3) and known["usage_state"] == "Known"
    assert balances(engine, scope) == {
        root: (Decimal(3), Decimal(0)),
        leaf: (Decimal(3), Decimal(0)),
    }
    with engine.begin() as connection:
        repeated = store.apply_evidence(connection, scope, request.call_id, usage, 0)
    assert repeated["version"] == known["version"]
    bill = evidence(
        request, source_key="SIMULATED-bill-1", kind="BILL", actual="7", state="Reconciled"
    )
    with engine.begin() as connection:
        settled = store.apply_evidence(connection, scope, request.call_id, bill, 1)
    assert settled["actual_amount"] == Decimal(7)
    assert balances(engine, scope) == {
        root: (Decimal(7), Decimal(0)),
        leaf: (Decimal(7), Decimal(0)),
    }
    with pytest.raises(BudgetExceeded), engine.begin() as connection:
        store.prepare(
            connection,
            scope,
            request.model_copy(
                update={
                    "call_id": uuid4(),
                    "invocation_key": "SIMULATED-new-call",
                    "reservation_amount": Decimal("0.01"),
                }
            ),
        )
    correction = evidence(
        request, source_key="SIMULATED-bill-2", kind="BILL", actual="2", state="Reconciled"
    )
    with engine.begin() as connection:
        corrected = store.apply_evidence(connection, scope, request.call_id, correction, 2)
    assert corrected["usage_version"] == 3
    assert balances(engine, scope) == {
        root: (Decimal(2), Decimal(0)),
        leaf: (Decimal(2), Decimal(0)),
    }
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM metering.usage_record WHERE call_id=:call"),
                {"call": request.call_id},
            )
            == 3
        )
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(
            text("UPDATE metering.usage_record SET reason='changed' WHERE call_id=:call"),
            {"call": request.call_id},
        )


def test_concurrent_reservations_are_serialized_by_database_budget_locks(engine: Engine) -> None:
    store, scope, lease, request, root, leaf = accounting_scenario(engine, root_limit="5")
    child_scope = RunScope(scope.environment_id, scope.organization_id, uuid4())
    child_step = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runtime.run(environment_id,organization_id,run_id,initiator_id,"
                "executor_id,application_id,manifest_id,client_key,request_hash,status,deadline_at,"
                "parent_run_id) SELECT environment_id,organization_id,:child,initiator_id,"
                "executor_id,application_id,manifest_id,:key,request_hash,'Running',deadline_at,"
                "run_id FROM runtime.run WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id"
            ),
            {**scope.parameters(), "child": child_scope.run_id, "key": str(uuid4())},
        )
        connection.execute(
            text(
                "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                "node_key,activation_no,status) VALUES(:environment_id,:organization_id,:run_id,"
                ":step,'SIMULATED-child-model',0,'Running')"
            ),
            {**child_scope.parameters(), "step": child_step},
        )
        attribution = connection.execute(
            text("SELECT attribution FROM metering.run_account WHERE run_id=:run_id"),
            scope.parameters(),
        ).scalar_one()
        store.bind_run(
            connection, child_scope, leaf, HistoricalAttribution.model_validate(attribution)
        )
    barrier = Barrier(2)

    def reserve(index: int) -> UUID | str:
        current_scope = scope if index == 0 else child_scope
        current_step = lease.step_id if index == 0 else child_step
        candidate = request.model_copy(
            update={
                "call_id": uuid4(),
                "invocation_key": f"SIMULATED-parallel-{index}",
                "run_id": current_scope.run_id,
                "step_id": current_step,
            }
        )
        barrier.wait(timeout=10)
        with engine.begin() as connection:
            store.prepare(connection, current_scope, candidate)
        return candidate.call_id

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(reserve, index) for index in range(2)]
    errors = [future.exception() for future in futures]
    assert sum(error is None for error in errors) == 1
    assert sum(isinstance(error, BudgetExceeded) for error in errors) == 1
    assert balances(engine, scope) == {
        root: (Decimal(0), Decimal(4)),
        leaf: (Decimal(0), Decimal(4)),
    }


def test_call_step_must_belong_to_the_original_run(engine: Engine) -> None:
    store, scope, _, request, _, _ = accounting_scenario(engine)
    other = seed_job(engine)
    with pytest.raises(IntegrityError), engine.begin() as connection:
        store.prepare(connection, scope, request.model_copy(update={"step_id": other["step_id"]}))
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
    with (
        pytest.raises(DBAPIError, match="Immutable original model call identity"),
        engine.begin() as connection,
    ):
        connection.execute(
            text("UPDATE metering.model_call SET step_id=:step WHERE call_id=:call"),
            {"step": other["step_id"], "call": request.call_id},
        )


def test_budget_responsibility_decision_preserves_unknown_actual_usage(engine: Engine) -> None:
    store, scope, _, request, root, leaf = accounting_scenario(engine)
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
        sending = store.begin_send(connection, scope, request.call_id)
        store.mark_send_unknown(connection, scope, request.call_id, sending["version"])
    original = evidence(request, state="Unknown", send="SendUnknown", quantity=None)
    decision = UsageEvidence.model_validate(
        {
            **original.model_dump(),
            "kind": "DECISION",
            "settlement_amount": Decimal("2"),
            "source_key": "SIMULATED-approved-responsibility-decision",
        }
    )
    with engine.begin() as connection:
        decided = store.apply_evidence(connection, scope, request.call_id, decision, 0)
    assert decided["actual_amount"] is None
    assert decided["usage_state"] == "Unknown" and decided["send_state"] == "SendUnknown"
    assert balances(engine, scope) == {
        root: (Decimal(2), Decimal(0)),
        leaf: (Decimal(2), Decimal(0)),
    }
    bill = evidence(
        request, kind="BILL", actual="3", state="Reconciled", source_key="SIMULATED-bill"
    )
    with engine.begin() as connection:
        actual = store.apply_evidence(connection, scope, request.call_id, bill, 1)
    assert actual["actual_amount"] == Decimal(3)
    assert balances(engine, scope)[leaf] == (Decimal(3), Decimal(0))


def test_budget_adjustment_preserves_amounts_and_records_approval_version(engine: Engine) -> None:
    store, scope, _, request, _, leaf = accounting_scenario(engine)
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
        current_version = connection.scalar(
            text("SELECT version FROM metering.budget_scope WHERE scope_id=:scope"),
            {"scope": leaf},
        )
        changed = store.change_limit(
            connection,
            scope,
            leaf,
            expected_version=current_version,
            limit_amount=Decimal(3),
            decision_ref=uuid4(),
            actor_id=request.executor_id,
            reason="SIMULATED预算批准调整",
        )
    assert changed["limit_amount"] == Decimal(3) and changed["reserved_amount"] == Decimal(4)
    with pytest.raises(BudgetExceeded), engine.begin() as connection:
        store.begin_send(connection, scope, request.call_id)
    with pytest.raises(ValueError, match="版本"), engine.begin() as connection:
        store.change_limit(
            connection,
            scope,
            leaf,
            expected_version=current_version,
            limit_amount=Decimal(6),
            decision_ref=uuid4(),
            actor_id=request.executor_id,
            reason="SIMULATED过期版本请求",
        )
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM metering.budget_decision WHERE scope_id=:scope"),
                {"scope": leaf},
            )
            == 2
        )


@pytest.mark.parametrize("state", ["Draft", "Disabled", "Expired"])
def test_inactive_budget_cannot_reserve_or_begin_send(engine: Engine, state: str) -> None:
    store, scope, _, request, _, leaf = accounting_scenario(engine)
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
        connection.execute(
            text("UPDATE metering.budget_scope SET state=:state WHERE scope_id=:scope"),
            {"state": state, "scope": leaf},
        )
    with pytest.raises(ValueError, match="预算状态"), engine.begin() as connection:
        store.begin_send(connection, scope, request.call_id)
    another = request.model_copy(update={"call_id": uuid4(), "invocation_key": "SIMULATED-other"})
    with pytest.raises(ValueError, match="预算状态"), engine.begin() as connection:
        store.prepare(connection, scope, another)
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM metering.model_call WHERE call_id=:call"),
                {"call": another.call_id},
            )
            == 0
        )


def test_budget_approval_requires_independent_reviewer_and_exact_decision(engine: Engine) -> None:
    _, scope, _, request, _, _ = accounting_scenario(engine)
    scope_id, adjustment_id, approval_id, reviewer = (uuid4() for _ in range(4))
    values = {
        **scope.parameters(),
        "scope": scope_id,
        "adjustment": adjustment_id,
        "requester": request.executor_id,
        "reviewer": reviewer,
        "approval": approval_id,
    }
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        set_scope(connection, scope)
        connection.execute(
            text(
                "INSERT INTO metering.budget_scope(environment_id,organization_id,scope_id,"
                "currency,limit_amount,valid_from,valid_until,approval_ref,state,scope_kind,"
                "subject_ref,created_by,latest_adjustment_ref) VALUES (:environment_id,"
                ":organization_id,:scope,'CNY',0,now()-interval '1 minute',"
                "now()+interval '1 hour',NULL,'Draft','EMPLOYEE',:requester,:requester,:adjustment)"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO metering.budget_adjustment(environment_id,organization_id,"
                "adjustment_id,scope_id,expected_scope_version,requested_limit_amount,currency,"
                "valid_from,valid_until,reason,evidence_refs,state,created_by) SELECT "
                "environment_id,organization_id,:adjustment,scope_id,version,5,currency,"
                "valid_from,valid_until,'SIMULATED申请','[\"SIMULATED依据\"]'::jsonb,"
                "'Pending',:requester FROM metering.budget_scope WHERE scope_id=:scope"
            ),
            values,
        )
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        set_scope(connection, scope)
        connection.execute(
            text("UPDATE metering.budget_scope SET state='Active' WHERE scope_id=:scope"), values
        )
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE metering.budget_adjustment SET state='Approved',version=2,"
                "reviewed_by=:requester,reviewed_at=now(),approval_ref=:approval,"
                "review_reason='SIMULATED审批',review_evidence_refs='[\"SIMULATED依据\"]'::jsonb "
                "WHERE adjustment_id=:adjustment"
            ),
            values,
        )
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE metering.budget_adjustment SET state='Approved',version=2,"
                "reviewed_by=:reviewer,reviewed_at=now(),approval_ref=:approval "
                "WHERE adjustment_id=:adjustment"
            ),
            values,
        )
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE metering.budget_adjustment SET state='Approved',version=2,"
                "reviewed_by=:reviewer,reviewed_at=now(),approval_ref=:approval,"
                "review_reason='SIMULATED审批',review_evidence_refs='[\"SIMULATED依据\"]'::jsonb "
                "WHERE adjustment_id=:adjustment"
            ),
            values,
        )
        approved = connection.execute(
            text(
                "UPDATE metering.budget_scope b SET state='Active',limit_amount=5,"
                "version=b.version+1,"
                "approval_ref=a.approval_ref,approved_by=a.reviewed_by,approved_at=a.reviewed_at "
                "FROM metering.budget_adjustment a WHERE b.scope_id=:scope "
                "AND a.adjustment_id=:adjustment RETURNING b.state,b.limit_amount"
            ),
            values,
        ).one()
        assert approved.state == "Active" and approved.limit_amount == Decimal(5)
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        set_scope(connection, scope)
        connection.execute(
            text(
                "UPDATE metering.budget_adjustment SET state='Rejected' "
                "WHERE adjustment_id=:adjustment"
            ),
            values,
        )


def test_historical_attribution_and_fixed_prices_are_immutable(engine: Engine) -> None:
    _, scope, _, _, _, _ = accounting_scenario(engine)
    for statement in (
        "UPDATE metering.run_account SET attribution='{}' WHERE run_id=:run_id",
        "UPDATE metering.pricing SET definition='{}' WHERE environment_id=:environment_id",
        "UPDATE metering.budget_scope SET currency='USD' WHERE environment_id=:environment_id",
    ):
        with pytest.raises(DBAPIError), engine.begin() as connection:
            connection.execute(text(statement), scope.parameters())


def test_call_original_identity_and_configuration_cannot_be_reassigned(engine: Engine) -> None:
    store, scope, _, request, _, _ = accounting_scenario(engine)
    with engine.begin() as connection:
        store.prepare(connection, scope, request)
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(
            text("UPDATE metering.model_call SET initiator_id=:actor WHERE call_id=:call"),
            {"actor": uuid4(), "call": request.call_id},
        )


def test_restricted_gateway_role_enforces_environment_and_organization(engine: Engine) -> None:
    store, scope, _, request, _, _ = accounting_scenario(engine)
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr07_gateway"))
        assert (
            connection.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
            is False
        )
        set_scope(connection, scope)
        store.prepare(connection, scope, request)
        assert connection.scalar(text("SELECT count(*) FROM metering.model_call")) == 1
        set_scope(connection, RunScope(scope.environment_id, uuid4(), scope.run_id))
        assert connection.scalar(text("SELECT count(*) FROM metering.model_call")) == 0
        set_scope(connection, RunScope(uuid4(), scope.organization_id, scope.run_id))
        assert connection.scalar(text("SELECT count(*) FROM metering.model_call")) == 0
