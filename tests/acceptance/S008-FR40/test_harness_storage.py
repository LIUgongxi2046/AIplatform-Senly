import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns
from uuid import UUID, uuid4

import pytest
from senly.contracts.governance_upgrade_models import (
    HarnessProfilePatchInput,
    HookDecision,
    HookMountPoint,
    SandboxExecutionRecord,
    Scope,
    TrajectoryReplayRequest,
)
from senly.governance.audit import AuditStore
from senly.harness.evaluation import reserve_assessment_tokens
from senly.harness.hooks import HookRule
from senly.harness.isolation import SimulatedIsolation, SimulatedSandboxJobs
from senly.harness.ledger import HookLedger
from senly.harness.replay import replay_profile
from senly.harness.runtime import RuntimeHarness
from senly.harness.store import (
    HarnessStore,
    hooks,
    online_rules,
    profiles,
    sandbox_jobs,
    sandboxes,
    scoped_transaction,
)
from senly.identity.errors import IdentityFailure
from senly.runtime.results import RunScope
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from deploy.simulation_run_scenario import scenario


def _restricted_engine() -> Engine:
    url = make_url(os.environ["SENLY_TEST_DATABASE_URL"]).set(username="senly_harness")
    return create_engine(url, hide_parameters=True)


@pytest.mark.parametrize("additional_points", [(), (
    HookMountPoint.BeforeModelSend, HookMountPoint.PreToolUse, HookMountPoint.PostToolUse,
)], ids=["admission-only", "multiple-hooks-per-step"])
def test_bound_run_persists_admission_audit_and_replays_terminal_observation(
    additional_points: tuple[HookMountPoint, ...],
) -> None:
    services, _, actor, request = scenario()
    sandbox_id, profile_id, project_id = uuid4(), uuid4(), uuid4()
    scope = {"environment_id": actor.environment_id, "organization_id": actor.organization_id}
    with scoped_transaction(services.engine, actor) as connection:
        connection.execute(text("""
            INSERT INTO catalog.project (
                environment_id, organization_id, project_id, version, created_at, created_by
            ) VALUES (:environment_id,:organization_id,:project,1,now(),:principal);
        """), {**scope, "project": project_id, "principal": actor.executor_id})
        connection.execute(text("""
            INSERT INTO catalog.project_revision (
                environment_id, organization_id, project_id, revision, name, owner_id,
                definition, recorded_at, recorded_by
            ) VALUES (:environment_id,:organization_id,:project,1,
                      'SIMULATED Inventory',:principal,'{}',now(),:principal)
        """), {**scope, "project": project_id, "principal": actor.executor_id})
        connection.execute(text("""
            INSERT INTO catalog.application (
                environment_id, organization_id, application_id, project_id,
                version, created_at, created_by
            ) VALUES (:environment_id,:organization_id,:application,:project,1,now(),:principal)
        """), {
            **scope, "application": request.application_id, "project": project_id,
            "principal": actor.executor_id,
        })
        connection.execute(text("""
            INSERT INTO catalog.application_revision (
                environment_id, organization_id, application_id, revision, name, owner_id,
                definition, recorded_at, recorded_by
            ) VALUES (:environment_id,:organization_id,:application,1,
                      'SIMULATED Inventory',:principal,'{}',now(),:principal)
        """), {**scope, "application": request.application_id, "principal": actor.executor_id})
        connection.execute(sandboxes.insert().values(
            environment_id=actor.environment_id, sandbox_profile_id=sandbox_id,
            code="SIMULATED-FR40-bound", runtime_kind="OSS07_GVISOR_PY312",
            image_digest="1" * 64, cpu_millicores=250, memory_mib=256,
            network_policy="EGRESS_DENY", timeout_sec=15,
        ))
        connection.execute(profiles.insert().values(
            **scope, profile_id=profile_id, code="inventory", name="库存异常处置",
            revision="1", status="Active", offline_gate_status="Passed", canary_pct=0,
            max_turns=6, max_tool_calls=15, max_wall_sec=300, no_progress_limit=2,
            context_token_budget=1000, sandbox_profile_id=sandbox_id, created_by=actor.executor_id,
        ))
        connection.execute(text("""
            INSERT INTO harness.harness_profile_binding (
                environment_id, organization_id, application_id, active_profile_id
            ) VALUES (:environment_id,:organization_id,:application,:profile)
        """), {**scope, "application": request.application_id, "profile": profile_id})
    audit = AuditStore(services.results.registry)
    harness = RuntimeHarness(services.stream, HookLedger(audit), uuid4())
    services.harness = harness
    run = services.create(actor, request, "SIMULATED-FR40-harness-attached")
    run_scope = RunScope(actor.environment_id, actor.organization_id, run.run_id)
    with scoped_transaction(services.engine, actor) as connection:
        pin = harness.pin(connection, actor, request.application_id, run.run_id)
        assert pin is not None
        step_id = connection.scalar(text("SELECT step_id FROM runtime.step WHERE run_id=:run"),
                                    {"run": run.run_id})
        assert isinstance(step_id, UUID)
        for point in additional_points:
            harness.record(connection, run_scope, actor, pin, step_id, point,
                           {"schema": {"valid": True}})
        run = services.stream.snapshot(connection, run_scope).run
    services.cancel(actor.model_copy(update={
        "resource_id": run.run_id, "action": "run.cancel",
    }), run.run_id, int(run.version), "验证当前取消轨迹", "SIMULATED-FR40-cancel-bound")
    engine = _restricted_engine()
    store = HarnessStore(engine)
    decisions = store.hook_history(actor, run_id=run.run_id)
    expected_points = (HookMountPoint.InputAdmission, *additional_points)
    assert len(decisions) == len(expected_points)
    by_point = {entry.mount_point: entry for entry in decisions}
    admission = by_point[HookMountPoint.InputAdmission]
    assert admission.mount_point is HookMountPoint.InputAdmission
    assert admission.policy_id is None and admission.audit_event_id is not None
    with scoped_transaction(services.engine, actor) as connection:
        evidence = connection.execute(text("""
            SELECT event FROM runtime.stream_event
            WHERE run_id=:run AND event->>'event_type'='audit.updated'
        """), {"run": run.run_id}).scalars().all()
        snapshot = connection.execute(text("""
            SELECT snapshot_id,profile_id,profile_revision,final_status,steps_summary
            FROM harness.trajectory_snapshot WHERE run_id=:run
        """), {"run": run.run_id}).one()
        for point in expected_points:
            decision = by_point[point]
            assert audit.get(connection, actor, decision.audit_event_id).step_id == step_id
    assert {item["data"]["object_id"] for item in evidence} == {
        str(item.record_id) for item in decisions
    }
    assert (snapshot.profile_id, snapshot.profile_revision, snapshot.final_status) == (
        profile_id, "1", "Cancelled",
    )
    assert [item["mount_point"] for item in snapshot.steps_summary] == [
        point.value for point in expected_points
    ]
    diff = replay_profile(store, actor, snapshot.snapshot_id, TrajectoryReplayRequest(
        snapshot_id=snapshot.snapshot_id, target_profile_id=profile_id,
        fix_tool_observations=True,
    ))
    assert diff.external_write_count == 0
    assert [step.diff_kind.value for step in diff.step_diffs] == ["MATCHED"] * len(expected_points)
    assert [step.replay_summary for step in diff.step_diffs] == [
        f"{point.value} Allow" for point in expected_points
    ]
    engine.dispose()
    services.engine.dispose()


