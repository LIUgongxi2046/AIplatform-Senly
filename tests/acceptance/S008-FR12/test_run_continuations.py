import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from senly.contracts.models import CreateRunRequest, ErrorEnvelope, RecoveryAction, RunView
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import NodeDefinition, SimulatedManifestProvider
from senly.runtime.errors import IdempotencyConflict, VersionConflict
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import ExternalResolution, RunService
from senly.runtime.simulation import SimulatedSourceReader
from sqlalchemy import text
from test_run_recovery import action_result, waiting_condition
from test_run_service import scenario

type Execution = tuple[
    RunService, SimulatedManifestProvider, TrustedExecutionContext, CreateRunRequest
]


@pytest.fixture
def execution() -> Iterator[Execution]:
    service, provider, context, request = scenario(
        (NodeDefinition("first"), NodeDefinition("following", ("first",)))
    )
    yield service, provider, context, request
    service.engine.dispose()


def scope_of(run: RunView) -> RunScope:
    return RunScope(run.environment_id, run.organization_id, run.run_id)


def scoped(
    context: TrustedExecutionContext, run: RunView, action: str = "run.read"
) -> TrustedExecutionContext:
    return context.model_copy(update={"resource_id": run.run_id, "action": action})


def cancel(service: RunService, context: TrustedExecutionContext, run: RunView) -> RunView:
    terminal, changed = service.cancel(
        scoped(context, run, "run.cancel"),
        run.run_id,
        int(run.version),
        "停止余项",
        "original-stop",
    )
    assert changed
    return terminal


def continue_original(
    service: RunService,
    context: TrustedExecutionContext,
    run: RunView,
    key: str = "continue-original",
) -> RunView:
    return service.continue_run(
        scoped(context, run),
        context,
        run.run_id,
        int(run.version),
        "处理原任务余项",
        key,
    )


def inspect_linked_steps(service: RunService, run: RunView) -> dict[str, str]:
    scope = scope_of(run)
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        return dict(
            connection.execute(
                text(
                    "SELECT node_key,status FROM runtime.step WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            )
            .tuples()
            .all()
        )


def assert_no_continuation(
    service: RunService, context: TrustedExecutionContext, run: RunView
) -> None:
    assert service.read_continuation(scoped(context, run), context, run.run_id) is None
    scope = scope_of(run)
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.run WHERE resumed_from_run_id=:source"),
                {"source": run.run_id},
            )
            == 0
        )


def test_failed_original_only_schedules_unfinished_step(execution: Execution) -> None:
    service, provider, context, request = execution
    original = service.create(context, request, "original-failed")
    source = scope_of(original)
    service.activate(source, int(original.version), authorized=True)
    first = service.claim_step(source, "runtime-compute", uuid4(), 60)
    assert first is not None
    completed = action_result(service, source, uuid4(), 1, "Verified")
    service.commit_step(first, completed, first.run_version)
    following = service.claim_step(source, "runtime-compute", uuid4(), 60)
    assert following is not None
    failed = service.fail_step(
        following,
        following.run_version,
        ErrorEnvelope(
            code="SIMULATED_SOURCE_FAILURE",
            request_id=uuid4(),
            message="模拟来源失败",
            recovery_action=RecoveryAction.READ_CURRENT,
            retryable=False,
            related_refs=[],
        ),
    )
    assert failed.execution_state.value == "Failed"
    before = service.get(scoped(context, failed), failed.run_id)
    child = continue_original(service, context, failed)
    assert child.execution_state.value == "Running"
    assert child.initiator_id == failed.initiator_id
    assert child.resumed_from_run_id == failed.run_id
    assert inspect_linked_steps(service, child) == {"first": "Skipped", "following": "Ready"}
    lease = service.claim_step(scope_of(child), "runtime-compute", uuid4(), 60)
    assert lease is not None
    assert inspect_linked_steps(service, child)["following"] == "Running"
    provider.completion_receipts.add((child.run_id, "SIMULATED-goal-v1"))
    output = action_result(service, scope_of(child), uuid4(), 1, "Verified")
    final = service.commit_step(lease, output, lease.run_version)
    assert final.execution_state.value == "Succeeded"
    active = service.read_continuation(scoped(context, failed), context, failed.run_id)
    assert active is not None and active.version == final.version
    after = service.get(scoped(context, failed), failed.run_id)
    assert after.run.execution_state.value == "Failed"
    assert after.run.version == failed.version
    assert after.resources == before.resources


def test_expired_original_reuses_approved_input_and_duration(execution: Execution) -> None:
    service, _, context, request = execution
    task = request.model_copy(update={"deadline_at": datetime.now(UTC) + timedelta(seconds=2)})
    original = service.create(context, task, "original-expiry")
    assert original.deadline_at > original.created_at
    time.sleep(max(0, (original.deadline_at - datetime.now(UTC)).total_seconds()) + 0.05)
    assert service.expire_due(original.environment_id, original.organization_id) == [
        original.run_id
    ]
    expired = service.get(scoped(context, original), original.run_id).run
    child = continue_original(service, context, expired)
    assert child.deadline_at > datetime.now(UTC)
    old_duration = (original.deadline_at - original.created_at).total_seconds()
    new_duration = (child.deadline_at - child.created_at).total_seconds()
    assert new_duration == pytest.approx(old_duration, abs=0.1)
    scope = scope_of(child)
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        values = connection.execute(
            text("SELECT DISTINCT input,purpose FROM runtime.run WHERE run_id IN (:old,:new)"),
            {"old": original.run_id, "new": child.run_id},
        ).one()
    assert values.purpose == request.purpose
    assert values.input == request.input.model_dump(mode="json")
    assert (
        service.get(scoped(context, expired), expired.run_id).run.execution_state.value == "Expired"
    )


