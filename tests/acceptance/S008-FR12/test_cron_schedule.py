from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from time import monotonic, sleep
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from senly.agent.context_builder import ContextBuilder
from senly.agent.tool_registry import AgentRole, ToolRegistry
from senly.contracts.catalog import ToolCatalog
from senly.contracts.personal_models import ScheduleOccurrenceDisposition, ScheduleOverlapPolicy
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, IdentityRecord, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.models import BudgetDefinition
from senly.metering.store import MeteringStore
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.tokenizer import TextCapacityLimits
from senly.runtime.admission import NodeDefinition
from senly.runtime.cron import (
    CronConfiguration,
    CronScheduler,
    CronWorker,
    PublishedCron,
    install_cron_worker,
)
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from senly.runtime.trigger_events import (
    CronInputTemplate,
    CronTriggerEvent,
    TriggerPublication,
    read_run_trigger_event,
)
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from test_runtime_api import grant, runtime_client
from test_runtime_views import active_run

from tests.security.test_request_identity import IdentityEnvironment, service_identity

__all__ = ["service_identity"]


def test_cron_fixed_local_time_is_scheduled_at_daylight_saving_transition() -> None:
    starts_at = datetime(2025, 3, 30, tzinfo=UTC)
    config = CronConfiguration(
        cron="30 2 * * *", timezone="Europe/Berlin", starts_at=starts_at,
        ends_at=starts_at + timedelta(days=1), start_window_seconds=60, run_timeout_seconds=120,
        maximum_concurrency=1, overlap_policy=ScheduleOverlapPolicy.SKIP,
        budget_scope_id=uuid4(), budget_currency="EUR", minimum_budget=Decimal("1"),
        input_template=CronInputTemplate(text="", resource_ids=[], variables={}), event_payload={},
    )
    assert config.next_after(starts_at) == starts_at + timedelta(hours=1)


