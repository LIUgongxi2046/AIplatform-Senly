import os
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from senly.contracts.models import CreateRunRequest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.runtime.admission import SCHEMA_DEBUG_REPORT, Admission, NodeDefinition
from senly.runtime.messages import MessageWriter
from senly.runtime.results import RunScope, set_scope
from senly.runtime.schema_debug import SchemaDebug
from senly.runtime.service import RunService
from senly.runtime.workflow_debug import WORKFLOW_DEBUG_OUTPUT
from sqlalchemy import create_engine, text
from test_run_recovery import waiting_condition
from test_run_service import actor
from test_runtime_api import grant, runtime_client

from tests.security.test_request_identity import IdentityEnvironment


def active_run(
    environment: IdentityEnvironment,
    client: TestClient,
    service: RunService,
    request: CreateRunRequest,
    key: str,
) -> tuple[UUID, RunScope, dict[str, str]]:
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": key,
    }
    created = client.post(
        "/api/v1/runs",
        json=request.model_dump(mode="json", exclude_unset=True),
        headers=headers,
    )
    assert created.status_code == 202, created.text
    assert created.json()["execution_state"] == "Running"
    run_id = UUID(created.json()["run_id"])
    scope = RunScope(
        environment.settings.environment_id,
        environment.identity.memberships[0].organization_id,
        run_id,
    )
    grant(environment, run_id, "run.read")
    return run_id, scope, headers