@pytest.mark.parametrize("state", ["Created", "Running", "Rejected", "Succeeded"])
def test_ineligible_state_never_creates_associated_work(execution: Execution, state: str) -> None:
    service, provider, context, request = execution
    original = service.create(context, request, "original-status")
    source = scope_of(original)
    if state != "Created":
        original = service.activate(source, int(original.version), authorized=state != "Rejected")
    if state == "Succeeded":
        provider.completion_receipts.add((original.run_id, "SIMULATED-goal-v1"))
        for _ in range(2):
            lease = service.claim_step(source, "runtime-compute", uuid4(), 60)
            assert lease is not None
            result = action_result(service, source, uuid4(), 1, "Verified")
            original = service.commit_step(lease, result, lease.run_version)
    assert original.execution_state.value == state
    with pytest.raises(PermissionError, match="状态不允许"):
        continue_original(service, context, original)
    assert_no_continuation(service, context, original)


@pytest.mark.parametrize("verified", [False, True])
def test_original_write_authority_controls_related_work(
    execution: Execution, verified: bool
) -> None:
    service, _, context, request = execution
    source = SimulatedSourceReader()
    service.effects = source
    original = service.create(context, request, "original-effect")
    scope = scope_of(original)
    service.activate(scope, int(original.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    action_result(service, scope, wait.object_id, 1, "Unknown")
    pending = service.persist_wait(lease, wait, lease.run_version)
    terminal = cancel(service, context, pending)
    if not verified:
        with pytest.raises(PermissionError, match="需要核查原请求"):
            continue_original(service, context, terminal)
        assert_no_continuation(service, context, terminal)
        return
    evidence = action_result(service, scope, wait.object_id, 2, "Verified")
    source.register_receipt(
        wait.wait_id,
        ExternalResolution(
            uuid4(),
            str(wait.source_ref),
            "SIMULATED-late-original",
            wait.object_version,
            wait.parameter_hash,
            "Succeeded",
            True,
            evidence,
        ),
    )
    service.resolve_external_wait(
        scope,
        wait.wait_id,
        int(pending.version),
        str(wait.source_ref),
        "SIMULATED-late-original",
        source.query,
    )
    child = continue_original(service, context, terminal)
    assert inspect_linked_steps(service, child) == {"first": "Skipped", "following": "Ready"}
    current = service.get(scoped(context, terminal), terminal.run_id)
    assert current.run.execution_state.value == "Cancelled"
    assert current.run.version == terminal.version


def test_stale_version_preserves_original_and_creates_no_successor(execution: Execution) -> None:
    service, _, context, request = execution
    original = service.create(context, request, "original-stale")
    terminal = cancel(service, context, original)
    assert terminal.version != original.version
    with pytest.raises(VersionConflict):
        continue_original(service, context, original)
    assert_no_continuation(service, context, terminal)
    child = continue_original(service, context, terminal)
    assert child.resumed_from_run_id == terminal.run_id


def test_racing_requests_and_lost_receipt_keep_one_successor(execution: Execution) -> None:
    service, _, context, request = execution
    terminal = cancel(service, context, service.create(context, request, "original-race"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(continue_original, service, context, terminal)
        replay = pool.submit(continue_original, service, context, terminal)
        child = first.result(timeout=30)
        assert replay.result(timeout=30).run_id == child.run_id
    with pytest.raises(IdempotencyConflict):
        continue_original(service, context, terminal, "different-request")
    recovered = service.read_continuation(scoped(context, terminal), context, terminal.run_id)
    assert recovered is not None and recovered.run_id == child.run_id
    scope = scope_of(terminal)
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.run WHERE resumed_from_run_id=:source"),
                {"source": terminal.run_id},
            )
            == 1
        )


def test_current_application_authority_remains_required_for_receipt(execution: Execution) -> None:
    service, _, context, request = execution
    terminal = cancel(service, context, service.create(context, request, "original-authority"))
    source = scoped(context, terminal)
    invalid = context.model_copy(update={"resource_id": UUID(int=0)})
    with pytest.raises(PermissionError):
        service.continue_run(
            source, invalid, terminal.run_id, int(terminal.version), "继续余项", "deny"
        )
    assert_no_continuation(service, context, terminal)
    child = continue_original(service, context, terminal)
    with pytest.raises(PermissionError):
        service.read_continuation(source, invalid, terminal.run_id)
    valid = service.read_continuation(source, context, terminal.run_id)
    assert valid is not None and valid.run_id == child.run_id
