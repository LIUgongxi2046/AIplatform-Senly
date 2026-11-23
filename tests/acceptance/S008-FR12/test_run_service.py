import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from senly.content.errors import ContentFailure
from senly.content.sources import verify_source_authority
from senly.contracts.core_models import WaitDecisionInput
from senly.contracts.models import (
    Authority,
    BusinessState,
    CreateRunRequest,
    ErrorEnvelope,
    RecoveryAction,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.runtime_models import WaitResult
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.queue import RuntimeQueue
from senly.runtime.results import ResultStore, RunScope, set_scope
from senly.runtime.service import RunService
from senly.runtime.simulation_parse import (
    PARSE_INPUT_SCHEMA,
    PARSE_NODE_KEY,
    PARSE_QUEUE,
    simulated_parse_manifest,
)
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection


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
    documents = {
        path.name: json.loads(path.read_text())
        for path in (root / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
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
    registry = SchemaRegistry(documents.pop("shared.schema.json"), [
        *documents.values(), input_schema, answer_schema, PARSE_INPUT_SCHEMA,
    ])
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


def test_step_failure_uses_callers_transaction_and_preserves_public_entry() -> None:
    service, _, context, request = scenario((NodeDefinition("failure", queue="SIMULATED-failure"),))
    with service.engine.begin() as connection:
        run, _ = service.create_scheduled_in_transaction(
            connection, context, request, "SIMULATED-failure-run", "SIMULATED-failure", "failure"
        )
    scope = RunScope(context.environment_id, context.organization_id, run.run_id)
    lease = service.claim_step(scope, "SIMULATED-failure", uuid4(), 3600)
    assert lease is not None
    read = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    before = service.get(read, run.run_id).run
    error = ErrorEnvelope(
        code="SIMULATED_FAILURE",
        request_id=uuid4(),
        message="SIMULATED核查失败",
        recovery_action=RecoveryAction.READ_CURRENT,
        retryable=False,
        related_refs=[str(lease.step_id)],
    )
    with service.engine.connect() as connection:
        transaction = connection.begin()
        failed = service.fail_step_in_transaction(connection, lease, int(before.version), error)
        assert failed.execution_state.value == "Failed"
        transaction.rollback()
    unchanged = service.get(read, run.run_id).run
    assert unchanged.execution_state.value == "Running" and unchanged.version == before.version
    failed = service.fail_step(lease, int(before.version), error)
    assert failed.execution_state.value == "Failed"
    assert service.get(read, run.run_id).run.version == failed.version
    service.engine.dispose()


def test_parse_run_is_atomic_idempotent_and_scoped() -> None:
    service, _, context, request = scenario((NodeDefinition("parse", queue="parse"),))
    key = "SIMULATED-upload-complete"
    with service.engine.connect() as connection:
        transaction = connection.begin()
        first, first_job = service.create_scheduled_in_transaction(
            connection, context, request, key, "parse", "parse"
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.outbox WHERE aggregate_id=:run_id"),
                {"run_id": first.run_id},
            )
            > 0
        )
        transaction.rollback()
    with service.engine.begin() as connection:
        set_scope(
            connection, RunScope(context.environment_id, context.organization_id, first.run_id)
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.run WHERE run_id=:run_id"),
                {"run_id": first.run_id},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.outbox WHERE aggregate_id=:run_id"),
                {"run_id": first.run_id},
            )
            == 0
        )

    def submit(_: int) -> tuple[UUID, UUID]:
        with service.engine.begin() as connection:
            run, job_id = service.create_scheduled_in_transaction(
                connection, context, request, key, "parse", "parse"
            )
            return run.run_id, job_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, range(2)))
    assert results[0] == results[1]
    assert results[0][0] != first.run_id and results[0][1] != first_job
    with service.engine.begin() as connection:
        set_scope(
            connection, RunScope(context.environment_id, context.organization_id, results[0][0])
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.outbox WHERE aggregate_id=:run_id"),
                {"run_id": results[0][0]},
            )
            > 0
        )
    scope = RunScope(context.environment_id, context.organization_id, results[0][0])
    lease = service.claim_step(scope, "parse", uuid4(), 60)
    assert lease is not None and lease.job_id == results[0][1]
    denied = context.model_copy(update={"resource_id": uuid4()})
    with pytest.raises(PermissionError):
        with service.engine.begin() as connection:
            service.create_scheduled_in_transaction(
                connection, denied, request, key, "parse", "parse"
            )
    with pytest.raises(ValueError, match="事务"):
        with service.engine.connect() as connection:
            service.create_scheduled_in_transaction(
                connection, context, request, key, "parse", "parse"
            )
    with pytest.raises(ValueError, match="起始节点"):
        with service.engine.begin() as connection:
            service.create_scheduled_in_transaction(
                connection, context, request, key, "parse", "wrong-node"
            )
    with pytest.raises(ValueError):
        with service.engine.begin() as connection:
            changed = request.model_copy(
                update={"deadline_at": request.deadline_at + timedelta(seconds=1)}
            )
            service.create_scheduled_in_transaction(
                connection, context, changed, key, "parse", "parse"
            )
    service.engine.dispose()


