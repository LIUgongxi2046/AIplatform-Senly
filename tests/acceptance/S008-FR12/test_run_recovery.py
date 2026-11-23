import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Event
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue
from senly.contracts.core_models import WaitDecisionInput
from senly.contracts.models import ErrorEnvelope, OriginalWriteView, RecoveryAction
from senly.contracts.runtime_models import WaitResult
from senly.contracts.tool_models import ActionResult, ReceiptRef, Status1
from senly.runtime.admission import NodeDefinition
from senly.runtime.errors import IdempotencyConflict, VersionConflict
from senly.runtime.queue import JobLease
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import ExternalResolution, OriginalWriteReceipt, RunService
from senly.runtime.simulation import SimulatedSourceReader
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from test_run_service import scenario


def waiting_condition(scope: RunScope, lease: JobLease, kind: str, principal: UUID) -> WaitResult:
    object_id = uuid4()
    expires = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    question = None
    if kind == "HUMAN":
        question = {
            "question_type": "CONFIRM_ACTION",
            "prompt_text": "确认当前模拟条件",
            "object_ref": str(object_id),
            "parameter_hash": "a" * 64,
            "expires_at": expires,
        }
    return WaitResult.model_validate(
        {
            "schema_version": "1.0.0",
            **{key: str(value) for key, value in scope.parameters().items()},
            "step_id": str(lease.step_id),
            "wait_id": str(uuid4()),
            "version": "1",
            "kind": kind,
            "status": "Pending",
            "object_id": str(object_id),
            "object_version": "SIMULATED-v1",
            "parameter_hash": "a" * 64,
            "responsible_principal_id": str(principal),
            "responsible_role": None,
            "expires_at": expires,
            "wake_condition_ref": "SIMULATED-condition",
            "question": question,
            "answer_schema": None,
            "source_ref": None if kind == "HUMAN" else "SIMULATED-original-source",
            "decision_ref": None,
            "resolution_ref": None,
            "evidence_refs": [],
        }
    )


def action_result(
    service: RunService, scope: RunScope, action_id: UUID, version: int, status: str
) -> UUID:
    reference = uuid4()
    content: JsonValue = {
        "action_id": str(action_id),
        "version": str(version),
        "status": status,
        "source_state": "SIMULATED-completed" if status == "Verified" else None,
        "source_version": "SIMULATED-source-v1" if status == "Verified" else None,
        "receipt_refs": ["SIMULATED-source-receipt"] if status != "Unknown" else [],
        "reconciliation_job_id": str(uuid4()) if status == "Unknown" else None,
    }
    with service.engine.begin() as connection:
        service.results.save(
            connection,
            scope,
            result_ref=reference,
            resource_type="action",
            object_id=action_id,
            version=version,
            schema_id="urn:senly:lld:tools:1.0.0#/$defs/ActionResult",
            schema_version="1.0.0",
            content=content,
        )
    return reference


@pytest.mark.parametrize("environment_name", ["ENV01", "ENV02", "ENV03", "ENV04", "ENV05", "ENV06"])
def test_durable_success_and_checkpoint_in_each_simulated_environment(
    environment_name: str,
) -> None:
    nodes = (NodeDefinition("first"), NodeDefinition("second", ("first",)))
    service, provider, context, request = scenario(nodes)
    run = service.create(context, request, f"SIMULATED-{environment_name}")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    first = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert first is not None
    output = action_result(service, scope, uuid4(), 1, "Verified")
    partial = service.commit_step(first, output, first.run_version)
    assert partial.execution_state.value == "Running"
    second = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert second is not None and second.step_id != first.step_id
    provider.completion_receipts.add((run.run_id, "SIMULATED-goal-v1"))
    output = action_result(service, scope, uuid4(), 1, "Verified")
    finished = service.commit_step(second, output, second.run_version)
    assert finished.execution_state.value == "Succeeded"
    assert service.claim_step(scope, "runtime-compute", uuid4(), 60) is None
    service.engine.dispose()
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    checkpoint = service.read_checkpoint(read, run.run_id, second.step_id)
    assert checkpoint["step"]["status"] == "Succeeded"
    assert checkpoint["step"]["started_at"] is not None
    assert len(checkpoint["steps"]) == 2
    assert all(item["status"] == "Succeeded" for item in checkpoint["steps"])
    assert service.get(read, run.run_id).run.execution_state.value == "Succeeded"
    service.engine.dispose()