def test_canary_patch_and_scoped_storage() -> None:
    services, _, context, _ = scenario()
    sandbox_id, profile_id = uuid4(), uuid4()
    scope = {"environment_id": context.environment_id,
             "organization_id": context.organization_id}
    with scoped_transaction(services.engine, context) as connection:
        connection.execute(sandboxes.insert().values(
            environment_id=context.environment_id, sandbox_profile_id=sandbox_id,
            code="SIMULATED-FR40", runtime_kind="OSS07_GVISOR_PY312", image_digest="1" * 64,
            cpu_millicores=250, memory_mib=256, network_policy="EGRESS_DENY", timeout_sec=15,
        ))
        connection.execute(profiles.insert().values(
            **scope, profile_id=profile_id, code="inventory", name="库存异常处置",
            revision="2", status="Canary", offline_gate_status="Passed", canary_pct=10,
            max_turns=6, max_tool_calls=15, max_wall_sec=300, no_progress_limit=2,
            context_token_budget=1000, sandbox_profile_id=sandbox_id,
            created_by=context.executor_id,
        ))
    engine = _restricted_engine()
    store = HarnessStore(engine)
    result = store.patch_profile(
        context, profile_id, "1", HarnessProfilePatchInput(expected_version="1", canary_pct=20),
    )
    assert (result.version, result.canary_pct, result.max_turns) == ("2", 20, 6)
    with pytest.raises(IdentityFailure) as conflict:
        store.patch_profile(
            context, profile_id, "1", HarnessProfilePatchInput(expected_version="1", canary_pct=30),
        )
    assert conflict.value.status_code == 409
    with pytest.raises(IdentityFailure) as denied:
        store.patch_profile(
            context.model_copy(update={"organization_id": uuid4()}), profile_id, "2",
            HarnessProfilePatchInput(expected_version="2", canary_pct=30),
        )
    assert denied.value.status_code == 404
    engine.dispose()
    services.engine.dispose()