@pytest.mark.parametrize(
    "scenario", ["ready", "wait", "paused", "revoked", "budget", "missed", "background"],
)
def test_published_cron_uses_persistent_occurrences_and_f08(
    environment: IdentityEnvironment, service_identity: IdentityRecord, scenario: str,
) -> None:
    if not isinstance(environment.store, PostgresIdentityStore):
        pytest.skip("定时触发与持久恢复用例需要 PostgresIdentityStore")
    client, service, publication, request = runtime_client(environment)
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    tools = ToolRegistry(ToolCatalog.model_validate_json(
        (Path(__file__).parents[3] / "design/lld/tool-catalog.json").read_bytes(),
    ), service.results.registry)
    owner = service_identity.service_ownership
    assert owner is not None
    executor_id = service_identity.principal.principal_id
    organization_id = environment.identity.memberships[0].organization_id
    environment_id = environment.settings.environment_id
    trigger = TriggerPublication(
        trigger_id=uuid4(), revision="1", node_key="trigger-schedule", source_system_id=uuid4(),
        executor_id=executor_id, event_schema_ref="urn:senly:simulation:human-answer:1.0.0",
    )
    admission = replace(
        publication.admissions[request.manifest_id], trigger=trigger,
        nodes=(NodeDefinition(trigger.node_key, agent_tools=tools.bind(AgentRole.PLAN, ())),),
    )
    publication.admissions[request.manifest_id] = admission
    execution_grant = service_identity.grants[0].model_copy(update={
        "grant_id": uuid4(), "resource_id": request.application_id, "action": "application.run",
        "purpose": request.purpose,
    })
    service_identity = service_identity.model_copy(update={
        "policy_version": str(int(service_identity.policy_version) + 1),
        "service_ownership": owner.model_copy(update={"purpose": request.purpose}),
        "grants": (execution_grant,),
    })
    environment.store.put_identity(service_identity)
    grant(environment, request.application_id, "application.run")
    executor = identity.authenticate_service_token(SecretStr(
        environment.token(sub=service_identity.subject),
    ))
    now = datetime.now(UTC)
    start = now.replace(second=0, microsecond=0) - timedelta(minutes=2)
    second = start + timedelta(minutes=1)
    upcoming = start + timedelta(minutes=4)
    overlap = ScheduleOverlapPolicy.WAIT if scenario == "wait" else ScheduleOverlapPolicy.SKIP
    config = CronConfiguration(
        cron=f"{start.minute},{second.minute},{upcoming.minute} * * * *",
        timezone="Asia/Shanghai", starts_at=start, ends_at=upcoming + timedelta(minutes=1),
        start_window_seconds=1 if scenario == "missed" else 240,
        run_timeout_seconds=300, maximum_concurrency=1,
        overlap_policy=overlap,
        budget_scope_id=owner.budget_scope_id, budget_currency="CNY", minimum_budget=Decimal("2"),
        input_template=CronInputTemplate(
            text="SIMULATED 定时经营任务", variables={}, resource_ids=[],
        ),
        event_payload={"reason": "SIMULATED 经营日报定时启动"},
    )
    release = PublishedCron(environment_id, organization_id, request.purpose, admission, config)
    releases = {trigger.trigger_id: release}
    runtime = create_engine(
        service.engine.url.set(username="senly_c03_runtime"), hide_parameters=True,
    )
    gateway = create_engine(
        service.engine.url.set(username="senly_fr07_gateway"), hide_parameters=True,
    )
    runs = RunService(
        StreamStore(runtime, service.results, timedelta(hours=1)), publication, mode="SIMULATED",
    )
    try:
        with service.engine.begin() as connection:
            MeteringStore().create_budget(
                connection, RunScope(environment_id, organization_id, uuid4()),
                BudgetDefinition(
                    scope_id=config.budget_scope_id, parent_scope_id=None, currency="CNY",
                    limit_amount=Decimal("1") if scenario == "budget" else Decimal("10"),
                    confirmed_amount=Decimal("0"), reserved_amount=Decimal("0"),
                    valid_from=now - timedelta(minutes=5), valid_until=now + timedelta(minutes=5),
                    approval_ref=uuid4(),
                ), executor_id, "SIMULATED 已批准的定时运行预算",
            )
        scheduler = CronScheduler(runs, identity, releases.__getitem__)
        scheduler.register(trigger.trigger_id)
        scheduler.register(trigger.trigger_id)
        source_id, source_scope, headers = active_run(
            environment, client, service, request, "SIMULATED-cron-projection-source",
        )
        before = client.get("/api/v1/triggers", headers=headers)
        assert before.status_code == 200, before.text
        original = before.json()["items"][0]["schedule"]
        assert original["cron"] == config.cron and original["timezone"] == config.timezone
        assert datetime.fromisoformat(original["next_run_at"]) == start
        assert original["last_disposition"] is None
        if scenario == "paused":
            paused = client.post(f"/api/v1/triggers/{trigger.node_key}/state", json={
                "application_id": str(request.application_id), "enabled": False,
            }, headers={**headers, "Idempotency-Key": "SIMULATED-pause-cron"})
            assert paused.status_code == 201, paused.text
            assert paused.json()["schedule"]["next_run_at"] is None
        if scenario == "revoked":
            environment.store.put_identity(service_identity.model_copy(update={
                "policy_version": str(int(service_identity.policy_version) + 1), "grants": (),
            }))
        if scenario == "background":
            worker = CronWorker(
                CronScheduler(service, identity, releases.__getitem__),
                lambda: ((trigger.trigger_id, executor),), 0.1,
            )
            install_cron_worker(app, service, worker)
            with client:
                deadline = monotonic() + 10
                while True:
                    current = client.get("/api/v1/triggers", headers=headers)
                    assert current.status_code == 200, current.text
                    state = current.json()["items"][0]["schedule"]["last_disposition"]
                    if state == "SKIPPED_OVERLAP":
                        break
                    assert monotonic() < deadline, current.text
                    sleep(0.05)
            with runtime.begin() as connection:
                set_scope(connection, source_scope)
                assert connection.scalar(text("SELECT count(*) FROM runtime.trigger_event")) == 1
                assert connection.scalar(text("SELECT count(*) FROM runtime.cron_occurrence")) == 2
        elif scenario in {"ready", "wait"}:
            with ThreadPoolExecutor(max_workers=2) as clients:
                first = clients.submit(scheduler.tick, trigger.trigger_id, executor)
                second = clients.submit(scheduler.tick, trigger.trigger_id, executor)
                occurred = [item for item in (first.result(), second.result()) if item is not None]
            created = [item for item in occurred if item.run_id is not None]
            assert len(created) == 1
            assert created[0].scheduled_at == start
            run_id = created[0].run_id
            assert run_id is not None
            if scenario == "ready":
                assert {item.disposition for item in occurred} == {
                    ScheduleOccurrenceDisposition.CREATED,
                    ScheduleOccurrenceDisposition.SKIPPED_OVERLAP,
                }
            else:
                assert len(occurred) == 1
            scope = RunScope(environment_id, organization_id, run_id)
            with runtime.begin() as connection:
                run = runs.stream.snapshot(connection, scope).run
                assert run.execution_state.value == "Running"
                assert run.initiator_id == executor_id and run.manifest_id == request.manifest_id
                event = read_run_trigger_event(
                    connection, scope, created[0].occurrence_id, request.application_id,
                    request.manifest_id, executor_id, request.purpose, trigger,
                )
                assert isinstance(event.event, CronTriggerEvent)
                assert event.event.scheduled_at == start
                assert event.event.input_template == config.input_template
                assert connection.scalar(text("SELECT count(*) FROM runtime.trigger_event")) == 1
            lease = runs.claim_step(scope, "runtime-compute", uuid4(), 60)
            assert lease is not None
            if scenario == "ready":
                store = environment.store
                assert isinstance(store, PostgresIdentityStore)
                store.put_identity(service_identity.model_copy(update={
                    "policy_version": str(int(service_identity.policy_version) + 1),
                    "grants": (execution_grant, *(execution_grant.model_copy(update={
                        "grant_id": uuid4(), "resource_id": resource, "action": action,
                    }) for resource, action in (
                        (run_id, "run.read"), (trigger.source_system_id, "source_event.read"),
                    ))),
                }))

                def access(resource: UUID, action: str) -> TrustedExecutionContext:
                    return identity.authorize(executor, AccessRequest(
                        environment_id=environment_id, organization_id=organization_id,
                        resource_id=resource, action=action, purpose=request.purpose,
                    ))

                def current_access(
                    connection: Connection, _context: TrustedExecutionContext,
                    resource: UUID, action: str,
                ) -> TrustedExecutionContext:
                    authorized = access(resource, action)
                    require_current_authorization(
                        connection, store, identity, authorized, resource, action,
                        restricted_locks=True, authenticated_identity=executor,
                    )
                    return authorized

                with gateway.begin() as connection:
                    context = ContextBuilder(tools, service.results, current_access).build(
                        connection, access(run_id, "run.read"), lease,
                        ModelSelection(
                            manifest_id=request.manifest_id, model_id=uuid4(), revision="1",
                            capability="text", node_key=trigger.node_key,
                        ),
                        TextCapacityLimits(
                            input_tokens=1000, output_tokens=100, context_tokens=1100,
                        ),
                        config.budget_scope_id, None,
                    )
                    assert context.payload["evidence"] == [{
                        "source_event_id": str(created[0].occurrence_id),
                        "trigger_id": str(trigger.trigger_id), "trigger_revision": "1",
                        "source_system_id": str(trigger.source_system_id),
                        "source_object_id": str(trigger.trigger_id), "source_object_version": "1",
                        "payload": config.event_payload,
                        **event.event.model_dump(
                            mode="json", include={"scheduled_at", "window_ends_at"},
                        ),
                    }]
            resumed = CronScheduler(runs, identity, releases.__getitem__)
            resumed.register(trigger.trigger_id)
            assert resumed.tick(trigger.trigger_id, executor) is None
        else:
            result = scheduler.tick(trigger.trigger_id, executor)
            assert result is not None and result.run_id is None
            assert result.decision_code == {
                "paused": "TRIGGER_PAUSED", "revoked": "AUTHORIZATION_DENIED",
                "budget": "BUDGET_DENIED", "missed": "START_WINDOW_EXPIRED",
            }[scenario]
            with runtime.begin() as connection:
                set_scope(connection, source_scope)
                assert connection.scalar(text("SELECT count(*) FROM runtime.trigger_event")) == 0
        response = client.get("/api/v1/triggers", headers=headers)
        assert response.status_code == 200, response.text
        result = response.json()["items"][0]["schedule"]
        assert result["last_disposition"] == {
            "ready": "SKIPPED_OVERLAP", "wait": "CREATED", "paused": "CANCELLED",
            "revoked": "REJECTED", "budget": "REJECTED", "missed": "MISSED",
            "background": "SKIPPED_OVERLAP",
        }[scenario]
        assert (result["next_run_at"] is None) == (scenario == "paused")
        source = client.get(f"/api/v1/runs/{source_id}", headers=headers)
        assert source.status_code == 200, source.text
        assert source.json()["execution_state"] == "Running"
        if scenario != "ready":
            assert client.get("/api/v1/triggers", headers={
                "Authorization": "Bearer " + environment.token(sub=service_identity.subject),
            }).json()["items"] == []
    finally:
        gateway.dispose()
        runtime.dispose()
        service.engine.dispose()