def test_multiple_blockers_release_worker_and_change_human_to_device_directly() -> None:
    nodes = (
        NodeDefinition("gate", complete_when_wait_resolved=True),
        NodeDefinition("next", ("gate",)),
    )
    service, provider, context, request = scenario(nodes)
    run = service.create(context, request, "SIMULATED-parallel-blockers")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    human = waiting_condition(scope, lease, "HUMAN", context.executor_id)
    device = waiting_condition(scope, lease, "DEVICE", context.executor_id)
    waiting = service.persist_waits(lease, (human, device), lease.run_version)
    assert waiting.execution_state.value == "WaitingHuman"
    decide = context.model_copy(update={"resource_id": human.wait_id, "action": "wait.decide"})
    decision = WaitDecisionInput.model_validate(
        {
            "decision": {"kind": "APPROVE"},
            "parameter_hash": "a" * 64,
            "expected_version": "1",
            "evidence_refs": [],
        }
    )
    service.decide_wait(decide, human.wait_id, decision, "SIMULATED-human-gate")
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    device_waiting = service.get(read, run.run_id).run
    assert device_waiting.execution_state.value == "WaitingDevice"
    source = SimulatedSourceReader()
    source.register_receipt(
        device.wait_id,
        ExternalResolution(
            uuid4(),
            str(device.source_ref),
            "SIMULATED-device-ready",
            device.object_version,
            device.parameter_hash,
            "DeviceReady",
            True,
        ),
    )
    running = service.resolve_external_wait(
        scope,
        device.wait_id,
        int(device_waiting.version),
        str(device.source_ref),
        "SIMULATED-device-ready",
        source.query,
    )
    assert running.execution_state.value == "Running"
    following = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert following is not None
    provider.completion_receipts.add((run.run_id, "SIMULATED-goal-v1"))
    output = action_result(service, scope, uuid4(), 1, "Verified")
    completed = service.commit_step(following, output, following.run_version)
    assert completed.execution_state.value == "Succeeded"
    checkpoint = service.read_checkpoint(read, run.run_id, lease.step_id)
    assert checkpoint["step"]["status"] == "Succeeded"
    assert all(item["status"] == "Resolved" for item in checkpoint["waits"])
    service.engine.dispose()


def test_unknown_write_result_and_wait_use_the_same_worker_transaction() -> None:
    service, _, context, request = scenario()
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-atomic-unknown-write")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    result_ref = uuid4()
    reconciliation_job_id = uuid4()

    def save_source_boundary(connection: Connection) -> None:
        service.results.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="action",
            object_id=wait.object_id,
            version=1,
            schema_id="urn:senly:lld:tools:1.0.0#/$defs/ActionResult",
            schema_version="1.0.0",
            content={
                "action_id": str(wait.object_id),
                "version": "1",
                "status": "Unknown",
                "source_state": None,
                "source_version": None,
                "receipt_refs": [],
                "reconciliation_job_id": str(reconciliation_job_id),
            },
        )

    read = context.model_copy(update={"resource_id": scope.run_id, "action": "run.read"})
    try:
        with (
            pytest.raises(RuntimeError, match="终止调用方事务"),
            service.engine.begin() as connection,
        ):
            save_source_boundary(connection)
            waiting = service.persist_waits_in_transaction(
                connection, lease, (wait,), lease.run_version
            )
            assert waiting.execution_state.value == "Unknown"
            raise RuntimeError("终止调用方事务")

        with service.engine.begin() as connection:
            with pytest.raises(LookupError):
                service.results.read(connection, scope, result_ref)
            service.verify_lease_in_transaction(connection, lease, lease.run_version)
        assert service.get(read, scope.run_id).run.execution_state.value == "Running"
        with pytest.raises(LookupError):
            service.read_original_write(read, scope.run_id, wait.wait_id)

        with service.engine.begin() as connection:
            save_source_boundary(connection)
            waiting = service.persist_waits_in_transaction(
                connection, lease, (wait,), lease.run_version
            )
        assert waiting.execution_state.value == "Unknown"
        assert service.read_original_write(read, scope.run_id, wait.wait_id).status == "Unknown"
        with service.engine.begin() as connection:
            persisted = service.results.read(connection, scope, result_ref)
            result = ActionResult.model_validate(persisted.content)
            assert result.reconciliation_job_id == reconciliation_job_id
    finally:
        service.engine.dispose()


