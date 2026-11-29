import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

import pytest
from cronsim import CronSim
from fastapi import FastAPI
from pydantic import SecretStr
from senly.catalog.launch import PublishedWorkflowWorker
from senly.contracts.core_models import Kind, PrincipalView
from senly.contracts.personal_models import ScheduleOverlapPolicy
from senly.contracts.workflow_trigger_models import PluginTriggerDraft, ScheduleTriggerDraft
from senly.identity.models import IdentityRecord
from senly.identity.service import IdentityService
from senly.identity.simulation_environment import capture_environment
from senly.metering.models import BudgetDefinition
from senly.metering.store import MeteringStore
from senly.runtime.admission import SCHEMA_DEBUG_NODE, SCHEMA_DEBUG_VARIABLES
from senly.runtime.cron import (
    CatalogCronPublication,
    CronConfiguration,
    CronScheduler,
    PublishedCron,
    catalog_schedule_id,
)
from senly.runtime.results import RunScope, set_scope
from senly.runtime.schema_debug import SchemaDebug
from senly.runtime.service import RunService
from senly.runtime.trigger_events import CronInputTemplate, TriggerPublication
from sqlalchemy import text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from deploy.simulation import load_simulated_trigger_bindings, write_private
from tests.acceptance.published_deployment import ProviderDelivery, ProviderDeployment
from tests.acceptance.published_webhook import authorize_event_service, verify_catalog_event
from tests.security.test_request_identity import IdentityEnvironment


def scoped_event_session(
    client: TestClient, origin: str, identity: IdentityService,
    employee: IdentityRecord, purpose: str,
) -> dict[str, str]:
    session = identity.create_browser_session(
        employee.issuer, employee.subject, datetime.now(UTC), None,
    )
    cookie = session.session_cookie.get_secret_value()
    csrf = session.csrf_cookie.get_secret_value()
    headers = {"Cookie": f"senly_session={cookie}; senly_csrf={csrf}", "Origin": origin,
               "X-CSRF-Token": csrf}
    membership = employee.memberships[0]
    selected = client.post("/api/v1/session/scope", headers={
        **headers, "X-CSRF-Token": csrf, "Idempotency-Key": str(uuid4()),
    }, json={
        "environment_id": str(membership.environment_id),
        "organization_id": str(membership.organization_id),
        "membership_id": str(membership.membership_id), "position_id": str(membership.position_id),
        "purpose": purpose, "policy_version": employee.policy_version,
        "expected_scope_version": None,
    })
    assert selected.status_code == 200, selected.text
    return headers