def test_simulated_parse_manifest_with_restricted_content_role() -> None:
    service, _, context, request = scenario()
    document_id, source_id, license_id, retention_id, object_id = (uuid4() for _ in range(5))
    values = {
        "environment": context.environment_id,
        "organization": context.organization_id,
        "principal": context.executor_id,
        "purpose": context.purpose,
        "document": document_id,
        "source": source_id,
        "license": license_id,
        "retention": retention_id,
        "object": object_id,
        "checksum": "a" * 64,
    }
    source_owner_engine = create_engine(os.environ["SENLY_DATABASE_URL"], hide_parameters=True)
    with source_owner_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO content.source_revision "
                "(environment_id,organization_id,source_id,source_version,source_ref,owner_id,"
                "created_at) VALUES (:environment,:organization,:source,'1',"
                "'SIMULATED:parse-source',:principal,now())"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_current "
                "(environment_id,organization_id,source_id,source_version,acl_version,revision,"
                "active) VALUES (:environment,:organization,:source,'1',1,1,true)"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_license "
                "(environment_id,organization_id,license_ref,source_id,source_version,purpose,"
                "evidence_ref,valid_from,valid_until) VALUES (:environment,:organization,:license,"
                ":source,'1',:purpose,'SIMULATED:license',now()-interval '1 minute',"
                "now()+interval '1 hour')"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO content.retention_rule "
                "(environment_id,organization_id,retention_policy_id,purpose,retention_days,"
                "evidence_ref,valid_from,valid_until) VALUES (:environment,:organization,"
                ":retention,:purpose,1,'SIMULATED:retention',now()-interval '1 minute',"
                "now()+interval '1 hour')"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO content.source_acl "
                "(environment_id,organization_id,source_id,source_version,acl_version,"
                "principal_id,purpose,valid_from,valid_until) VALUES (:environment,:organization,"
                ":source,'1',1,:principal,:purpose,now()-interval '1 minute',"
                "now()+interval '1 hour')"
            ),
            values,
        )
        connection.execute(
            text(
                "INSERT INTO content.object_content "
                "(environment_id,organization_id,object_id,object_key,media_type,size_bytes,"
                "checksum,created_at) VALUES (:environment,:organization,:object,:document,"
                "'text/plain',1,:checksum,now())"
            ),
            {**values, "document": str(document_id)},
        )
        connection.execute(
            text(
                "INSERT INTO knowledge.document_version "
                "(environment_id,organization_id,doc_id,doc_version,source_id,source_version,"
                "original_object_ref,checksum,license_ref,retention_policy_id,acl_version,status) "
                "VALUES (:environment,:organization,:document,1,:source,'1',:object,:checksum,"
                ":license,:retention,1,'Draft')"
            ),
            values,
        )

    def document_authority(
        connection: Connection, current: TrustedExecutionContext, document: UUID, version: int
    ) -> None:
        row = (
            connection.execute(
                text(
                    "SELECT d.* FROM knowledge.document_version d JOIN content.object_content o "
                    "ON (o.environment_id,o.organization_id,o.object_id,o.checksum)="
                    "(d.environment_id,d.organization_id,d.original_object_ref,d.checksum) "
                    "WHERE d.environment_id=:environment AND d.organization_id=:organization "
                    "AND d.doc_id=:document AND d.doc_version=:version AND d.status='Draft' "
                    "FOR SHARE OF d"
                ),
                {
                    "environment": current.environment_id,
                    "organization": current.organization_id,
                    "document": document,
                    "version": version,
                },
            )
            .mappings()
            .one()
        )
        verify_source_authority(connection, current, row)

    service.manifests = simulated_parse_manifest(
        request.application_id, request.manifest_id, document_authority
    )
    request = CreateRunRequest.model_validate(
        {
            **request.model_dump(mode="json", exclude_unset=True),
            "input": {
                "text": "SIMULATED文档解析",
                "resource_ids": [str(document_id)],
                "variables": {"document_id": str(document_id), "document_version": "1"},
            },
        }
    )
    content_engine = create_engine(
        service.engine.url.set(username="senly_fr31_content"), hide_parameters=True
    )
    with content_engine.begin() as connection:
        assert connection.scalar(text("SELECT current_user")) == "senly_fr31_content"
        assert connection.scalar(
            text("SELECT NOT has_table_privilege(current_user,'runtime.run','DELETE')")
        )
        set_scope(connection, RunScope(context.environment_id, context.organization_id, uuid4()))
        run, job = service.create_scheduled_in_transaction(
            connection, context, request, "SIMULATED-content-parse", PARSE_QUEUE, PARSE_NODE_KEY
        )
    with content_engine.begin() as connection:
        set_scope(connection, RunScope(context.environment_id, context.organization_id, run.run_id))
        repeated = service.create_scheduled_in_transaction(
            connection, context, request, "SIMULATED-content-parse", PARSE_QUEUE, PARSE_NODE_KEY
        )
        assert (repeated[0].run_id, repeated[1]) == (run.run_id, job)
        set_scope(connection, RunScope(uuid4(), context.organization_id, run.run_id))
        assert (
            connection.scalar(
                text("SELECT count(*) FROM runtime.run WHERE run_id=:run"), {"run": run.run_id}
            )
            == 0
        )
    scope = RunScope(context.environment_id, context.organization_id, run.run_id)
    content_service = RunService(
        StreamStore(content_engine, service.results, timedelta(hours=1)),
        service.manifests,
        mode="SIMULATED",
    )
    read_context = context.model_copy(update={"resource_id": run.run_id, "action": "run.read"})
    snapshot = content_service.get(read_context, run.run_id)
    step_pointer = next(item for item in snapshot.resources if item.resource_type.value == "step")
    with content_engine.begin() as connection:
        result = service.results.read(connection, scope, UUID(step_pointer.result_ref))
        assert result.content["node_key"] == PARSE_NODE_KEY
    lease = service.claim_step(scope, PARSE_QUEUE, uuid4(), 60)
    assert lease is not None and lease.job_id == job
    invalid = request.model_copy(
        update={"input": request.input.model_copy(update={"variables": {"document_version": "1"}})}
    )
    with pytest.raises(ValueError, match="原文档"), content_engine.begin() as connection:
        set_scope(connection, scope)
        service.create_scheduled_in_transaction(
            connection, context, invalid, "SIMULATED-invalid-parse", PARSE_QUEUE, PARSE_NODE_KEY
        )
    without_resource = request.model_copy(
        update={"input": request.input.model_copy(update={"resource_ids": []})}
    )
    with pytest.raises(PermissionError, match="原文档"), content_engine.begin() as connection:
        set_scope(connection, scope)
        service.create_scheduled_in_transaction(
            connection,
            context,
            without_resource,
            "SIMULATED-missing-resource",
            PARSE_QUEUE,
            PARSE_NODE_KEY,
        )
    wrong_document = request.model_copy(
        update={"input": request.input.model_copy(update={"resource_ids": [uuid4()]})}
    )
    with pytest.raises(PermissionError, match="原文档"), content_engine.begin() as connection:
        set_scope(connection, scope)
        service.create_scheduled_in_transaction(
            connection,
            context,
            wrong_document,
            "SIMULATED-wrong-resource",
            PARSE_QUEUE,
            PARSE_NODE_KEY,
        )
    wrong_purpose = request.model_copy(update={"purpose": "SIMULATED-other-purpose"})
    with pytest.raises(PermissionError, match="用途"), content_engine.begin() as connection:
        set_scope(connection, scope)
        service.create_scheduled_in_transaction(
            connection,
            context,
            wrong_purpose,
            "SIMULATED-wrong-purpose",
            PARSE_QUEUE,
            PARSE_NODE_KEY,
        )
    with pytest.raises(ValueError, match="调用方事务"):
        service.create(context, request, "SIMULATED-without-transaction")
    with source_owner_engine.begin() as connection:
        connection.execute(
            text("UPDATE content.source_acl SET revoked_at=now() WHERE source_id=:source"),
            values,
        )
    with pytest.raises(ContentFailure), content_engine.begin() as connection:
        set_scope(connection, scope)
        service.create_scheduled_in_transaction(
            connection, context, request, "SIMULATED-content-parse", PARSE_QUEUE, PARSE_NODE_KEY
        )
    content_engine.dispose()
    source_owner_engine.dispose()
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
        set_scope(connection, scope)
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