def test_original_write_receipt_obeys_current_run_version() -> None:
    service, _, context, request = scenario(
        (NodeDefinition("effect", complete_when_wait_resolved=True),)
    )
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-original-receipt-version")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    action_result(service, scope, wait.object_id, 1, "Unknown")
    waiting = service.persist_wait(lease, wait, lease.run_version)
    reader = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    result_ref = uuid4()
    verified = ExternalResolution(
        uuid4(), str(wait.source_ref), "SIMULATED-original-receipt", wait.object_version,
        wait.parameter_hash, "Succeeded", True, result_ref,
    )

    def record_result(connection: Connection) -> None:
        action = ActionResult(
            action_id=wait.object_id,
            version="2",
            status=Status1.Verified,
            source_state="SIMULATED-completed",
            source_version="SIMULATED-source-v1",
            receipt_refs=[ReceiptRef(root="SIMULATED-original-receipt")],
            reconciliation_job_id=None,
        )
        service.results.save(
            connection, scope, result_ref=result_ref, resource_type="action",
            object_id=wait.object_id, version=2,
            schema_id="urn:senly:lld:tools:1.0.0#/$defs/ActionResult", schema_version="1.0.0",
            content=action.model_dump(mode="json"),
        )

    human = waiting_condition(scope, lease, "HUMAN", context.executor_id)
    source.register_condition(human)

    def query_after_other_condition(_: WaitResult) -> OriginalWriteReceipt:
        service.add_wait_condition(scope, human, int(waiting.version), source.verify_condition)
        return OriginalWriteReceipt(verified, record_result)

    try:
        with pytest.raises(VersionConflict):
            service.reconcile_original_write(
                reader, run.run_id, wait.wait_id, int(waiting.version), "原请求核对", "stale",
                query_original=query_after_other_condition,
            )
        current = service.read_original_write(reader, run.run_id, wait.wait_id)
        assert current.status == "Unknown"
        assert current.result_ref is None
        with service.engine.begin() as connection, pytest.raises(LookupError):
            service.results.read(connection, scope, result_ref)

        resolved = service.reconcile_original_write(
            reader, run.run_id, wait.wait_id, int(current.run_version), "按当前版本核对", "current",
            query_original=lambda _: OriginalWriteReceipt(verified, record_result),
        )
        assert resolved.status == "Succeeded"
        assert resolved.run_state.value == "WaitingHuman"
        assert resolved.result_ref == result_ref
        with service.engine.begin() as connection:
            persisted = service.results.read(connection, scope, result_ref)
            assert ActionResult.model_validate(persisted.content).status.value == "Verified"
    finally:
        service.engine.dispose()


@pytest.mark.parametrize(
    "remaining_kind,expected_state", [("HUMAN", "WaitingHuman"), ("DEVICE", "WaitingDevice")]
)
def test_unknown_queries_original_result_and_preserves_other_blocker(
    remaining_kind: str,
    expected_state: str,
) -> None:
    service, _, context, request = scenario(
        (NodeDefinition("effect", complete_when_wait_resolved=True),)
    )
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-unknown")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    unknown = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    remaining = waiting_condition(scope, lease, remaining_kind, context.executor_id)
    source.register_unknown(unknown)
    action_result(service, scope, unknown.object_id, 1, "Unknown")
    waiting = service.persist_waits(lease, (unknown, remaining), lease.run_version)
    assert waiting.execution_state.value == "Unknown"
    assert service.claim_step(scope, "runtime-compute", uuid4(), 60) is None
    result_ref = action_result(service, scope, unknown.object_id, 2, "Verified")
    source.register_receipt(
        unknown.wait_id,
        ExternalResolution(
            uuid4(),
            str(unknown.source_ref),
            "SIMULATED-original-receipt",
            unknown.object_version,
            unknown.parameter_hash,
            "Succeeded",
            True,
            result_ref,
        ),
    )
    resolved = service.resolve_external_wait(
        scope,
        unknown.wait_id,
        int(waiting.version),
        str(unknown.source_ref),
        "SIMULATED-original-receipt",
        source.query,
    )
    assert resolved.execution_state.value == expected_state
    repeated = service.resolve_external_wait(
        scope,
        unknown.wait_id,
        int(waiting.version),
        str(unknown.source_ref),
        "SIMULATED-original-receipt",
        source.query,
    )
    assert repeated.version == resolved.version
    assert source.query_count == 2
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.job WHERE run_id=:run"), {"run": run.run_id}
            )
            == 1
        )
    service.engine.dispose()


def test_failure_and_linked_new_run_preserve_completed_steps() -> None:
    service, _, context, request = scenario(
        (NodeDefinition("done"), NodeDefinition("pending", ("done",)))
    )
    run = service.create(context, request, "SIMULATED-original")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    first = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert first is not None
    output = action_result(service, scope, uuid4(), 1, "Verified")
    service.commit_step(first, output, first.run_version)
    second = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert second is not None
    error = ErrorEnvelope(
        code="SIMULATED_SOURCE_FAILURE",
        request_id=uuid4(),
        message="模拟来源返回明确失败",
        recovery_action=RecoveryAction.READ_CURRENT,
        retryable=False,
        related_refs=[],
    )
    failed = service.fail_step(second, second.run_version, error)
    assert failed.execution_state.value == "Failed"
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    continued_request = request.model_copy(update={"resumed_from_run_id": run.run_id})
    continued = service.create(context, continued_request, "SIMULATED-continued", read)
    assert continued.resumed_from_run_id == run.run_id
    assert continued.initiator_id == run.initiator_id
    assert service.get(read, run.run_id).run.version == failed.version
    new_scope = RunScope(run.environment_id, run.organization_id, continued.run_id)
    service.activate(new_scope, int(continued.version), authorized=True)
    claimed = service.claim_step(new_scope, "runtime-compute", uuid4(), 60)
    assert claimed is not None
    with service.engine.connect() as connection:
        set_scope(connection, new_scope)
        rows = connection.execute(
            text("SELECT node_key,status FROM runtime.step WHERE run_id=:run ORDER BY node_key"),
            {"run": continued.run_id},
        ).all()
    assert rows == [("done", "Skipped"), ("pending", "Running")]
    service.engine.dispose()