def test_hook_decisions_are_persisted_with_audit_under_concurrent_load() -> None:
    services, _, actor, request = scenario()
    run = services.create(actor, request, "SIMULATED-FR40-hook-ledger")
    context = actor.model_copy(update={
        "resource_id": run.run_id, "action": "harness.hook.evaluate",
    })
    policy_id, allow_id, retention = uuid4(), uuid4(), uuid4()
    predicate = {"op": "cmp", "field": "approval.valid", "comparator": "ne", "value": True}
    with scoped_transaction(services.engine, context) as connection:
        step_id: UUID = connection.execute(
            text("SELECT step_id FROM runtime.step WHERE run_id=:run_id"), {"run_id": run.run_id},
        ).scalar_one()
        connection.execute(hooks.insert().values(
            environment_id=context.environment_id, organization_id=context.organization_id,
            policy_id=policy_id, code="inventory-approval", name="库存审批",
            mount_point="PreToolUse", priority=100, scope="ENTERPRISE_MANDATORY", mandatory=True,
            decision="Deny", ast_json=predicate,
        ))
        connection.execute(hooks.insert().values(
            environment_id=context.environment_id, organization_id=context.organization_id,
            policy_id=allow_id, code="application-template", name="库存应用模板",
            mount_point="PreToolUse", priority=1, scope="APP_TEMPLATE", mandatory=False,
            decision="Allow", ast_json=predicate, enabled=False,
        ))
    engine = _restricted_engine()
    audit = AuditStore(services.results.registry)
    ledger = HookLedger(audit)
    rules = (
        HookRule(allow_id, 1, HookMountPoint.PreToolUse, 1, Scope.APP_TEMPLATE, HookDecision.Allow,
                 predicate),
        HookRule(policy_id, 1, HookMountPoint.PreToolUse, 100, Scope.ENTERPRISE_MANDATORY,
                 HookDecision.Deny, predicate),
    )
    store = HarnessStore(engine)
    manage = actor.model_copy(update={
        "resource_id": allow_id, "action": "harness.hook.manage",
    })
    with pytest.raises(IdentityFailure) as conflict:
        store.toggle_hook(manage, allow_id, "1", True)
    assert conflict.value.code == "HOOK_POLICY_CONFLICT"

    def check(_: int) -> tuple[UUID, int, int]:
        start = perf_counter_ns()
        with scoped_transaction(engine, context) as connection:
            entry = ledger.record(
                connection, context, run.run_id, step_id, HookMountPoint.PreToolUse,
                rules, {"approval": {"valid": False}}, retention,
            )
        assert entry.audit_event_id is not None
        return entry.audit_event_id, entry.latency_ms, perf_counter_ns() - start

    with ThreadPoolExecutor(max_workers=4) as pool:
        observed = list(pool.map(check, range(40)))
    history = store.hook_history(context, run_id=run.run_id)
    assert len(history) == len(observed) == 40
    assert all(item.step_id == step_id and item.decision == HookDecision.Deny for item in history)
    assert {item.audit_event_id for item in history} == {event for event, _, _ in observed}
    with scoped_transaction(engine, context) as connection:
        audit_runs = {audit.get(connection, context, event).run_id for event, _, _ in observed}
        assert audit_runs == {run.run_id}
    p95_rule = sorted(item[1] for item in observed)[37]
    p95_total = sorted(item[2] for item in observed)[37] / 1_000_000
    print(f"FR40 Hook: n=40 concurrency=4 rule_p95_ms={p95_rule} ledger_p95_ms={p95_total:.3f}")
    assert p95_rule <= 50
    engine.dispose()
    services.engine.dispose()


