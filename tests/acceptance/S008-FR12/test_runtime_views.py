import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.testclient import TestClient
from senly.contracts.models import CreateRunRequest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.runtime.admission import Admission, NodeDefinition
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService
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
            supplied.model_copy(update={"event_id": uuid4(), "occurred_at": datetime.now(UTC)}),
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

    other, _, _ = active_run(environment, client, service, request, "SIMULATED-other-audit")
    grant(environment, other, "audit.read")
    foreign = client.get(
        f"/api/v1/runs/{other}/audit", params={"cursor": body["next_cursor"]}, headers=headers
    )
    assert foreign.status_code == 403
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