def test_device_wait_accepts_current_human_condition_without_restarting_work() -> None:
    service, _, context, request = scenario()
    run = service.create(context, request, "SIMULATED-device-human")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    device = waiting_condition(scope, lease, "DEVICE", context.executor_id)
    waiting = service.persist_wait(lease, device, lease.run_version)
    assert waiting.execution_state.value == "WaitingDevice"
    human = waiting_condition(scope, lease, "HUMAN", context.executor_id)
    source = SimulatedSourceReader()
    source.register_condition(human)
    revised = service.add_wait_condition(
        scope, human, int(waiting.version), source.verify_condition
    )
    assert revised.execution_state.value == "WaitingHuman"
    assert service.claim_step(scope, "runtime-compute", uuid4(), 60) is None
    service.engine.dispose()


def test_expiry_scanner_uses_actual_deadline_and_keeps_terminal_version() -> None:
    service, _, context, request = scenario()
    request = request.model_copy(update={"deadline_at": datetime.now(UTC) + timedelta(seconds=5)})
    run = service.create(context, request, "SIMULATED-expiry")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    assert service.expire_due(scope.environment_id, scope.organization_id) == []
    time.sleep(max(0, (request.deadline_at - datetime.now(UTC)).total_seconds()) + 0.05)
    assert service.expire_due(scope.environment_id, scope.organization_id) == [run.run_id]
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    expired = service.get(read, run.run_id).run
    assert expired.execution_state.value == "Expired"
    assert service.expire_due(scope.environment_id, scope.organization_id) == []
    assert service.get(read, run.run_id).run.version == expired.version
    service.engine.dispose()


def test_unknown_late_receipt_appends_evidence_and_never_reopens_cancelled_run() -> None:
    service, _, context, request = scenario()
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-late")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    action_result(service, scope, wait.object_id, 1, "Unknown")
    waiting = service.persist_wait(lease, wait, lease.run_version)
    cancel = context.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
    stopped, _ = service.cancel(
        cancel, run.run_id, int(waiting.version), "模拟取消", "SIMULATED-cancel"
    )
    source.register_receipt(
        wait.wait_id,
        ExternalResolution(
            uuid4(),
            str(wait.source_ref),
            "SIMULATED-late-receipt",
            wait.object_version,
            wait.parameter_hash,
            "Succeeded",
            True,
        ),
    )
    for _ in range(2):
        unchanged = service.resolve_external_wait(
            scope,
            wait.wait_id,
            int(waiting.version),
            str(wait.source_ref),
            "SIMULATED-late-receipt",
            source.query,
        )
        assert unchanged.version == stopped.version
        assert unchanged.execution_state.value == "Cancelled"
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.late_evidence WHERE run_id=:run"),
                {"run": run.run_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT status FROM runtime.wait WHERE wait_id=:wait"), {"wait": wait.wait_id}
            )
            == "Pending"
        )
    with pytest.raises(PermissionError):
        service.create(
            context,
            request.model_copy(update={"resumed_from_run_id": run.run_id}),
            "SIMULATED-unsafe-continue",
            context.model_copy(update={"resource_id": run.run_id, "action": "run.read"}),
        )
    service.engine.dispose()