def test_unconfigured_trigger_exposes_no_schedule_projection(
    environment: IdentityEnvironment,
) -> None:
    client, service, publication, request = runtime_client(environment)
    manifest = publication.admissions[request.manifest_id]
    publication.admissions[request.manifest_id] = Admission(
        manifest.application_id, manifest.manifest_id, manifest.input_schema_ref,
        manifest.completion_rule_ref, (NodeDefinition("trigger-schedule"),),
        manifest.business_state,
    )
    grant(environment, request.application_id, "application.run")
    _, _, headers = active_run(environment, client, service, request, "SIMULATED-no-cron")
    response = client.get("/api/v1/triggers", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["schedule"] is None


def test_technical_directory_filters_counts_and_reopens_original_run(
    environment: IdentityEnvironment,
) -> None:
    client, service, publication, request = runtime_client(environment)
    manifest = publication.admissions[request.manifest_id]
    project_id = uuid4()
    other_project = uuid4()
    grant(environment, request.application_id, "application.run")
    publication.admissions[request.manifest_id] = replace(manifest, project_id=project_id)
    older, _, headers = active_run(environment, client, service, request, "SIMULATED-R01-older")
    original, _, _ = active_run(environment, client, service, request, "SIMULATED-R01-current")
    other_request = request.model_copy(update={"application_id": uuid4(), "manifest_id": uuid4()})
    publication.admissions[other_request.manifest_id] = replace(
        manifest, application_id=other_request.application_id,
        manifest_id=other_request.manifest_id, project_id=other_project,
    )
    grant(environment, other_request.application_id, "application.run")
    active_run(environment, client, service, other_request, "SIMULATED-R01-other-project")

    path = "/api/v1/runtime/technical-runs"
    filters = {"project_id": str(project_id), "kind": "service", "limit": 1}
    first = client.get(path, params=filters, headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["summary"] == {"total": "2", "debug": "0", "service": "2", "failed": "0"}
    assert body["total_count"] == "2"
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert (item["run_id"], item["project_id"], item["kind"]) == (
        str(original), str(project_id), "service",
    )
    assert item["manifest_id"] == str(request.manifest_id)
    assert item["elapsed_ms"] is None
    assert body["next_cursor"]

    second = client.get(path, params={**filters, "cursor": body["next_cursor"]}, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["as_of"] == body["as_of"]
    assert [record["run_id"] for record in second.json()["items"]] == [str(older)]
    assert second.json()["next_cursor"] is None
    mismatch = client.get(path, params={
        **filters, "cursor": body["next_cursor"], "project_id": str(other_project),
    }, headers=headers)
    assert mismatch.status_code == 403, mismatch.text

    found = client.get(path, params={**filters, "search": str(older)[:8]}, headers=headers)
    assert found.status_code == 200, found.text
    assert found.json()["total_count"] == "1"
    assert [record["run_id"] for record in found.json()["items"]] == [str(older)]
    empty = client.get(path, params={**filters, "execution_state": "Succeeded"}, headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["items"] == [] and empty.json()["total_count"] == "0"
    assert empty.json()["summary"] == body["summary"]

    detail_path = f"/api/v1/runs/{original}/technical"
    detail = client.get(detail_path, params=filters, headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["run"]["run_id"] == item["run_id"]
    assert detail.json()["run"]["manifest_id"] == item["manifest_id"]
    assert detail.json()["admission"]["project_id"] == item["project_id"]
    assert client.get(detail_path, params={
        "project_id": str(other_project), "kind": "service",
    }, headers=headers).status_code == 403
    assert client.get(detail_path, params={
        "project_id": str(project_id), "kind": "debug",
    }, headers=headers).status_code == 403

    record = environment.identity
    environment.identity = record.model_copy(update={
        "policy_version": str(int(record.policy_version) + 1),
        "grants": tuple(grant for grant in record.grants if grant.resource_id != original),
    })
    environment.store.put_identity(environment.identity)
    refreshed = client.get(path, params=filters, headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["summary"]["total"] == "1"
    assert [record["run_id"] for record in refreshed.json()["items"]] == [str(older)]
    assert client.get(detail_path, headers=headers).status_code == 403
    service.engine.dispose()


def test_decision_revocation_before_transaction_preserves_original_wait(
    environment: IdentityEnvironment,
) -> None:
    revoke = False

    def revoke_decision_grant(request: Request) -> None:
        nonlocal revoke
        if not revoke:
            return
        revoke = False
        wait_id = UUID(request.path_params["wait_id"])
        original = environment.identity
        updated = original.model_copy(update={
            "policy_version": str(int(original.policy_version) + 1),
            "grants": tuple(item for item in original.grants if (
                item.resource_id, item.action,
            ) != (wait_id, "wait.decide")),
        })
        environment.store.put_identity(updated)
        environment.identity = updated

    client, service, _, request = runtime_client(
        environment, after_wait_authorize=revoke_decision_grant,
    )
    grant(environment, request.application_id, "application.run")
    run_id, scope, headers = active_run(environment, client, service, request, "SIMULATED-revoke")
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "HUMAN", environment.identity.principal.principal_id)
    service.persist_wait(lease, wait, lease.run_version)
    grant(environment, wait.wait_id, "wait.decide")
    run_path = f"/api/v1/runs/{run_id}"
    decision_path = f"/api/v1/waits/{wait.wait_id}/decisions"
    before = client.get(f"{run_path}/snapshot", headers=headers).json()["run"]
    decision = {
        "decision": {"kind": "APPROVE"}, "expected_version": wait.version,
        "parameter_hash": wait.parameter_hash, "evidence_refs": [str(wait.step_id)],
    }
    revoke = True
    rejected = client.post(decision_path, json=decision, headers=headers)
    assert rejected.status_code == 403, rejected.text
    persisted = client.get(f"{run_path}/waits", headers=headers).json()["items"][0]
    assert (persisted["status"], persisted["version"], persisted["decision_ref"]) == (
        "Pending", wait.version, None,
    )
    original = client.get(f"{run_path}/snapshot", headers=headers).json()["run"]
    assert original["execution_state"] == "WaitingHuman"
    assert original["version"] == before["version"]
    grant(environment, wait.wait_id, "wait.decide")
    accepted = client.post(decision_path, json=decision, headers=headers)
    assert accepted.status_code == 201, accepted.text
    revoke = True
    denied_replay = client.post(decision_path, json=decision, headers=headers)
    assert denied_replay.status_code == 403, denied_replay.text
    resolved = client.get(f"{run_path}/waits", headers=headers).json()["items"][0]
    assert resolved["status"] == "Resolved"
    assert resolved["decision_ref"] == accepted.json()["decision_id"]


def test_run_inspection_reads_steps_waits_artifacts_and_technical(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    run_id, scope, headers = active_run(environment, client, service, request, "SIMULATED-inspect")
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    wait = waiting_condition(scope, lease, "HUMAN", environment.identity.principal.principal_id)
    service.persist_wait(lease, wait, lease.run_version)

    steps = client.get(f"/api/v1/runs/{run_id}/steps", headers=headers)
    assert steps.status_code == 200, steps.text
    assert steps.json()["items"][0]["node_key"] == "compute"
    assert steps.json()["items"][0]["queue"] == "runtime-compute"
    assert steps.json()["items"][0]["blockers"][0]["wait_id"] == str(wait.wait_id)
    step_id = UUID(steps.json()["items"][0]["step_id"])
    grant(environment, step_id, "result.read")

    detail = client.get(f"/api/v1/runs/{run_id}/steps/{step_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["step"]["step_id"] == str(step_id)
    assert detail.json()["checkpoint"]["snapshot"]["run"]["run_id"] == str(run_id)
    assert detail.json()["events"]

    evidence = client.get(
        f"/api/v1/runs/{run_id}/step-evidence", params={"step_id": str(step_id)}, headers=headers,
    )
    assert evidence.status_code == 200, evidence.text
    original = evidence.json()
    assert original["step"]["step_id"] == str(step_id)
    assert original["run"]["run_id"] == str(run_id)
    assert original["span"] is None
    assert original["attempts"] == [{
        "job_id": str(lease.job_id), "attempt_no": str(lease.fence), "status": "Succeeded",
        "started_at": original["attempts"][0]["started_at"],
        "finished_at": original["attempts"][0]["finished_at"], "error_ref": None,
    }]
    assert original["attempts"][0]["finished_at"] is not None
    assert original["waits"][0]["wait_id"] == str(wait.wait_id)
    assert "checkpoint" not in original
    wrong_span = client.get(f"/api/v1/runs/{run_id}/step-evidence", params={
        "step_id": str(step_id), "span_id": "1234567890abcdef",
    }, headers=headers)
    assert wrong_span.status_code == 404

    waits = client.get(f"/api/v1/runs/{run_id}/waits", headers=headers)
    assert waits.status_code == 200, waits.text
    assert waits.json()["items"][0]["kind"] == "HUMAN"
    assert waits.json()["items"][0]["question"]

    all_waits = client.get("/api/v1/waits?kind=HUMAN&status=Pending", headers=headers)
    assert all_waits.status_code == 200, all_waits.text
    assert any(item["run_id"] == str(run_id) for item in all_waits.json()["items"])

    artifacts = client.get(f"/api/v1/runs/{run_id}/artifacts", headers=headers)
    assert artifacts.status_code == 200, artifacts.text
    assert any(item["resource_type"] == "step" for item in artifacts.json()["items"])
    result_ref = next(
        item["result_ref"] for item in artifacts.json()["items"] if item["resource_type"] == "step"
    )
    content = client.get(f"/api/v1/results/{result_ref}", headers=headers)
    assert content.status_code == 200, content.text
    assert content.json()["content"]["step_id"] == str(step_id)

    technical = client.get(f"/api/v1/runs/{run_id}/technical", headers=headers)
    assert technical.status_code == 200, technical.text
    body = technical.json()
    assert body["run"]["run_id"] == str(run_id)
    assert body["admission"]["nodes"][0]["node_key"] == "compute"
    assert body["input"]["text"] == "SIMULATED持久运行"
    assert body["events"]

    check = client.get(f"/api/v1/runs/{run_id}/status-check", headers=headers)
    assert check.status_code == 200, check.text
    assert [item["name"] for item in check.json()["checks"]] == [
        "运行状态",
        "业务状态",
        "计量状态",
        "审计状态",
    ]
    status = check.json()
    execution, business, metering, audit = status["checks"]
    assert execution["state"] == "WaitingHuman"
    assert execution["evidence_ref"] == str(run_id) + ":version:" + status["run"]["version"]
    assert business["state"] == "NOT_APPLICABLE"
    assert business["evidence_ref"] is None
    assert metering["state"] == status["run"]["metering_state"]
    assert audit["state"] == status["run"]["audit_state"]
    assert metering["evidence_ref"] is None and audit["evidence_ref"] is None

    notifications = client.get("/api/v1/runtime/notifications", headers=headers)
    assert notifications.status_code == 200, notifications.text
    assert any(
        item["kind"] == "WAIT" and item["run_id"] == str(run_id)
        for item in notifications.json()["items"]
    )

    summary = client.get("/api/v1/runtime/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["total"] == 1
    assert summary.json()["pending_waits"] == 1
    assert summary.json()["recent_runs"][0]["run_id"] == str(run_id)

    listed = client.get(
        "/api/v1/runs",
        params={"purpose": request.purpose, "search": str(run_id)[:8]},
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    assert [item["run_id"] for item in listed.json()["items"]] == [str(run_id)]
    service.engine.dispose()


@pytest.mark.parametrize("source", ("legacy", "workflow", "report"))
def test_step_output_is_bound_to_original_run_step_and_result_grant(
    environment: IdentityEnvironment, source: str,
) -> None:
    client, service, publication, request = runtime_client(environment)
    SchemaDebug(service)
    manifest = publication.admissions[request.manifest_id]
    publication.admissions[request.manifest_id] = replace(
        manifest, nodes=(*manifest.nodes, NodeDefinition("receive-output", ("compute",))),
    )
    grant(environment, request.application_id, "application.run")
    run_id, scope, headers = active_run(environment, client, service, request, "SIMULATED-R09")
    other_id, _, _ = active_run(environment, client, service, request, "SIMULATED-R09-other")
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    result_ref = uuid4()
    output = {"reason": "模拟节点原输出"}
    captured_input = None if source == "legacy" else {"value": "本节点的原输入"}
    schema_id = "urn:senly:simulation:human-answer:1.0.0"
    recorded_body: dict[str, object] = dict(output)
    if source == "workflow":
        schema_id = WORKFLOW_DEBUG_OUTPUT
        recorded_body = {"input": captured_input, "variables": output}
    if source == "report":
        schema_id = SCHEMA_DEBUG_REPORT
        recorded_body = {
            "application_revision": "1", "input_schema_ref": str(uuid4()),
            "input_schema_checksum": "a" * 64, "configuration_checksum": "b" * 64,
            "scenario": "standard", "passed": True, "issues": [], "truncated": False,
            "workflow": {
                "revision_ref": str(uuid4()), "checksum": "c" * 64,
                "output_schema_ref": str(uuid4()), "output_schema_checksum": "d" * 64,
                "output": output, "failed_at": None,
                "steps": [
                    {"node_id": "compute", "title": "生成节点结果", "state": "Succeeded",
                     "result_ref": str(result_ref), "elapsed_ms": 1,
                     "input": captured_input, "output": output},
                    {"node_id": "receive-output", "title": "另一节点", "state": "Succeeded",
                     "result_ref": str(uuid4()), "elapsed_ms": 1,
                     "input": {"value": "另一节点的输入"}, "output": {"value": "另一节点的输出"}},
                ],
            },
        }
    uri = f"/api/v1/runs/{run_id}/steps/{lease.step_id}/output"
    query = {"result_ref": str(result_ref)}
    missing = client.get(uri, params=query, headers=headers)
    assert missing.status_code == 404
    with service.engine.begin() as connection:
        service.results.save(
            connection, scope, result_ref=result_ref, resource_type="step_output",
            object_id=lease.step_id, version=1,
            schema_id=schema_id, schema_version="1.0.0", content=recorded_body,
        )
        service.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)

    denied = client.get(uri, params=query, headers=headers)
    assert denied.status_code == 403
    technical = f"/api/v1/runs/{run_id}/technical"
    assert client.get(technical, headers=headers).status_code == 200
    grant(environment, lease.step_id, "result.read")
    recorded = client.get(uri, params=query, headers=headers)
    assert recorded.status_code == 200, recorded.text
    assert recorded.json() == {
        "run_id": str(run_id), "step_id": str(lease.step_id), "result_ref": str(result_ref),
        "schema_id": schema_id, "schema_version": "1.0.0",
        "input_available": captured_input is not None, "input": captured_input, "output": output,
    }
    stale = client.get(uri, params={"result_ref": str(uuid4())}, headers=headers)
    assert stale.status_code == 409
    foreign = f"/api/v1/runs/{other_id}/steps/{lease.step_id}/output"
    assert client.get(foreign, params=query, headers=headers).status_code == 404
    record = environment.identity
    environment.identity = record.model_copy(update={
        "grants": tuple(item for item in record.grants if item.resource_id != lease.step_id),
        "policy_version": str(int(record.policy_version) + 1),
    })
    environment.store.put_identity(environment.identity)
    revoked = client.get(uri, params=query, headers=headers)
    assert revoked.status_code == 403
    assert client.get(technical, headers=headers).status_code == 200
    service.engine.dispose()


def test_original_message_output_requires_step_and_message_access(environment: IdentityEnvironment) -> None:
    client, service, publication, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    run_id, scope, headers = active_run(environment, client, service, request, "R06-message")
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    message_id = uuid4()
    publication.completion_receipts.add((run_id, publication.admissions[request.manifest_id].completion_rule_ref))
    with service.engine.begin() as connection:
        result_ref = MessageWriter(service.stream).save(
            connection, scope, message_id, version=1, text_content="## 当前会话的结果",
            next_part_index=1, status="Completed", reference_ids=[], summary="已生成会话答复",
        )
        service.commit_step_in_transaction(connection, lease, result_ref, lease.run_version)
    uri = f"/api/v1/runs/{run_id}/steps/{lease.step_id}/output"
    query = {"result_ref": str(result_ref)}
    grant(environment, lease.step_id, "result.read")
    assert client.get(uri, params=query, headers=headers).status_code == 403
    grant(environment, message_id, "result.read")
    result = client.get(uri, params=query, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["output"] == "## 当前会话的结果"
    assert result.json()["result_ref"] == str(result_ref)
    assert result.json()["input_available"] is False
    service.engine.dispose()


def test_run_audit_requires_both_grants_and_reads_original_events(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    run_id, scope, headers = active_run(environment, client, service, request, "SIMULATED-audit")
    path = f"/api/v1/runs/{run_id}/audit"
    assert client.get(path, headers=headers).status_code == 403

    grant(environment, run_id, "audit.read")
    empty = client.get(path, headers=headers)
    assert empty.status_code == 200
    assert empty.json()["items"] == [] and empty.json()["next_cursor"] is None

    audit = AuditStore(service.results.registry)
    admin = create_engine(os.environ["SENLY_DATABASE_URL"], hide_parameters=True)
    principal = environment.identity.principal.principal_id
    context = actor(scope.environment_id, scope.organization_id, principal, run_id, "audit.read")
    lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
    assert lease is not None
    trace = uuid4().hex
    span = trace[:16]
    supplied = AuditEventDraft.model_validate({
        "event_id": uuid4(), "resource_id": run_id, "event_type": "SIMULATED.action.verified",
        "run_id": run_id, "step_id": None, "trace_id": None, "span_id": None,
        "parent_span_id": None, "occurred_at": datetime.now(UTC),
        "object_ref": f"urn:senly:run:{run_id}", "object_version": "1",
        "outcome": "Succeeded", "evidence_refs": ["SIMULATED-original-receipt"],
        "retention_policy_id": uuid4(), "correction_of": None, "correction_reason": None,
        "integrity_state": "Complete",
    })
    with admin.begin() as connection:
        first = audit.append(connection, context, supplied)
        second = audit.append(
            connection,
            context,
            supplied.model_copy(update={
                "event_id": uuid4(), "occurred_at": datetime.now(UTC),
                "step_id": lease.step_id, "trace_id": trace, "span_id": span,
            }),
        )
        audit.append(
            connection,
            context,
            supplied.model_copy(update={"event_id": uuid4(), "run_id": None}),
        )
    page = client.get(path, params={"limit": 1}, headers=headers)
    assert page.status_code == 200, page.text
    body = page.json()
    assert [event["event_id"] for event in body["items"]] == [str(second.event_id)]
    assert body["items"][0]["evidence_refs"] == ["SIMULATED-original-receipt"]
    continued = client.get(path, params={"cursor": body["next_cursor"]}, headers=headers)
    assert continued.status_code == 200, continued.text
    assert [event["event_id"] for event in continued.json()["items"]] == [str(first.event_id)]
    assert continued.json()["next_cursor"] is None

    selected = client.get(path, params={"step_id": str(lease.step_id), "span_id": span},
                          headers=headers)
    assert selected.status_code == 200
    assert [event["event_id"] for event in selected.json()["items"]] == [str(second.event_id)]
    wrong_cursor = client.get(path, params={
        "step_id": str(lease.step_id), "span_id": span, "cursor": body["next_cursor"],
    }, headers=headers)
    assert wrong_cursor.status_code == 403
    malformed = client.get(path, params={"step_id": str(lease.step_id), "span_id": "invalid"},
                           headers=headers)
    assert malformed.status_code == 422

    other, _, _ = active_run(environment, client, service, request, "SIMULATED-other-audit")
    grant(environment, other, "audit.read")
    foreign = client.get(
        f"/api/v1/runs/{other}/audit", params={"cursor": body["next_cursor"]}, headers=headers
    )
    assert foreign.status_code == 403
    assert client.get(f"/api/v1/runs/{other}/audit", params={
        "step_id": str(lease.step_id), "span_id": span,
    }, headers=headers).status_code == 404
    assert client.get(f"/api/v1/runs/{other}/audit", headers=headers).json()["items"] == []
    admin.dispose()
    service.engine.dispose()


def test_trigger_state_is_idempotent_and_scoped(environment: IdentityEnvironment) -> None:
    client, service, provider, request = runtime_client(environment)
    assert isinstance(provider.admissions, dict)
    provider.admissions[request.manifest_id] = Admission(
        request.application_id,
        request.manifest_id,
        "urn:senly:simulation:runtime-input:1.0.0",
        "SIMULATED-goal-v1",
        (NodeDefinition("trigger-schedule"),),
        provider.admissions[request.manifest_id].business_state,
    )
    grant(environment, request.application_id, "application.run")
    run_id, _, headers = active_run(environment, client, service, request, "SIMULATED-trigger")

    triggers = client.get("/api/v1/triggers", headers=headers)
    assert triggers.status_code == 200, triggers.text
    assert [(item["node_key"], item["enabled"]) for item in triggers.json()["items"]] == [
        ("trigger-schedule", True)
    ]
    assert triggers.json()["items"][0]["source_run_id"] == str(run_id)

    off = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": False},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-off"},
    )
    assert off.status_code == 201, off.text
    assert off.json()["enabled"] is False
    repeated = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": False},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-off"},
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["enabled"] is False
    listed = client.get("/api/v1/triggers", headers=headers)
    assert listed.json()["items"][0]["enabled"] is False
    with service.engine.begin() as connection:
        set_scope(
            connection,
            RunScope(
                environment.settings.environment_id,
                environment.identity.memberships[0].organization_id,
                UUID(int=0),
            ),
        )
        count = connection.scalar(
            text(
                "SELECT count(*) FROM runtime.command WHERE operation_id='setTriggerState' "
                "AND environment_id=:environment AND organization_id=:organization"
            ),
            {
                "environment": environment.settings.environment_id,
                "organization": environment.identity.memberships[0].organization_id,
            },
        )
    assert count == 1
    history_path = "/api/v1/triggers/trigger-schedule/history"
    history_query = {"application_id": str(request.application_id), "limit": 1}
    saved = client.get(history_path, params=history_query, headers=headers)
    assert saved.status_code == 200
    assert saved.json()["items"][0]["enabled"] is False
    assert saved.json()["items"][0]["source_run_id"] == str(run_id)
    assert saved.json()["next_cursor"] is None
    on = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": True},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-on"},
    )
    assert on.status_code == 201
    newest = client.get(history_path, params=history_query, headers=headers)
    assert newest.status_code == 200
    newest_body = newest.json()
    assert [event["enabled"] for event in newest_body["items"]] == [True]
    assert newest_body["next_cursor"]
    off_again = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": False},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-off-again"},
    )
    assert off_again.status_code == 201
    assert off_again.json()["enabled"] is False
    older = client.get(
        history_path,
        params={**history_query, "cursor": newest_body["next_cursor"]},
        headers=headers,
    )
    assert older.status_code == 200
    assert older.json()["items"] == saved.json()["items"]
    assert older.json()["next_cursor"] is None
    assert older.json()["as_of"] == newest_body["as_of"]
    wrong_target = client.get(
        history_path,
        params={
            **history_query,
            "application_id": str(uuid4()),
            "cursor": newest_body["next_cursor"],
        },
        headers=headers,
    )
    assert wrong_target.status_code == 403
    new_run, _, _ = active_run(environment, client, service, request, "SIMULATED-trigger-newer")
    replayed = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": False},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-off"},
    )
    assert replayed.status_code == 201
    assert replayed.json() == off.json()
    record = environment.identity
    without_newer = record.model_copy(
        update={
            "grants": tuple(item for item in record.grants if item.resource_id != new_run),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.store.put_identity(without_newer)
    environment.identity = without_newer
    visible_source = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": True},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-visible-source"},
    )
    assert visible_source.status_code == 201, visible_source.text
    assert visible_source.json()["source_run_id"] == str(run_id)
    grant(environment, new_run, "run.read")
    record = environment.identity
    without_original = record.model_copy(
        update={
            "grants": tuple(item for item in record.grants if item.resource_id != run_id),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.store.put_identity(without_original)
    environment.identity = without_original
    denied_replay = client.post(
        "/api/v1/triggers/trigger-schedule/state",
        json={"application_id": str(request.application_id), "enabled": False},
        headers={**headers, "Idempotency-Key": "SIMULATED-trigger-off"},
    )
    assert denied_replay.status_code == 403
    revoked = without_original.model_copy(
        update={
            "grants": tuple(
                item for item in without_original.grants if item.resource_id != new_run
            ),
            "policy_version": str(int(without_original.policy_version) + 1),
        }
    )
    environment.store.put_identity(revoked)
    environment.identity = revoked
    denied = client.get(history_path, params=history_query, headers=headers)
    assert denied.status_code == 403
    for key in ("SIMULATED-trigger-off", "SIMULATED-trigger-after-revoke"):
        denied = client.post(
            "/api/v1/triggers/trigger-schedule/state",
            json={"application_id": str(request.application_id), "enabled": False},
            headers={**headers, "Idempotency-Key": key},
        )
        assert denied.status_code == 403
    service.engine.dispose()