def test_concurrent_budget_reservations_stop_at_daily_cap_and_leave_run_unchanged() -> None:
    services, _, actor, request = scenario()
    run = services.create(actor, request, "SIMULATED-FR40-eval-budget")
    cancel = actor.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
    services.cancel(
        cancel, run.run_id, int(run.version), "模拟库存确认结束", "SIMULATED-FR40-cancel",
    )
    read = actor.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    before = services.get(read, run.run_id)
    assert before.run.execution_state.value == "Cancelled"
    rule_id, today = uuid4(), datetime.now(UTC).date()
    context = actor.model_copy(update={"resource_id": rule_id, "action": "harness.eval.reserve"})
    with scoped_transaction(services.engine, context) as connection:
        connection.execute(online_rules.insert().values(
            environment_id=context.environment_id, organization_id=context.organization_id,
            rule_id=rule_id, application_id=request.application_id, sample_rate_pct=100,
            daily_token_budget=1000, budget_day=today,
        ))
    engine = _restricted_engine()

    def reserve(candidate_id: UUID) -> bool:
        with scoped_transaction(engine, context) as connection:
            return reserve_assessment_tokens(connection, context, rule_id, candidate_id, 100, today)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, [run.run_id, *(uuid4() for _ in range(19))])) == 10
    with scoped_transaction(engine, context) as connection:
        row = connection.execute(online_rules.select().where(
            online_rules.c.rule_id == rule_id,
        )).one()
        assert row.used_tokens_today == row.daily_token_budget == 1000
        assert not row.enabled
    after = services.get(read, run.run_id)
    assert before.run.version == after.run.version
    assert before.run.execution_state == after.run.execution_state
    engine.dispose()
    services.engine.dispose()


def test_sandbox_worker_persists_success_and_nonzero_exit(tmp_path: Path) -> None:
    services, _, actor, request = scenario()
    run = services.create(actor, request, "SIMULATED-FR40-sandbox")
    sandbox_id = uuid4()
    context = actor.model_copy(update={
        "resource_id": run.run_id, "action": "harness.sandbox.execute",
    })
    with scoped_transaction(services.engine, context) as connection:
        step_id: UUID = connection.execute(text(
            "SELECT step_id FROM runtime.step WHERE run_id=:run_id",
        ), {"run_id": run.run_id}).scalar_one()
        connection.execute(sandboxes.insert().values(
            environment_id=context.environment_id, sandbox_profile_id=sandbox_id,
            code="SIMULATED-J11", runtime_kind="OSS07_GVISOR_PY312", image_digest="3" * 64,
            cpu_millicores=250, memory_mib=256, network_policy="EGRESS_DENY", timeout_sec=10,
        ))
    engine = _restricted_engine()
    worker = SimulatedSandboxJobs(engine, SimulatedIsolation(tmp_path), mode="SIMULATED")
    completed = worker.execute(context, sandbox_id, run.run_id, step_id, uuid4(), b"receipt")
    assert completed.exit_code == 0 and completed.cleanup_status.value == "Cleaned"
    failed_id = uuid4()
    with pytest.raises(IdentityFailure) as failed:
        worker.execute(context, sandbox_id, run.run_id, step_id, failed_id, b"")
    assert failed.value.code == "SANDBOX_NONZERO_EXIT"
    saved = {
        item.job_id: item for item in HarnessStore(engine).records(
            sandbox_jobs, context, SandboxExecutionRecord, sandbox_jobs.c.started_at,
        )
    }
    assert saved[completed.job_id] == completed
    assert saved[failed_id].exit_code == 2
    assert saved[failed_id].cleanup_status.value == "Cleaned"
    assert not list(tmp_path.iterdir())
    engine.dispose()
    services.engine.dispose()