def test_original_unknown_success_activates_required_following_step_once() -> None:
    service, provider, context, request = scenario(
        (
            NodeDefinition("effect"),
            NodeDefinition("followup", ("effect",)),
        )
    )
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-unknown-followup")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    action_result(service, scope, wait.object_id, 1, "Unknown")
    waiting = service.persist_wait(lease, wait, lease.run_version)
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    initial = service.read_original_write(read, run.run_id, wait.wait_id)
    assert initial.status == "Unknown" and initial.source_ref == wait.source_ref
    unchanged = service.reconcile_original_write(
        read, run.run_id, wait.wait_id, int(waiting.version), "核对原单", "source-pending"
    )
    assert unchanged.status == "Unknown" and unchanged.run_version == waiting.version
    assert service.reconcile_original_write(
        read, run.run_id, wait.wait_id, int(waiting.version), "核对原单", "source-pending"
    ) == unchanged
    with pytest.raises(IdempotencyConflict):
        service.reconcile_original_write(
            read, run.run_id, wait.wait_id, int(waiting.version), "其他依据", "source-pending"
        )
    assert service.claim_step(scope, "runtime-compute", uuid4(), 60) is None
    with pytest.raises(VersionConflict):
        service.reconcile_original_write(
            read, run.run_id, wait.wait_id, int(waiting.version) - 1, "过时版本", "stale"
        )
    assert source.query_count == 1
    verified = action_result(service, scope, wait.object_id, 2, "Verified")
    source.register_receipt(
        wait.wait_id,
        ExternalResolution(
            uuid4(),
            str(wait.source_ref),
            "SIMULATED-followup-receipt",
            wait.object_version,
            wait.parameter_hash,
            "Succeeded",
            True,
            verified,
        ),
    )

    lookup_started = Event()
    release_lookup = Event()

    def lookup_source(condition: WaitResult) -> ExternalResolution | None:
        lookup_started.set()
        assert release_lookup.wait(timeout=15)
        return source.query_original(condition)

    def query_receipt() -> OriginalWriteView:
        return service.reconcile_original_write(
            read, run.run_id, wait.wait_id, int(waiting.version), "核对原单", "source-available",
            query_original=lookup_source,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_lookup = pool.submit(query_receipt)
        try:
            assert lookup_started.wait(timeout=15)
            replay = pool.submit(query_receipt).result(timeout=10)
            assert replay == unchanged
        finally:
            release_lookup.set()
        receipt = first_lookup.result(timeout=15)
    assert receipt.status == "Succeeded" and receipt.run_state.value == "Running"
    assert receipt.resolution_ref == "SIMULATED-followup-receipt"
    assert query_receipt() == receipt
    assert source.query_count == 2
    assert service.read_original_write(read, run.run_id, wait.wait_id) == receipt
    with pytest.raises(IdempotencyConflict):
        service.reconcile_original_write(
            read, run.run_id, wait.wait_id, int(waiting.version), "改用不同依据", "source-available"
        )
    following = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert following is not None and following.step_id != lease.step_id
    provider.completion_receipts.add((run.run_id, "SIMULATED-goal-v1"))
    output = action_result(service, scope, uuid4(), 1, "Verified")
    completed = service.commit_step(following, output, following.run_version)
    assert completed.execution_state.value == "Succeeded"
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.step_attempt WHERE job_id=:job"),
                {"job": lease.job_id},
            )
            == 1
        )
    service.engine.dispose()


def test_verified_late_effect_is_preserved_in_authorized_linked_new_run() -> None:
    service, _, context, request = scenario(
        (
            NodeDefinition("effect"),
            NodeDefinition("followup", ("effect",)),
        )
    )
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-late-continue")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    action_result(service, scope, wait.object_id, 1, "Unknown")
    waiting = service.persist_wait(lease, wait, lease.run_version)
    cancel = context.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
    stopped, _ = service.cancel(
        cancel, run.run_id, int(waiting.version), "模拟取消", "SIMULATED-stop"
    )
    verified = action_result(service, scope, wait.object_id, 2, "Verified")
    source.register_receipt(
        wait.wait_id,
        ExternalResolution(
            uuid4(),
            str(wait.source_ref),
            "SIMULATED-confirmed-late",
            wait.object_version,
            wait.parameter_hash,
            "Succeeded",
            True,
            verified,
        ),
    )
    service.resolve_external_wait(
        scope,
        wait.wait_id,
        int(waiting.version),
        str(wait.source_ref),
        "SIMULATED-confirmed-late",
        source.query,
    )
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    continued = service.create(
        context,
        request.model_copy(update={"resumed_from_run_id": run.run_id}),
        "SIMULATED-safe-continued",
        read,
    )
    new_scope = RunScope(run.environment_id, run.organization_id, continued.run_id)
    service.activate(new_scope, int(continued.version), authorized=True)
    following = service.claim_step(new_scope, "runtime-compute", uuid4(), 60)
    assert following is not None
    with service.engine.connect() as connection:
        set_scope(connection, new_scope)
        assert (
            connection.scalar(
                text("SELECT node_key FROM runtime.step WHERE step_id=:step"),
                {"step": following.step_id},
            )
            == "followup"
        )
    original = service.get(read, run.run_id).run
    assert original.execution_state.value == "Cancelled" and original.version == stopped.version
    service.engine.dispose()