def verify_catalog_schedule(
    client: TestClient, environment: IdentityEnvironment, engine: Engine,
    employee: IdentityRecord, service: IdentityRecord, published: dict[str, Any], directory: Path,
    *, deployment: ProviderDeployment | None = None,
) -> None:
    app = cast(FastAPI, client.app)
    runtime = cast(RunService, app.state.evaluation_test_runtime)
    identity = cast(IdentityService, app.state.identity_service)
    application_id = UUID(published["application_id"])
    manifest_id = UUID(published["release_pointer"]["manifest_id"])
    organization = employee.memberships[0].organization_id
    definition = published["definition"]
    declaration = ScheduleTriggerDraft.model_validate(definition["workflow_triggers"][0])
    trigger_id = catalog_schedule_id(application_id, declaration.name)
    source_id = uuid4()
    budget_id = UUID(definition["budget_scope_id"])
    purpose = definition["purpose"]
    now = datetime.now(UTC)
    due = next(CronSim(declaration.cron, now.astimezone(ZoneInfo(declaration.timezone)),
                       reverse=True)).astimezone(UTC)
    service, source_grant = authorize_event_service(
        environment, employee, service, source_id=source_id, budget_id=budget_id, purpose=purpose,
    )
    executor = identity.authenticate_service_token(
        SecretStr(environment.token(sub=service.subject)),
    )
    trigger = TriggerPublication(
        trigger_id=trigger_id, revision=published["revision"],
        node_key=f"trigger-schedule:{trigger_id}", source_system_id=source_id,
        executor_id=executor.principal_id,
        event_schema_ref=SCHEMA_DEBUG_VARIABLES,
    )
    config = CronConfiguration(
        cron=declaration.cron, timezone=declaration.timezone,
        starts_at=due, ends_at=now + timedelta(days=8),
        start_window_seconds=int((now - due).total_seconds()) + 180,
        run_timeout_seconds=300, maximum_concurrency=1, overlap_policy=ScheduleOverlapPolicy.SKIP,
        budget_scope_id=budget_id, budget_currency="CNY", minimum_budget=Decimal("1"),
        input_template=CronInputTemplate(
            text="SIMULATED 定时生成日报", resource_ids=[], variables={"day": "2026-11-26"},
        ),
        event_payload={"reason": "SIMULATED 日报计划时点"},
        delegation_id=service.delegations[0].delegation_id,
    )
    binding = PublishedCron(
        employee.environment_id, organization, purpose,
        CatalogCronPublication(application_id, manifest_id, declaration.name, trigger), config,
    )
    with engine.begin() as connection:
        MeteringStore().create_budget(
            connection, RunScope(employee.environment_id, organization, uuid4()),
            BudgetDefinition(
                scope_id=budget_id, parent_scope_id=None, currency="CNY",
                limit_amount=Decimal("10"), confirmed_amount=Decimal("0"),
                reserved_amount=Decimal("0"), valid_from=now - timedelta(minutes=5),
                valid_until=now + timedelta(minutes=30), approval_ref=uuid4(),
            ), employee.principal.principal_id, "SIMULATED 定时运行预算",
        )
    changed = replace(binding, configuration=config.model_copy(update={"cron": "* * * * *"}))
    with pytest.raises(PermissionError, match="定时规则与生效清单不一致"):
        CronScheduler(runtime, identity, {trigger_id: changed}.__getitem__).register(trigger_id)
    private = directory / "cron-configuration"
    private.mkdir(mode=0o700)
    write_private(private / "trigger-bindings.json", json.dumps({
        "version": 1, "environment_id": str(employee.environment_id),
        "organization_id": str(organization), "signed_events": [],
        "cron": [{
            "application_id": str(application_id), "manifest_id": str(manifest_id),
            "name": declaration.name, "revision": trigger.revision, "purpose": purpose,
            "source_system_id": str(source_id), "executor_id": str(trigger.executor_id),
            "event_schema_ref": trigger.event_schema_ref, "configuration": config.model_dump(
                mode="json",
            ),
        }],
    }).encode())
    schedules, receiver = load_simulated_trigger_bindings(
        private, SchemaDebug(runtime), identity, organization,
    )
    assert receiver is None and schedules == {trigger_id: binding}
    schedule = CronScheduler(runtime, identity, schedules.__getitem__)
    occurrence_id = uuid5(trigger_id, f"{trigger.revision}:{due.isoformat()}")
    assert schedule.register(trigger_id)
    assert schedule.register(trigger_id)
    values = {"env": employee.environment_id, "org": organization, "trigger": trigger_id}
    with engine.connect() as connection:
        before = connection.execute(text("""
            SELECT s.next_run_at,s.publication_digest,b.document FROM runtime.cron_schedule s
              JOIN runtime.catalog_cron_binding b
                USING(environment_id,organization_id,trigger_id,trigger_revision)
            WHERE s.environment_id=:env AND s.organization_id=:org AND s.trigger_id=:trigger
        """), values).one()
        assert before.next_run_at == due
        assert set(before.document) == {"version", "purpose", "name", "trigger", "configuration"}
        assert before.document["trigger"]["executor_id"] == str(executor.principal_id)
        assert connection.scalar(text("""
            SELECT count(*) FROM runtime.cron_occurrence
            WHERE environment_id=:env AND organization_id=:org AND trigger_id=:trigger
        """), values) == 0
    with runtime.engine.begin() as connection:
        set_scope(connection, RunScope(employee.environment_id, uuid4(), trigger_id))
        denied = connection.execute(text("""
            SELECT count(*),has_table_privilege(current_user,
                'runtime.catalog_cron_binding','UPDATE') FROM runtime.catalog_cron_binding
        """)).one()
        assert tuple(denied) == (0, False)
    checkpoint_path = directory / "cron-identity.json"
    write_private(checkpoint_path, capture_environment(environment).get_secret_value().encode())

    def launch_scheduler(phase: str) -> int:
        ready = directory / f"cron-{phase}-ready.json"
        with (directory / f"cron-{phase}.log").open("wb") as log:
            with subprocess.Popen([
                sys.executable, "-m", "tests.acceptance.published_recovery", str(checkpoint_path),
                str(organization), str(ready), "--catalog-cron",
            ], cwd=Path(__file__).parents[2], stdout=log, stderr=subprocess.STDOUT) as worker:
                assert worker.wait(timeout=120) == 0, log.name
                assert json.loads(ready.read_text()) == {"pid": worker.pid}
                return worker.pid

    worker_ids = [launch_scheduler("restore"), launch_scheduler("reopen")]
    assert len(set(worker_ids)) == 2
    with engine.connect() as connection:
        occurrence = connection.execute(text("""
            SELECT c.occurrence_id,c.run_id,c.scheduled_at,c.disposition,r.status,r.initiator_id,
                   r.executor_id,r.manifest_id,r.input,e.document,j.status AS job_status
            FROM runtime.cron_occurrence c
            JOIN runtime.run r USING(environment_id,organization_id,run_id)
            JOIN runtime.trigger_event e ON (e.environment_id,e.organization_id,e.event_id,e.run_id)
                =(c.environment_id,c.organization_id,c.occurrence_id,c.run_id)
            JOIN runtime.job j ON (j.environment_id,j.organization_id,j.run_id)
                =(c.environment_id,c.organization_id,c.run_id)
            WHERE c.environment_id=:env AND c.organization_id=:org AND c.trigger_id=:trigger
        """), values).one()
        after = connection.execute(text("""
            SELECT s.next_run_at,s.publication_digest,b.document FROM runtime.cron_schedule s
              JOIN runtime.catalog_cron_binding b
                USING(environment_id,organization_id,trigger_id,trigger_revision)
            WHERE s.environment_id=:env AND s.organization_id=:org AND s.trigger_id=:trigger
        """), values).one()
    assert after.next_run_at == config.next_after(due) and after.next_run_at > now
    assert (after.publication_digest, after.document) == (
        before.publication_digest, before.document,
    )
    assert (occurrence.occurrence_id, occurrence.scheduled_at, occurrence.disposition) == (
        occurrence_id, due, "CREATED",
    )
    assert (occurrence.status, occurrence.job_status) == ("Running", "Ready")
    assert (occurrence.initiator_id, occurrence.executor_id, occurrence.manifest_id) == (
        employee.principal.principal_id, executor.principal_id, manifest_id,
    )
    assert occurrence.input["source_event_id"] == str(occurrence_id)
    assert occurrence.document["run_id"] == str(occurrence.run_id)
    assert occurrence.document["event"]["input_template"]["variables"] == {"day": "2026-11-26"}
    run_id = occurrence.run_id
    write_private(directory / "cron-recovery.json", json.dumps({
        "worker_ids": worker_ids, "trigger_id": str(trigger_id), "event_id": str(occurrence_id),
        "run_id": str(run_id), "scheduled_at": due.isoformat(),
        "next_run_at": after.next_run_at.isoformat(),
    }).encode())
    worker = PublishedWorkflowWorker(SchemaDebug(runtime), identity)
    assert worker.dispatch_once(employee.environment_id, organization)
    assert not worker.dispatch_once(employee.environment_id, organization)
    result_ref = uuid5(run_id, SCHEMA_DEBUG_NODE)
    with runtime.engine.begin() as connection:
        scope = RunScope(employee.environment_id, organization, run_id)
        set_scope(connection, scope)
        result_object = cast(UUID, runtime.results.row(connection, scope, result_ref)["object_id"])
    author = {"Authorization": "Bearer " + environment.token()}
    assert client.get(f"/api/v1/results/{result_ref}", headers=author).status_code == 403
    current = environment.store.read_identity(employee.issuer, employee.subject)
    assert current is not None
    environment.store.put_identity(current.model_copy(update={
        "policy_version": str(int(current.policy_version) + 1),
        "grants": (*current.grants, *(source_grant.model_copy(update={
            "action": action, "resource_id": resource_id, "grant_id": uuid4(),
        }) for action, resource_id in (("run.read", run_id), ("result.read", result_object)))),
    }))
    loaded = client.get(f"/api/v1/runs/{run_id}", headers=author)
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["execution_state"] == "Succeeded"
    read = client.get(f"/api/v1/results/{result_ref}", headers=author)
    assert read.status_code == 200, read.text
    assert read.json()["content"]["workflow"]["output"] == {"day": "2026-11-26"}
    visible = client.get("/api/v1/triggers", headers=author)
    assert visible.status_code == 200, visible.text
    (record,) = visible.json()["items"]
    assert record["source_run_id"] == str(run_id)
    assert record["node_key"] == trigger.node_key
    assert record["schedule"]["last_disposition"] == "CREATED"
    assert record["schedule"]["trigger_revision"] == published["revision"]
    resource = f"/api/v1/triggers/{trigger.node_key}"
    paused = client.post(f"{resource}/state", headers={
        **author, "Idempotency-Key": str(uuid4()),
    }, json={"application_id": str(application_id), "enabled": False})
    assert paused.status_code == 201, paused.text
    assert paused.json()["source_run_id"] == str(run_id)
    assert paused.json()["schedule"]["next_run_at"] is None
    history = client.get(f"{resource}/history", headers=author,
                         params={"application_id": str(application_id)})
    assert history.status_code == 200, history.text
    (command,) = history.json()["items"]
    assert command["source_run_id"] == str(run_id) and command["enabled"] is False
    app_rights = tuple(source_grant.model_copy(update={
        "action": action, "resource_id": application_id, "grant_id": uuid4(),
    }) for action in ("run.read", "result.read"))
    current = current.model_copy(update={
        "policy_version": str(int(current.policy_version) + 2),
        "grants": (*current.grants, *app_rights),
    })
    environment.store.put_identity(current)
    colleague = current.model_copy(update={
        "subject": "SIMULATED-schedule-colleague",
        "principal": PrincipalView(principal_id=uuid4(), kind=Kind.EMPLOYEE,
                                   display_name="SIMULATED 同岗员工", status="Active"),
        "memberships": (current.memberships[0].model_copy(update={"membership_id": uuid4()}),),
        "grants": tuple(item.model_copy(update={"grant_id": uuid4()})
                        for item in (*app_rights, source_grant)),
    })
    environment.store.put_identity(colleague)
    origin = str(environment.settings.web_origin).rstrip("/")
    authorized = scoped_event_session(client, origin, identity, current, purpose)
    unrelated = scoped_event_session(client, origin, identity, colleague, purpose)
    for path in (f"/api/v1/runs/{run_id}", f"/api/v1/results/{result_ref}"):
        available = client.get(path, headers=authorized)
        assert available.status_code == 200, available.text
        assert client.get(path, headers=unrelated).status_code == 403
    listed = client.get("/api/v1/triggers", headers=authorized)
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["source_run_id"] == str(run_id)
    verify_catalog_event(
        client, environment, engine, service, published, source_id, authorized, directory,
    )
    deliveries: list[ProviderDelivery] = []
    for declaration in definition["workflow_triggers"]:
        if declaration["kind"] == "PLUGIN":
            delivery = verify_catalog_event(
                client, environment, engine, service, published, source_id, authorized, directory,
                plugin=PluginTriggerDraft.model_validate(declaration),
                deployment_only=deployment is not None,
            )
            if delivery is not None:
                deliveries.append(delivery)
    if deployment is not None:
        authorized = scoped_event_session(client, origin, identity, current, purpose)
        deployment.verify(authorized, deliveries)
    revoked = current.model_copy(update={
        "policy_version": str(int(current.policy_version) + 1),
        "grants": tuple(item for item in current.grants if item.grant_id != source_grant.grant_id),
    })
    environment.store.put_identity(revoked)
    rescoped = scoped_event_session(client, origin, identity, revoked, purpose)
    assert client.get(f"/api/v1/runs/{run_id}", headers=rescoped).status_code == 403
    assert client.get(f"/api/v1/results/{result_ref}", headers=rescoped).status_code == 403
    denial_declaration = ScheduleTriggerDraft.model_validate(next(
        declaration for declaration in definition["workflow_triggers"]
        if declaration["name"] == "SIMULATED 定时授权复验"
    ))
    denial_id = catalog_schedule_id(application_id, denial_declaration.name)
    denial_trigger = trigger.model_copy(update={
        "trigger_id": denial_id, "node_key": f"trigger-schedule:{denial_id}",
    })
    denial_now = datetime.now(UTC)
    denial_due = next(CronSim(
        denial_declaration.cron, denial_now.astimezone(ZoneInfo(denial_declaration.timezone)),
        reverse=True,
    )).astimezone(UTC)
    denial_config = config.model_copy(update={
        "cron": denial_declaration.cron, "timezone": denial_declaration.timezone,
        "starts_at": denial_due, "ends_at": denial_now + timedelta(days=8),
        "start_window_seconds": int((denial_now - denial_due).total_seconds()) + 180,
    })
    denial = replace(binding, admission=CatalogCronPublication(
        application_id, manifest_id, denial_declaration.name, denial_trigger,
    ), configuration=denial_config)
    invalid_service = service.model_copy(update={
        "enabled": False, "policy_version": str(int(service.policy_version) + 1),
    })
    assert CronScheduler(runtime, identity, {denial_id: denial}.__getitem__).register(denial_id)
    environment.store.put_identity(invalid_service)
    invalid_pid = launch_scheduler("disabled-service")
    assert invalid_pid not in worker_ids
    with engine.connect() as connection:
        disposition = connection.execute(text("""
            SELECT c.disposition,c.decision_code,c.run_id,e.event_id
            FROM runtime.cron_occurrence c LEFT JOIN runtime.trigger_event e
              ON (e.environment_id,e.organization_id,e.event_id)
                =(c.environment_id,c.organization_id,c.occurrence_id)
            WHERE c.environment_id=:env AND c.organization_id=:org AND c.trigger_id=:trigger
        """), {**values, "trigger": denial_id}).one()
    assert tuple(disposition) == ("REJECTED", "AUTHORIZATION_DENIED", None, None)
