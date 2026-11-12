import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.contracts.core_models import WaitDecisionInput
from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.contracts.registry import SchemaRegistry
from senly.contracts.runtime_models import WaitResult
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.queue import RuntimeQueue
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text


def actor(environment: UUID, organization: UUID, principal: UUID, resource: UUID, action: str):
    return TrustedExecutionContext(
        environment_id=environment,
        organization_id=organization,
        resource_id=resource,
        action=action,
        purpose="SIMULATED-FR12",
        initiator_id=principal,
        executor_id=principal,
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
        checked_at=datetime.now(UTC),
    )


def scenario(nodes: tuple[NodeDefinition, ...] = (NodeDefinition("compute"),)):
    root = Path(__file__).parents[3]
    documents = [
        json.loads((root / "design/lld" / name).read_text())
        for name in [
            "shared.schema.json",
            "core.schema.json",
            "runtime.schema.json",
            "tools.schema.json",
            "metering.schema.json",
        ]
    ]
    input_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:senly:simulation:runtime-input:1.0.0",
        "type": "object",
        "additionalProperties": False,
    }
    answer_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:senly:simulation:human-answer:1.0.0",
        "type": "object",
        "required": ["reason"],
        "properties": {"reason": {"type": "string", "minLength": 1}},
        "additionalProperties": False,
    }
    registry = SchemaRegistry(documents[0], [*documents[1:], input_schema, answer_schema])
    versions = {
        "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
        "urn:senly:lld:shared:1.0.0#/$defs/MessageContent": "1.0.0",
        "urn:senly:lld:shared:1.0.0#/$defs/MessageResult": "1.0.0",
        "urn:senly:lld:tools:1.0.0#/$defs/ActionResult": "1.0.0",
        "urn:senly:simulation:human-answer:1.0.0": "1.0.0",
    }
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    results = ResultStore(registry, versions)
    app_id, manifest_id = uuid4(), uuid4()
    admission = Admission(
        app_id,
        manifest_id,
        "urn:senly:simulation:runtime-input:1.0.0",
        "SIMULATED-goal-v1",
        nodes,
        BusinessState(
            authority=Authority.NOT_APPLICABLE,
            object_id=None,
            state=None,
            version=None,
            evidence_refs=[],
            not_applicable_reason="SIMULATED运行目标没有源交易",
        ),
    )
    provider = SimulatedManifestProvider({manifest_id: admission})
    service = RunService(
        StreamStore(engine, results, timedelta(hours=1)), provider, mode="SIMULATED"
    )
    context = actor(uuid4(), uuid4(), uuid4(), app_id, "application.run")
    request = CreateRunRequest.model_validate(
        {
            "application_id": str(app_id),
            "manifest_id": str(manifest_id),
            "input": {"text": "SIMULATED持久运行", "resource_ids": [], "variables": {}},
            "purpose": context.purpose,
            "deadline_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }
    )
    return service, provider, context, request


def test_create_duplicate_conflict_and_scope_read() -> None:
    service, _, context, request = scenario()
    run = service.create(context, request, "SIMULATED-create")
    assert run.execution_state.value == "Created"
    assert service.create(context, request, "SIMULATED-create").run_id == run.run_id
    revised = request.model_copy(update={"deadline_at": request.deadline_at + timedelta(seconds=1)})
    with pytest.raises(ValueError):
        service.create(context, revised, "SIMULATED-create")
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    assert service.get(read, run.run_id).run.initiator_id == context.initiator_id
    with pytest.raises(PermissionError):
        service.get(context, run.run_id)
    service.engine.dispose()


def test_cancel_is_persistent_terminal_and_never_reopens() -> None:
    service, _, context, request = scenario()
    run = service.create(context, request, "SIMULATED-create")
    cancel = context.model_copy(update={"resource_id": run.run_id, "action": "run.cancel"})
    stopped, changed = service.cancel(
        cancel, run.run_id, int(run.version), "SIMULATED停止", "cancel-1"
    )
    assert changed is True
    assert stopped.execution_state.value == "Cancelled"
    repeated, changed = service.cancel(
        cancel, run.run_id, int(run.version), "SIMULATED停止", "cancel-1"
    )
    assert changed is False
    assert repeated.version == stopped.version
    with pytest.raises(ValueError):
        service.cancel(cancel, run.run_id, int(run.version), "另一原因", "cancel-1")
    with pytest.raises(ValueError):
        service.activate(
            RunScope(run.environment_id, run.organization_id, run.run_id),
            int(stopped.version),
            authorized=True,
        )
    service.engine.dispose()


def test_human_wait_releases_worker_and_resolves_only_original_condition() -> None:
    service, _, context, request = scenario()
    run = service.create(context, request, "SIMULATED-create")
    scope = RunScope(run.environment_id, run.organization_id, run.run_id)
    run = service.activate(scope, int(run.version), authorized=True)
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait_id = uuid4()
    object_id = uuid4()
    expires_at = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    wait = WaitResult.model_validate(
        {
            "schema_version": "1.0.0",
            **{key: str(value) for key, value in scope.parameters().items()},
            "step_id": str(lease.step_id),
            "wait_id": str(wait_id),
            "version": "1",
            "kind": "HUMAN",
            "status": "Pending",
            "object_id": str(object_id),
            "object_version": "1",
            "parameter_hash": "a" * 64,
            "responsible_principal_id": str(context.executor_id),
            "responsible_role": None,
            "expires_at": expires_at,
            "wake_condition_ref": "SIMULATED-human-approval",
            "question": {
                "question_type": "CONFIRM_ACTION",
                "prompt_text": "确认继续模拟计算",
                "object_ref": str(object_id),
                "parameter_hash": "a" * 64,
                "expires_at": expires_at,
            },
            "answer_schema": None,
            "source_ref": None,
            "decision_ref": None,
            "resolution_ref": None,
            "evidence_refs": [],
        }
    )
    waiting = service.persist_wait(lease, wait, lease.run_version)
    assert waiting.execution_state.value == "WaitingHuman"
    with service.engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT status FROM runtime.job WHERE job_id=:id"), {"id": lease.job_id}
            )
            == "Cancelled"
        )
    decision = WaitDecisionInput.model_validate(
        {
            "decision": {"kind": "APPROVE"},
            "parameter_hash": "a" * 64,
            "expected_version": "1",
            "evidence_refs": [],
        }
    )
    decide = context.model_copy(update={"resource_id": wait_id, "action": "wait.decide"})
    result = service.decide_wait(decide, wait_id, decision, "SIMULATED-approve")
    assert service.decide_wait(decide, wait_id, decision, "SIMULATED-approve") == result
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    assert service.get(read, run.run_id).run.execution_state.value == "Running"
    service.engine.dispose()


def test_claim_step_filters_exact_run_with_older_work_in_same_queue() -> None:
    service, _, context, request = scenario()
    earlier = service.create(context, request, "SIMULATED-earlier-run")
    earlier_scope = RunScope(earlier.environment_id, earlier.organization_id, earlier.run_id)
    service.activate(earlier_scope, int(earlier.version), authorized=True)
    target = service.create(context, request, "SIMULATED-target-run")
    target_scope = RunScope(target.environment_id, target.organization_id, target.run_id)
    service.activate(target_scope, int(target.version), authorized=True)
    claimed = service.claim_step(target_scope, "runtime-compute", uuid4(), 60)
    assert claimed is not None
    assert (claimed.environment_id, claimed.organization_id, claimed.run_id) == (
        target.environment_id,
        target.organization_id,
        target.run_id,
    )
    ordinary = RuntimeQueue(service.engine).claim(
        earlier.environment_id, earlier.organization_id, "runtime-compute", uuid4(), 60
    )
    assert ordinary is not None and ordinary.run_id == earlier.run_id
    assert ordinary.step_id != claimed.step_id
    service.engine.dispose()