@pytest.mark.parametrize("question_type", ["NEED_INFO", "CLARIFICATION"])
def test_information_wait_checks_bound_answer_schema_and_current_actor(question_type: str) -> None:
    service, _, context, request = scenario()
    run = service.create(context, request, "SIMULATED-information")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    content = waiting_condition(scope, lease, "HUMAN", context.executor_id).model_dump(mode="json")
    content["question"]["question_type"] = question_type
    content["answer_schema"] = {
        "schema_id": "urn:senly:simulation:human-answer:1.0.0",
        "schema_version": "1.0.0",
    }
    wait = WaitResult.model_validate(content)
    service.persist_wait(lease, wait, lease.run_version)
    decide = context.model_copy(update={"resource_id": wait.wait_id, "action": "wait.decide"})
    for answer in [{"kind": "APPROVE"}, {"kind": "ANSWER", "answer": {"reason": ""}}]:
        invalid = WaitDecisionInput.model_validate(
            {
                "decision": answer,
                "parameter_hash": "a" * 64,
                "expected_version": "1",
                "evidence_refs": [],
            }
        )
        with pytest.raises(ValueError):
            service.decide_wait(decide, wait.wait_id, invalid, str(uuid4()))
    decision = WaitDecisionInput.model_validate(
        {
            "decision": {"kind": "ANSWER", "answer": {"reason": "SIMULATED补充依据"}},
            "parameter_hash": "a" * 64,
            "expected_version": "1",
            "evidence_refs": [],
        }
    )
    with pytest.raises(PermissionError):
        service.decide_wait(
            decide.model_copy(update={"executor_id": uuid4()}), wait.wait_id, decision, str(uuid4())
        )
    receipt = service.decide_wait(decide, wait.wait_id, decision, "SIMULATED-valid-answer")
    assert receipt.version == "2"
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    assert service.get(read, run.run_id).run.execution_state.value == "Running"
    service.engine.dispose()


def test_cancellation_and_completion_serialize_one_terminal_outcome() -> None:
    service, provider, context, request = scenario()
    run = service.create(context, request, "SIMULATED-race")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    output = action_result(service, scope, uuid4(), 1, "Verified")
    provider.completion_receipts.add((run.run_id, "SIMULATED-goal-v1"))
    cancel = context.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
    with ThreadPoolExecutor(max_workers=2) as executor:
        completion = executor.submit(service.commit_step, lease, output, lease.run_version)
        cancellation = executor.submit(
            service.cancel,
            cancel,
            run.run_id,
            lease.run_version,
            "模拟并发取消",
            "SIMULATED-race-cancel",
        )
    errors = [item.exception() for item in (completion, cancellation)]
    assert all(error is None or isinstance(error, ValueError) for error in errors)
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    final = service.get(read, run.run_id).run
    assert final.execution_state.value in {"Cancelled", "Succeeded"}
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM runtime.job WHERE run_id=:run "
                    "AND status IN ('Ready','Leased')"
                ),
                {"run": run.run_id},
            )
            == 0
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM runtime.stream_event WHERE run_id=:run "
                    "AND event->>'event_type'='run.finished'"
                ),
                {"run": run.run_id},
            )
            == 1
        )
    service.engine.dispose()


def test_different_concurrent_human_decisions_preserve_original_receipt() -> None:
    service, _, context, request = scenario()
    run = service.create(context, request, "SIMULATED-decision-race")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "HUMAN", context.executor_id)
    service.persist_wait(lease, wait, lease.run_version)
    decide = context.model_copy(update={"resource_id": wait.wait_id, "action": "wait.decide"})
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                service.decide_wait,
                decide,
                wait.wait_id,
                WaitDecisionInput.model_validate(
                    {
                        "decision": {"kind": kind},
                        "parameter_hash": "a" * 64,
                        "expected_version": "1",
                        "evidence_refs": [],
                    }
                ),
                "SIMULATED-" + kind,
            )
            for kind in ("APPROVE", "REJECT")
        ]
    errors = [future.exception() for future in futures]
    assert sum(error is None for error in errors) == 1
    assert sum(isinstance(error, ValueError) for error in errors) == 1
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        recorded = connection.execute(
            text("SELECT version,decision_key,decision_ref FROM runtime.wait WHERE wait_id=:wait"),
            {"wait": wait.wait_id},
        ).one()
        assert recorded.version == 2
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM runtime.command WHERE run_id=:run "
                    "AND operation_id='decideWait'"
                ),
                {"run": run.run_id},
            )
            == 1
        )
    succeeded = next(future.result() for future in futures if future.exception() is None)
    assert succeeded.decision_id == recorded.decision_ref
    service.engine.dispose()


def test_cursor_reader_holds_run_before_head_and_serializes_actual_cancel() -> None:
    service, provider, context, request = scenario()
    run = service.create(context, request, "SIMULATED-lock-order")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    active = service.activate(scope, int(run.version), authorized=True)
    reader_engine = create_engine(
        service.engine.url, pool_size=1, max_overflow=0, hide_parameters=True
    )
    cancel_engine = create_engine(
        service.engine.url, pool_size=1, max_overflow=0, hide_parameters=True
    )
    reader_stream = StreamStore(reader_engine, service.results, service.stream.retention)
    canceller = RunService(
        StreamStore(cancel_engine, service.results, service.stream.retention),
        provider,
        mode="SIMULATED",
    )
    reader_pid: Queue[int] = Queue()

    def read_current_events() -> None:
        with reader_engine.begin() as connection:
            current_pid = connection.scalar(text("SELECT pg_backend_pid()"))
            assert isinstance(current_pid, int)
            reader_pid.put(current_pid)
            reader_stream.events(connection, scope, UUID(active.cursor))
            reader_stream.snapshot(connection, scope)

    def wait_for_blocker(connection: Connection, pid: int, blocker: int) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if connection.scalar(
                text("SELECT :blocker=ANY(pg_blocking_pids(:pid))"),
                {"blocker": blocker, "pid": pid},
            ):
                return
            time.sleep(0.01)
        raise AssertionError("数据库没有形成预期的Run与Head等待顺序")

    with cancel_engine.connect() as connection:
        cancel_pid = connection.scalar(text("SELECT pg_backend_pid()"))
    assert isinstance(cancel_pid, int)
    cancel = context.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
    with ThreadPoolExecutor(max_workers=2) as executor:
        with service.engine.begin() as connection:
            set_scope(connection, scope)
            owner_pid = connection.scalar(text("SELECT pg_backend_pid()"))
            assert isinstance(owner_pid, int)
            connection.execute(
                text("SELECT run_id FROM runtime.stream_head WHERE run_id=:run FOR UPDATE"),
                {"run": run.run_id},
            ).one()
            reading = executor.submit(read_current_events)
            actual_reader = reader_pid.get(timeout=5)
            wait_for_blocker(connection, actual_reader, owner_pid)
            cancellation = executor.submit(
                canceller.cancel,
                cancel,
                run.run_id,
                int(active.version),
                "模拟并发读取与取消",
                "SIMULATED-lock-cancel",
            )
            wait_for_blocker(connection, cancel_pid, actual_reader)
        reading.result(timeout=10)
        final, changed = cancellation.result(timeout=10)
    assert changed is True and final.execution_state.value == "Cancelled"
    reader_engine.dispose()
    cancel_engine.dispose()
    service.engine.dispose()


@pytest.mark.parametrize("kind", ["HUMAN", "DEVICE", "UNKNOWN_WRITE"])
def test_final_wait_runs_registered_completion_check_without_creating_transition_job(
    kind: str,
) -> None:
    service, provider, context, request = scenario(
        (NodeDefinition("gate", complete_when_wait_resolved=True),)
    )
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-final-gate")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, kind, context.executor_id)
    if kind == "UNKNOWN_WRITE":
        source.register_unknown(wait)
        action_result(service, scope, wait.object_id, 1, "Unknown")
    waiting = service.persist_wait(lease, wait, lease.run_version)
    provider.completion_receipts.add((run.run_id, "SIMULATED-goal-v1"))
    if kind == "HUMAN":
        decide = context.model_copy(update={"resource_id": wait.wait_id, "action": "wait.decide"})
        service.decide_wait(
            decide,
            wait.wait_id,
            WaitDecisionInput.model_validate(
                {
                    "decision": {"kind": "APPROVE"},
                    "parameter_hash": "a" * 64,
                    "expected_version": "1",
                    "evidence_refs": [],
                }
            ),
            "SIMULATED-final-approval",
        )
    else:
        result_ref = (
            action_result(service, scope, wait.object_id, 2, "Verified")
            if kind == "UNKNOWN_WRITE"
            else None
        )
        source.register_receipt(
            wait.wait_id,
            ExternalResolution(
                uuid4(),
                str(wait.source_ref),
                "SIMULATED-final-receipt",
                wait.object_version,
                wait.parameter_hash,
                "Succeeded" if kind == "UNKNOWN_WRITE" else "DeviceReady",
                True,
                result_ref,
            ),
        )
        service.resolve_external_wait(
            scope,
            wait.wait_id,
            int(waiting.version),
            str(wait.source_ref),
            "SIMULATED-final-receipt",
            source.query,
        )
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    assert service.get(read, run.run_id).run.execution_state.value == "Succeeded"
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        states = (
            connection.execute(
                text(
                    "SELECT event->'data'->'run'->>'execution_state' FROM runtime.stream_event "
                    "WHERE run_id=:run AND event->'data'->>'kind'='snapshot' ORDER BY sequence"
                ),
                {"run": run.run_id},
            )
            .scalars()
            .all()
        )
        assert states[-2:] == ["Running", "Succeeded"]
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.job WHERE run_id=:run"), {"run": run.run_id}
            )
            == 1
        )
    service.engine.dispose()


@pytest.mark.parametrize(
    "invalid_field",
    ["source_ref", "object_version", "parameter_hash", "postconditions_verified", "result_ref"],
)
def test_original_write_rejects_invalid_source_evidence(invalid_field: str) -> None:
    service, _, context, request = scenario()
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-original-evidence")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id)
    source.register_unknown(wait)
    action_result(service, scope, wait.object_id, 1, "Unknown")
    waiting = service.persist_wait(lease, wait, lease.run_version)
    actual = ExternalResolution(
        uuid4(),
        str(wait.source_ref),
        "SIMULATED-reliable-receipt",
        wait.object_version,
        wait.parameter_hash,
        "Succeeded",
        True,
        action_result(service, scope, wait.object_id, 2, "Verified"),
    )
    changes = {
        "source_ref": "SIMULATED-unrelated-source",
        "object_version": "SIMULATED-unrelated-version",
        "parameter_hash": "b" * 64,
        "postconditions_verified": False,
        "result_ref": action_result(service, scope, uuid4(), 1, "Verified"),
    }
    source.register_receipt(
        wait.wait_id, replace(actual, **{invalid_field: changes[invalid_field]})
    )
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    before = service.read_original_write(read, run.run_id, wait.wait_id)
    with pytest.raises(PermissionError):
        service.reconcile_original_write(
            read, run.run_id, wait.wait_id, int(waiting.version), "核查原请求", "invalid-source"
        )
    assert service.read_original_write(read, run.run_id, wait.wait_id) == before
    assert service.claim_step(scope, "runtime-compute", uuid4(), 60) is None
    service.engine.dispose()


@pytest.mark.parametrize("terminal", [False, True])
def test_multiple_original_effects_preserve_approved_unexecuted_work(terminal: bool) -> None:
    service, _, context, request = scenario(
        (NodeDefinition("effect"), NodeDefinition("following", ("effect",)))
    )
    source = SimulatedSourceReader()
    service.effects = source
    run = service.create(context, request, "SIMULATED-multiple-effects")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    waits = tuple(
        waiting_condition(scope, lease, "UNKNOWN_WRITE", context.executor_id) for _ in range(2)
    )
    for wait in waits:
        source.register_unknown(wait)
        action_result(service, scope, wait.object_id, 1, "Unknown")
    current = service.persist_waits(lease, waits, lease.run_version)
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    if terminal:
        cancel = context.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
        current, _ = service.cancel(
            cancel, run.run_id, int(current.version), "模拟取消", "SIMULATED-multiple-stop"
        )
    for wait, outcome in zip(waits, ("NotExecuted", "Succeeded"), strict=True):
        reference = action_result(
            service,
            scope,
            wait.object_id,
            2,
            "Verified" if outcome == "Succeeded" else "NotExecuted",
        )
        resolution = "SIMULATED-original-" + str(wait.wait_id)
        source.register_receipt(
            wait.wait_id,
            ExternalResolution(
                event_id=uuid4(),
                source_ref=str(wait.source_ref),
                resolution_ref=resolution,
                object_version=wait.object_version,
                parameter_hash=wait.parameter_hash,
                outcome=outcome,
                postconditions_verified=True,
                result_ref=reference,
                safe_retry_approval_ref=uuid4() if outcome == "NotExecuted" else None,
            ),
        )
        receipt = service.reconcile_original_write(
            read,
            run.run_id,
            wait.wait_id,
            int(current.version),
            "核对已登记的原写入",
            f"SIMULATED-source-lookup-{wait.wait_id}",
        )
        assert receipt.status == outcome and receipt.late is terminal
        assert (receipt.safe_retry_approval_ref is not None) == (outcome == "NotExecuted")
        current = service.get(read, run.run_id).run
    if terminal:
        current = service.create(
            context,
            request.model_copy(update={"resumed_from_run_id": run.run_id}),
            "SIMULATED-multiple-continue",
            read,
        )
        scope = RunScope(run.environment_id, run.organization_id, current.run_id)
        current = service.activate(scope, int(current.version), authorized=True)
    assert current.execution_state.value == "Running"
    claimed = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert claimed is not None
    with service.engine.connect() as connection:
        set_scope(connection, scope)
        assert (
            connection.scalar(
                text("SELECT node_key FROM runtime.step WHERE step_id=:step"),
                {"step": claimed.step_id},
            )
            == "effect"
        )
    service.engine.dispose()
