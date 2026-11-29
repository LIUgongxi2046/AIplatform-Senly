import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import SecretStr
from senly.governance.audit import AuditStore
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    ResourceGrant,
    TrustedExecutionContext,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.metering.queries import MeteringQueries
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import RunScope, set_scope
from sqlalchemy import text
from test_run_service import scenario

from tests.security.test_request_identity import IdentityEnvironment, start_browser_login


def grant(environment: IdentityEnvironment, resource_id: UUID, action: str) -> None:
    record = environment.identity
    now = datetime.now(UTC)
    resource_grant = ResourceGrant(
        environment_id=record.environment_id,
        organization_id=record.memberships[0].organization_id,
        resource_id=resource_id,
        action=action,
        purpose="SIMULATED-FR12",
        grant_id=uuid4(),
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
        revoked_at=None,
        approval_ref=uuid4(),
    )
    updated = record.model_copy(
        update={
            "grants": (*record.grants, resource_grant),
            "policy_version": str(int(record.policy_version) + 1),
        }
    )
    environment.identity = updated
    environment.store.put_identity(updated)


def runtime_client(
    environment: IdentityEnvironment,
    after_result_authorize: Callable[[Request], None] | None = None,
    *,
    after_run_authorize: Callable[[Request], None] | None = None,
    after_wait_authorize: Callable[[Request], None] | None = None,
    after_application_authorize: Callable[[Request], None] | None = None,
):
    service, provider, _, create_request = scenario()
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)

    def authorize(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        current = identity.authenticate(request, credentials)
        context = identity.authorize(
            current,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=environment.identity.memberships[0].organization_id,
                resource_id=resource_id,
                action=action,
                purpose="SIMULATED-FR12",
            ),
        )
        if action == "result.read" and after_result_authorize is not None:
            after_result_authorize(request)
        if action == "run.read" and after_run_authorize is not None:
            after_run_authorize(request)
        if action == "wait.decide" and after_wait_authorize is not None:
            after_wait_authorize(request)
        if action == "application.run" and after_application_authorize is not None:
            after_application_authorize(request)
        return context

    codec = CursorCodec(SecretStr(str(uuid4())), 3600)

    def listing(request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        record = identity.read_current(identity.authenticate(request, credentials))
        now = datetime.now(UTC)
        run_ids = [
            grant.resource_id
            for grant in record.grants
            if (
                grant.action == "run.read"
                and grant.purpose == "SIMULATED-FR12"
                and grant.revoked_at is None
                and grant.valid_from <= now < grant.valid_until
            )
        ]
        if not run_ids:
            return None, []
        return authorize(request, run_ids[0], "run.read"), run_ids

    install_runtime(
        app, service, authorize, codec, listing, audit=AuditStore(service.results.registry),
        metering=MeteringQueries(service.engine),
    )
    return client, service, provider, create_request


@pytest.mark.parametrize("outcome", ["approve", "reject", "cancel", "revoke"])
def test_published_approval_worker_completes_original_run(
    environment: IdentityEnvironment, outcome: str,
) -> None:
    from senly.agent.human_approval import HumanApprovalWorker
    from senly.agent.questions import AgentQuestions
    from senly.agent.tool_registry import AgentRole, ToolRegistry
    from senly.contracts.catalog import ToolCatalog
    from senly.contracts.core_models import Kind, PrincipalView
    from senly.identity.models import ServiceDelegation, ServiceOwnership
    from senly.runtime.admission import NodeDefinition
    from senly.runtime.human_approval import (
        APPROVAL_COMPLETION,
        APPROVAL_QUEUE,
        HumanApprovalPublication,
    )
    from senly.runtime.results import ResultStore
    from senly.runtime.service import RunService
    from senly.runtime.stream import StreamStore
    from sqlalchemy import create_engine
    from sqlalchemy.engine import Connection

    if not isinstance(environment.store, PostgresIdentityStore):
        pytest.skip("人工审批持久恢复用例需要 PostgresIdentityStore")
    client, api_runs, provider, request = runtime_client(environment)
    identity = cast(IdentityService, cast(FastAPI, client.app).state.identity_service)
    store = identity.store
    assert isinstance(store, PostgresIdentityStore)
    catalog = Path(__file__).parents[3] / "design/lld/tool-catalog.json"
    registry = ToolRegistry(ToolCatalog.model_validate_json(catalog.read_bytes()),
                            api_runs.results.registry)
    question = "请确认这项模拟申请"
    provider.admissions[request.manifest_id] = replace(
        provider.admissions[request.manifest_id], completion_rule_ref=APPROVAL_COMPLETION,
        nodes=(NodeDefinition(
            "review", queue=APPROVAL_QUEUE,
            agent_tools=registry.bind(AgentRole.EXECUTE, ("ask_user_question",)),
            human_approval=HumanApprovalPublication(prompt_text=question, timeout_seconds=120),
        ),),
    )
    engine = create_engine(
        api_runs.engine.url.set(username="senly_c03_runtime"), hide_parameters=True,
    )
    worker_results = ResultStore(api_runs.results.registry, api_runs.results.schema_versions)
    runs = RunService(StreamStore(engine, worker_results, timedelta(hours=1)),
                      provider, mode="SIMULATED")
    worker_subject = "SIMULATED-approval-worker"
    worker_id, delegation_id = uuid4(), uuid4()
    authenticated: AuthenticatedIdentity | None = None

    def check_current(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> None:
        assert authenticated is not None
        require_current_authorization(
            connection, store, identity, context, resource, action, restricted_locks=True,
            authenticated_identity=authenticated,
        )

    def authorize(_connection: Connection, resource: UUID, action: str) -> TrustedExecutionContext:
        assert authenticated is not None
        return identity.authorize(authenticated, AccessRequest(
            environment_id=environment.settings.environment_id,
            organization_id=environment.identity.memberships[0].organization_id,
            purpose=request.purpose, resource_id=resource, action=action,
            delegation_id=delegation_id,
        ))

    def revoke_application() -> None:
        record = environment.identity
        updated = record.model_copy(update={
            "policy_version": str(int(record.policy_version) + 1),
            "grants": tuple(
                item.model_copy(update={"revoked_at": datetime.now(UTC)})
                if (item.resource_id, item.action) == (request.application_id, "application.run")
                and item.revoked_at is None else item for item in record.grants
            ),
        })
        store.put_identity(updated)
        environment.identity = updated

    worker = HumanApprovalWorker(AgentQuestions(runs, registry, check_current))
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": f"SIMULATED-approval-worker-{outcome}",
    }
    create_body = request.model_dump(mode="json", exclude_unset=True)
    try:
        with client:
            accepted = client.post("/api/v1/runs", json=create_body, headers=headers)
            assert accepted.status_code == 202, accepted.text
            run_id = UUID(accepted.json()["run_id"])
            scope = RunScope(environment.settings.environment_id,
                             environment.identity.memberships[0].organization_id, run_id)
            for action in ("run.read", "wait.create", "run.cancel"):
                grant(environment, run_id, action)
            employee = environment.identity
            now = datetime.now(UTC)
            ownership = ServiceOwnership(
                organization_id=scope.organization_id, department_id=uuid4(),
                responsible_employee_id=employee.principal.principal_id, cost_center_id=uuid4(),
                budget_scope_id=uuid4(), purpose=request.purpose,
                valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(minutes=15),
                approval_ref=uuid4(),
            )
            worker_grants = tuple(
                item.model_copy(update={
                    "grant_id": uuid4(), "approval_ref": ownership.approval_ref,
                })
                for item in employee.grants if item.action in {"application.run", "wait.create"}
            )
            delegation = ServiceDelegation(
                **ownership.model_dump(), delegation_id=delegation_id,
                environment_id=scope.environment_id, executor_id=worker_id,
                initiator_id=employee.principal.principal_id, initiator_issuer=employee.issuer,
                initiator_subject=employee.subject,
                initiator_authentication_version=employee.authentication_version,
                executor_authentication_version=employee.authentication_version,
                resource_ids=(request.application_id, run_id),
                actions=("application.run", "wait.create"),
                revoked_at=None,
            )
            store.put_identity(employee.model_copy(update={
                "subject": worker_subject,
                "principal": PrincipalView(principal_id=worker_id, kind=Kind.SERVICE,
                                           display_name="SIMULATED确认服务", status="Active"),
                "memberships": tuple(item.model_copy(update={"membership_id": uuid4()})
                                     for item in employee.memberships),
                "grants": worker_grants, "service_ownership": ownership,
                "delegations": (delegation,),
            }))
            authenticated = identity.authenticate_service_token(
                SecretStr(environment.token(sub=worker_subject)),
            )
            url = f"/api/v1/runs/{run_id}"
            owner = uuid4()
            if outcome == "revoke":
                revoke_application()
                with pytest.raises(IdentityFailure):
                    worker.run_once(scope, owner, authorize)
                assert client.get(f"{url}/waits", headers=headers).json()["items"] == []
                denied = client.get(url, headers=headers).json()
                assert denied["snapshot_sequence"] == accepted.json()["snapshot_sequence"]
                grant(environment, request.application_id, "application.run")
            assert worker.run_once(scope, owner, authorize)
            assert not worker.run_once(scope, uuid4(), authorize)
            waiting = client.get(f"{url}/waits", headers=headers)
            assert waiting.status_code == 200, waiting.text
            (wait,) = waiting.json()["items"]
            assert wait["question"] == question
            wait_id = UUID(wait["wait_id"])
            step_id = UUID(wait["step_id"])
            assert client.get(url, headers=headers).json()["execution_state"] == "WaitingHuman"
            if outcome == "cancel":
                current = client.get(url, headers=headers).json()
                cancelled = client.post(f"{url}/cancel", headers=headers, json={
                    "expected_version": current["version"], "reason": "取消模拟申请",
                })
                assert cancelled.status_code == 200, cancelled.text
                assert not worker.run_once(scope, uuid4(), authorize)
                assert client.get(url, headers=headers).json()["execution_state"] == "Cancelled"
                return
            grant(environment, wait_id, "wait.decide")
            decided = client.post(f"/api/v1/waits/{wait_id}/decisions", headers=headers, json={
                "decision": {"kind": "REJECT" if outcome == "reject" else "APPROVE"},
                "parameter_hash": wait["parameter_hash"], "expected_version": wait["version"],
                "evidence_refs": [],
            })
            assert decided.status_code == 201, decided.text
            if outcome == "reject":
                assert not worker.run_once(scope, uuid4(), authorize)
                assert client.get(url, headers=headers).json()["execution_state"] == "Rejected"
                return
            if outcome == "revoke":
                revoke_application()
                with pytest.raises(IdentityFailure):
                    worker.run_once(scope, uuid4(), authorize)
                assert client.get(url, headers=headers).json()["execution_state"] == "Running"
                grant(environment, request.application_id, "application.run")
            assert worker.run_once(scope, uuid4(), authorize)
            final = client.get(url, headers=headers)
            assert final.status_code == 200, final.text
            assert final.json()["execution_state"] == "Succeeded"
            grant(environment, step_id, "result.read")
            snapshot = client.get(f"{url}/snapshot", headers=headers).json()
            (step,) = [item for item in snapshot["resources"] if item["resource_type"] == "step"]
            pointer = client.get(f'/api/v1/results/{step["result_ref"]}', headers=headers)
            assert pointer.status_code == 200, pointer.text
            assert pointer.json()["content"]["step_id"] == str(step_id)
            ref = pointer.json()["content"]["result_ref"]
            result = client.get(f"/api/v1/results/{ref}", headers=headers)
            assert result.status_code == 200, result.text
            assert result.json()["content"] == decided.json()
            artifacts = client.get(f"{url}/artifacts", headers=headers)
            assert artifacts.status_code == 200, artifacts.text
            (output,) = [item for item in artifacts.json()["items"]
                         if item["resource_type"] == "step_output"]
            assert (output["result_ref"], output["object_id"], output["run_id"]) == (
                ref, str(step_id), str(run_id),
            )
            assert not worker.run_once(scope, uuid4(), authorize)
            replay = client.post("/api/v1/runs", json=create_body, headers=headers)
            assert replay.status_code == 202, replay.text
            for field in ("run_id", "execution_state", "version", "snapshot_sequence"):
                assert replay.json()[field] == final.json()[field]
            with engine.begin() as connection:
                set_scope(connection, scope)
                (job,) = connection.execute(text(
                    "SELECT step_id,status,fence FROM runtime.job "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id"
                ), scope.parameters())
                assert (job.step_id, job.status) == (step_id, "Completed")
                assert job.fence > 1
    finally:
        engine.dispose()
        api_runs.engine.dispose()


def test_agent_question_wait_is_published_authorized_and_resumable(
    environment: IdentityEnvironment,
) -> None:
    from senly.agent.context_builder import ContextBuilder
    from senly.agent.questions import AgentQuestions, QuestionBinding
    from senly.agent.tool_registry import AgentRole, ToolRegistry
    from senly.contracts.catalog import ToolCatalog
    from senly.contracts.core_models import WaitDecision2
    from senly.contracts.runtime_models import QuestionType, SchemaVersionBinding
    from senly.contracts.signing import parameter_digest
    from senly.model_gateway.bindings import ModelSelection
    from senly.model_gateway.tokenizer import TextCapacityLimits
    from senly.runtime.admission import NodeDefinition
    from senly.runtime.service import RunService
    from senly.runtime.stream import StreamStore
    from sqlalchemy import create_engine
    from sqlalchemy.engine import Connection

    authenticated: AuthenticatedIdentity | None = None

    def capture_identity(request: Request) -> None:
        nonlocal authenticated
        authenticated = trusted_request_identity(request)

    if not isinstance(environment.store, PostgresIdentityStore):
        pytest.skip("Agent 提问持久恢复用例需要 PostgresIdentityStore")
    client, service, provider, request = runtime_client(
        environment, after_run_authorize=capture_identity,
    )
    identity = cast(IdentityService, cast(FastAPI, client.app).state.identity_service)
    store = identity.store
    assert isinstance(store, PostgresIdentityStore)
    catalog_file = Path(__file__).parents[3] / "design/lld/tool-catalog.json"
    registry = ToolRegistry(
        ToolCatalog.model_validate_json(catalog_file.read_bytes()), service.results.registry,
    )
    with pytest.raises(PermissionError, match="角色"):
        registry.bind(AgentRole.PLAN, ("ask_user_question",))
    published = registry.bind(AgentRole.EXECUTE, ("ask_user_question",))
    provider.admissions[request.manifest_id] = replace(
        provider.admissions[request.manifest_id],
        nodes=(
            NodeDefinition("agent-clarification", agent_tools=published),
            NodeDefinition(
                "agent-follow-up", dependencies=("agent-clarification",), queue="agent-follow-up",
                agent_tools=registry.bind(AgentRole.PLAN, ()),
            ),
        ),
    )
    engine = create_engine(
        service.engine.url.set(username="senly_c03_runtime"), hide_parameters=True,
    )
    worker_runs = RunService(
        StreamStore(engine, service.results, timedelta(hours=1)), provider, mode="SIMULATED",
    )
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-agent-question-run",
    }

    def check_current(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> None:
        require_current_authorization(
            connection, store, identity, context, resource, action,
            restricted_locks=True, authenticated_identity=authenticated,
        )

    def context_access(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        assert authenticated is not None
        current = identity.authorize(authenticated, AccessRequest(
            environment_id=context.environment_id, organization_id=context.organization_id,
            resource_id=resource, action=action, purpose=context.purpose,
        ))
        check_current(connection, current, resource, action)
        return current

    selection = ModelSelection(
        manifest_id=request.manifest_id, node_key="agent-clarification",
        capability="text", model_id=uuid4(), revision="1",
    )
    capacity = TextCapacityLimits(input_tokens=1000, output_tokens=100, context_tokens=1100)
    budget_scope_id = uuid4()

    try:
        with client:
            accepted = client.post(
                "/api/v1/runs", json=request.model_dump(mode="json", exclude_unset=True),
                headers=headers,
            )
            assert accepted.status_code == 202, accepted.text
            assert accepted.json()["execution_state"] == "Running"
            run_id = UUID(accepted.json()["run_id"])
            scope = RunScope(
                environment.settings.environment_id,
                environment.identity.memberships[0].organization_id,
                run_id,
            )
            grant(environment, run_id, "run.read")
            grant(environment, run_id, "wait.create")
            snapshot_url = f"/api/v1/runs/{run_id}/snapshot"
            assert client.get(snapshot_url, headers=headers).status_code == 200
            assert authenticated is not None
            context = identity.authorize(authenticated, AccessRequest(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=run_id, action="wait.create", purpose=request.purpose,
            ))
            lease = worker_runs.claim_step(scope, "runtime-compute", uuid4(), 30)
            assert lease is not None
            binding = QuestionBinding(
                object_id=run_id, object_version=str(lease.run_version),
                parameter_hash=parameter_digest({
                    "run_id": str(run_id), "version": lease.run_version,
                }),
                question_type=QuestionType.CLARIFICATION,
                responsible_principal_id=context.initiator_id, responsible_role=None,
                wake_condition_ref="SIMULATED-agent-clarification",
                answer_schema=SchemaVersionBinding(
                    schema_id="urn:senly:simulation:human-answer:1.0.0", schema_version="1.0.0",
                ),
            )
            payload = {
                "question_type": "CLARIFICATION",
                "prompt_text": "请提供模拟任务的范围说明",
                "object_ref": str(run_id),
                "parameter_hash": binding.parameter_hash,
                "expires_at": (datetime.now(UTC) + timedelta(minutes=2)).isoformat(),
            }
            questions = AgentQuestions(worker_runs, registry, check_current)
            with pytest.raises(ValueError, match="Schema"):
                questions.ask(context, lease, binding, {**payload, "executor_id": str(uuid4())})
            with pytest.raises(PermissionError, match="原对象"):
                questions.ask(context, lease, binding, {**payload, "object_ref": str(uuid4())})
            result = questions.ask(context, lease, binding, payload)
            assert questions.ask(context, lease, binding, payload) == result
            with pytest.raises(ValueError, match="原等待"):
                questions.ask(context, lease, binding, {**payload, "prompt_text": "更换问题"})
            assert worker_runs.claim_step(scope, "runtime-compute", uuid4(), 30) is None
            waiting = client.get(f"/api/v1/runs/{run_id}/waits", headers=headers)
            assert waiting.status_code == 200, waiting.text
            (wait,) = waiting.json()["items"]
            assert wait["wait_id"] == str(result.wait_id)
            assert wait["question"] == payload["prompt_text"]
            assert wait["responsible_principal_id"] == str(context.initiator_id)
            assert client.get(snapshot_url, headers=headers).json()["run"][
                "execution_state"
            ] == "WaitingHuman"
            replay = client.post(
                "/api/v1/runs", json=request.model_dump(mode="json", exclude_unset=True),
                headers=headers,
            )
            assert replay.status_code == 202, replay.text
            assert replay.json()["run_id"] == str(run_id)
            assert replay.json()["execution_state"] == "WaitingHuman"
            grant(environment, result.wait_id, "wait.decide")
            decided = client.post(
                f"/api/v1/waits/{result.wait_id}/decisions",
                headers={**headers, "Idempotency-Key": "SIMULATED-agent-clarification-answer"},
                json={
                    "decision": {"kind": "ANSWER", "answer": {"reason": "模拟范围为原任务"}},
                    "parameter_hash": binding.parameter_hash,
                    "expected_version": wait["version"],
                    "evidence_refs": [],
                },
            )
            assert decided.status_code == 201, decided.text
            resumed = worker_runs.claim_step(scope, "runtime-compute", uuid4(), 30)
            assert resumed is not None and resumed.step_id == lease.step_id
            assert resumed.fence > lease.fence
            with pytest.raises(IdentityFailure):
                questions.ask(context, lease, binding, payload)
            refreshed = identity.authorize(authenticated, AccessRequest(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=run_id, action="wait.create", purpose=request.purpose,
            ))
            assert questions.ask(refreshed, lease, binding, payload) == result
            engine.dispose()
            questions = AgentQuestions(worker_runs, registry, check_current)
            builder = ContextBuilder(
                registry, worker_runs.results, context_access, questions=questions,
            )
            read_context = identity.authorize(authenticated, AccessRequest(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=run_id, action="run.read", purpose=request.purpose,
            ))
            checkpoint = worker_runs.read_checkpoint(read_context, run_id, resumed.step_id)
            (saved_wait,) = [
                item for item in checkpoint["waits"] if item["step_id"] == str(resumed.step_id)
            ]
            original_wait_id = UUID(saved_wait["wait_id"])
            assert original_wait_id == result.wait_id
            assert saved_wait["status"] == "Resolved"
            with pytest.raises(ValueError, match="版本|执行资格"), engine.begin() as connection:
                questions.read_decision(connection, refreshed, lease, original_wait_id)
            with pytest.raises(LookupError, match="原等待"), engine.begin() as connection:
                questions.read_decision(connection, refreshed, resumed, uuid4())
            with pytest.raises(IdentityFailure), engine.begin() as connection:
                questions.read_decision(connection, context, resumed, original_wait_id)
            with pytest.raises(ValueError, match="执行资格"), engine.begin() as connection:
                builder.build(
                    connection, read_context, lease, selection, capacity, budget_scope_id, None,
                )
            output_ref = uuid4()
            with engine.begin() as connection:
                original = questions.read_decision(
                    connection, refreshed, resumed, original_wait_id,
                )
                assert original.decision_ref == UUID(decided.json()["decision_id"])
                assert original.object_version == binding.object_version
                assert original.parameter_hash == binding.parameter_hash
                answer = original.decision
                assert isinstance(answer, WaitDecision2)
                assert answer.answer == {"reason": "模拟范围为原任务"}
                assert questions.read_decision(
                    connection, refreshed, resumed, original_wait_id,
                ) == original
                model_input = builder.build(
                    connection, read_context, resumed, selection, capacity, budget_scope_id, None,
                )
                assert model_input.payload["checkpoint"] == {
                    "dependencies": [],
                    "decisions": [{
                        "decision_ref": str(original.decision_ref),
                        "object_version": binding.object_version,
                        "parameter_hash": binding.parameter_hash,
                        "resolution": {"kind": "ANSWER", "answer": answer.answer},
                    }],
                }
                worker_runs.results.save(
                    connection, scope, result_ref=output_ref, resource_type="step_output",
                    object_id=resumed.step_id, version=1,
                    schema_id="urn:senly:simulation:human-answer:1.0.0", schema_version="1.0.0",
                    content=answer.answer,
                )
                worker_runs.commit_step_in_transaction(
                    connection, resumed, output_ref, resumed.run_version,
                )
            snapshot = client.get(snapshot_url, headers=headers)
            assert snapshot.status_code == 200, snapshot.text
            step_pointer = next(
                item for item in snapshot.json()["resources"]
                if item["resource_type"] == "step" and item["object_id"] == str(resumed.step_id)
            )
            follow_up = worker_runs.claim_step(scope, "agent-follow-up", uuid4(), 30)
            assert follow_up is not None and follow_up.step_id != resumed.step_id
            assert worker_runs.claim_step(scope, "runtime-compute", uuid4(), 30) is None
            follow_up_read = identity.authorize(authenticated, AccessRequest(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=run_id, action="run.read", purpose=request.purpose,
            ))
            follow_up_checkpoint = worker_runs.read_checkpoint(
                follow_up_read, run_id, follow_up.step_id,
            )
            prior_step = next(
                item for item in follow_up_checkpoint["steps"]
                if item["step_id"] == str(resumed.step_id)
            )
            follow_up_selection = selection.model_copy(update={"node_key": "agent-follow-up"})
            with pytest.raises(IdentityFailure), engine.begin() as connection:
                builder.build(
                    connection, follow_up_read, follow_up, follow_up_selection,
                    capacity, budget_scope_id, None,
                )
            grant(environment, resumed.step_id, "result.read")
            step_result = client.get(
                f'/api/v1/results/{step_pointer["result_ref"]}', headers=headers,
            )
            assert step_result.status_code == 200, step_result.text
            step = step_result.json()["content"]
            assert (step["step_id"], step["status"], step["result_ref"]) == (
                str(resumed.step_id), "Succeeded", str(output_ref),
            )
            with engine.begin() as connection:
                worker_runs.verify_lease_in_transaction(
                    connection, follow_up, follow_up.run_version,
                )
                saved_output = worker_runs.results.read(
                    connection, scope, UUID(prior_step["result_ref"]),
                )
                assert saved_output.result_ref == str(output_ref)
                assert saved_output.content == {"reason": "模拟范围为原任务"}
                follow_up_input = builder.build(
                    connection, follow_up_read, follow_up, follow_up_selection,
                    capacity, budget_scope_id, None,
                )
                assert follow_up_input.payload["checkpoint"] == {
                    "dependencies": [{
                        "node_key": "agent-clarification", "status": "Succeeded",
                        "result": saved_output.model_dump(mode="json"),
                    }],
                    "decisions": [],
                }
    finally:
        engine.dispose()
        service.engine.dispose()


@pytest.mark.parametrize("revocation", ["token", "session", "resource"])
def test_result_read_revalidates_after_initial_authorization(
    environment: IdentityEnvironment, revocation: str
) -> None:
    revoke = False
    step_id = UUID(int=0)

    def change_current_authority(request: Request) -> None:
        nonlocal revoke
        if not revoke:
            return
        revoke = False
        authenticated = request.state.senly_authenticated_identity
        if revocation == "token":
            environment.store.revoke_token(authenticated.issuer, authenticated.token_id)
        elif revocation == "session":
            environment.store.revoke_session(authenticated.session_digest)
        else:
            updated = environment.identity.model_copy(
                update={
                    "grants": tuple(
                        item
                        for item in environment.identity.grants
                        if item.resource_id != step_id or item.action != "result.read"
                    ),
                    "policy_version": str(int(environment.identity.policy_version) + 1),
                }
            )
            environment.identity = updated
            environment.store.put_identity(updated)

    client, service, _, request = runtime_client(environment, change_current_authority)
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-result-authority",
    }
    with client:
        created = client.post(
            "/api/v1/runs",
            json=request.model_dump(mode="json", exclude_unset=True),
            headers=headers,
        )
        assert created.status_code == 202, created.text
        run_id = UUID(created.json()["run_id"])
        grant(environment, run_id, "run.read")
        snapshot = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers)
        assert snapshot.status_code == 200, snapshot.text
        pointer = next(
            item for item in snapshot.json()["resources"] if item["resource_type"] == "step"
        )
        step_id = UUID(pointer["object_id"])
        grant(environment, step_id, "result.read")
        if revocation == "session":
            callback = start_browser_login(environment, client)
            assert (
                client.get(
                    "/api/v1/auth/callback", params=callback, follow_redirects=False
                ).status_code
                == 303
            )
            headers.pop("Authorization")
        endpoint = f"/api/v1/results/{pointer['result_ref']}"
        allowed = client.get(endpoint, headers=headers)
        assert allowed.status_code == 200, allowed.text
        revoke = True
        denied = client.get(endpoint, headers=headers)
        assert denied.status_code in {401, 403, 409}, denied.text
        assert "content" not in denied.json()
    service.engine.dispose()


@pytest.mark.parametrize("view", ["artifacts", "technical"])
def test_run_inspection_revalidates_after_authorization(
    environment: IdentityEnvironment, view: str
) -> None:
    revoke = False

    def revoke_current_token(request: Request) -> None:
        nonlocal revoke
        if not revoke:
            return
        revoke = False
        authenticated = request.state.senly_authenticated_identity
        environment.store.revoke_token(authenticated.issuer, authenticated.token_id)

    client, service, _, request = runtime_client(
        environment, after_run_authorize=revoke_current_token
    )
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-inspection-authority",
    }
    try:
        with client:
            created = client.post(
                "/api/v1/runs",
                json=request.model_dump(mode="json", exclude_unset=True),
                headers=headers,
            )
            assert created.status_code == 202, created.text
            run_id = UUID(created.json()["run_id"])
            grant(environment, run_id, "run.read")
            path = f"/api/v1/runs/{run_id}/{view}"
            allowed = client.get(path, headers=headers)
            assert allowed.status_code == 200, allowed.text
            records = allowed.json()["items" if view == "artifacts" else "results"]
            assert records and all(item["run_id"] == str(run_id) for item in records)

            revoke = True
            denied = client.get(path, headers=headers)
            assert denied.status_code in {401, 403}
            assert not {"items", "input", "results"}.intersection(denied.json())
    finally:
        service.engine.dispose()


def test_actual_signed_identity_enters_run_api_and_current_revocation(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-api-create",
    }
    with client:
        payload = request.model_dump(mode="json", exclude_unset=True)
        response = client.post(
            "/api/v1/runs",
            json=payload,
            headers=headers,
        )
        assert response.status_code == 202
        submitted = response.json()
        assert submitted["execution_state"] == "Running"
        run_id = UUID(submitted["run_id"])
        assert submitted["initiator_id"] == str(environment.identity.principal.principal_id)
        grant(environment, run_id, "run.read")
        grant(environment, run_id, "run.cancel")
        snapshot = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers)
        assert snapshot.status_code == 200
        cursor = snapshot.json()["run"]["cursor"]
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor", params={"cursor": cursor}, headers=headers
            ).status_code
            == 204
        )
        replay = client.post("/api/v1/runs", json=payload, headers=headers)
        assert replay.status_code == 202, replay.text
        assert (replay.json()["run_id"], replay.json()["version"]) == (
            str(run_id), submitted["version"],
        )
        cancelled = client.post(f"/api/v1/runs/{run_id}/cancel", json={
            "expected_version": submitted["version"], "reason": "结束原任务并保留原记录",
        }, headers={**headers, "Idempotency-Key": "SIMULATED-api-create-cancel"})
        assert cancelled.status_code == 200, cancelled.text
        terminal = cancelled.json()["run"]
        terminal_replay = client.post("/api/v1/runs", json=payload, headers=headers)
        assert terminal_replay.status_code == 202, terminal_replay.text
        assert terminal_replay.json()["run_id"] == str(run_id)
        assert terminal_replay.json()["execution_state"] == "Cancelled"
        assert terminal_replay.json()["version"] == terminal["version"]
        assert terminal_replay.json()["snapshot_sequence"] == terminal["snapshot_sequence"]
        changed = environment.identity.model_copy(
            update={
                "enabled": False,
                "policy_version": str(int(environment.identity.policy_version) + 1),
            }
        )
        environment.store.put_identity(changed)
        assert client.get(f"/api/v1/runs/{run_id}", headers=headers).status_code == 403
    service.engine.dispose()


def test_client_cannot_supply_initiator_or_unapproved_application(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    payload = request.model_dump(mode="json", exclude_unset=True)
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-api-reject",
    }
    with client:
        assert client.post("/api/v1/runs", json=payload, headers=headers).status_code == 403
        grant(environment, request.application_id, "application.run")
        payload["initiator_id"] = str(uuid4())
        assert client.post("/api/v1/runs", json=payload, headers=headers).status_code == 422
    service.engine.dispose()


def test_submit_rechecks_execution_grant_before_creating_run_and_job(
    environment: IdentityEnvironment,
) -> None:
    revoke = True

    def revoke_application_grant(_request: Request) -> None:
        nonlocal revoke
        if not revoke:
            return
        revoke = False
        record = environment.identity
        updated = record.model_copy(update={
            "policy_version": str(int(record.policy_version) + 1),
            "grants": tuple(grant for grant in record.grants if (
                grant.resource_id, grant.action,
            ) != (request.application_id, "application.run")),
        })
        environment.store.put_identity(updated)
        environment.identity = updated

    client, service, _, request = runtime_client(
        environment, after_application_authorize=revoke_application_grant,
    )
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-submit-revocation",
    }
    payload = request.model_dump(mode="json", exclude_unset=True)
    organization_id = environment.identity.memberships[0].organization_id
    initial_scope = RunScope(environment.settings.environment_id, organization_id, UUID(int=0))
    try:
        with client:
            denied = client.post("/api/v1/runs", json=payload, headers=headers)
            assert denied.status_code == 403, denied.text
            with service.engine.begin() as connection:
                set_scope(connection, initial_scope)
                assert connection.scalar(text("""
                    SELECT count(*) FROM runtime.run
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND application_id=:application AND client_key=:key
                """), {
                    **initial_scope.parameters(), "application": request.application_id,
                    "key": headers["Idempotency-Key"],
                }) == 0
            grant(environment, request.application_id, "application.run")
            accepted = client.post("/api/v1/runs", json=payload, headers=headers)
            assert accepted.status_code == 202, accepted.text
            assert accepted.json()["execution_state"] == "Running"
            scope = RunScope(
                initial_scope.environment_id, organization_id, UUID(accepted.json()["run_id"]),
            )
            assert service.claim_step(scope, "runtime-compute", uuid4(), 30) is not None
    finally:
        service.engine.dispose()


def test_list_pages_follow_current_grants_and_stable_query(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    grant(environment, request.application_id, "application.run")
    headers = {"Authorization": "Bearer " + environment.token()}
    ids: list[UUID] = []
    with client:
        for index in range(3):
            response = client.post(
                "/api/v1/runs",
                json=request.model_dump(mode="json", exclude_unset=True),
                headers={**headers, "Idempotency-Key": f"SIMULATED-list-{index}"},
            )
            assert response.status_code == 202
            ids.append(UUID(response.json()["run_id"]))
        grant(environment, ids[0], "run.read")
        grant(environment, ids[2], "run.read")
        first = client.get("/api/v1/runs", params={"limit": 1}, headers=headers)
        assert first.status_code == 200
        page = first.json()
        assert len(page["items"]) == 1 and page["next_cursor"] is not None
        second = client.get(
            "/api/v1/runs", params={"limit": 1, "cursor": page["next_cursor"]}, headers=headers
        )
        assert second.status_code == 200
        all_ids = {UUID(page["items"][0]["run_id"]), UUID(second.json()["items"][0]["run_id"])}
        assert all_ids == {ids[0], ids[2]}
        assert second.json()["next_cursor"] is None
        wrong_query = client.get(
            "/api/v1/runs",
            params={"limit": 1, "cursor": page["next_cursor"], "execution_state": "Running"},
            headers=headers,
        )
        assert wrong_query.status_code == 403
    service.engine.dispose()


def test_expired_http_cursor_refreshes_snapshot_at_same_watermark(
    environment: IdentityEnvironment,
) -> None:
    client, service, _, request = runtime_client(environment)
    simulated_retention = timedelta(seconds=10)
    service.stream.retention = simulated_retention
    grant(environment, request.application_id, "application.run")
    headers = {
        "Authorization": "Bearer " + environment.token(),
        "Idempotency-Key": "SIMULATED-cursor-expiry",
    }
    with client:
        created = client.post(
            "/api/v1/runs",
            json=request.model_dump(mode="json", exclude_unset=True),
            headers=headers,
        )
        assert created.status_code == 202
        run_id = UUID(created.json()["run_id"])
        grant(environment, run_id, "run.read")
        original = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
        cursor = original["run"]["cursor"]
        scope = RunScope(
            UUID(original["run"]["environment_id"]),
            UUID(original["run"]["organization_id"]),
            run_id,
        )
        with service.engine.begin() as connection:
            set_scope(connection, scope)
            position = (
                connection.execute(
                    text(
                        "SELECT cursor,expires_at FROM runtime.stream_head "
                        "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                        "AND run_id=:run_id"
                    ),
                    scope.parameters(),
                )
                .mappings()
                .one()
            )
        time.sleep(max(0.0, (position["expires_at"] - datetime.now(UTC)).total_seconds()))
        with service.engine.begin() as connection:
            set_scope(connection, scope)
            expired = connection.scalar(
                text(
                    "SELECT expires_at<=statement_timestamp() FROM runtime.stream_cursor "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND cursor=:position"
                ),
                {**scope.parameters(), "position": position["cursor"]},
            )
        assert expired is True
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor", params={"cursor": cursor}, headers=headers
            ).status_code
            == 410
        )
        current = client.get(f"/api/v1/runs/{run_id}/snapshot", headers=headers).json()
        assert current["run"]["cursor"] != cursor
        assert current["run"]["version"] == original["run"]["version"]
        assert current["run"]["snapshot_sequence"] == original["run"]["snapshot_sequence"]
        assert current["resources"] == original["resources"]
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor",
                params={"cursor": current["run"]["cursor"]},
                headers=headers,
            ).status_code
            == 204
        )
        assert (
            client.get(
                f"/api/v1/runs/{run_id}/events/cursor", params={"cursor": cursor}, headers=headers
            ).status_code
            == 410
        )
        assert service.claim_step(scope, "runtime-compute", uuid4(), 30) is not None
        with service.engine.begin() as connection:
            head = service.stream.snapshot(connection, scope)
            assert head.run.execution_state.value == "Running"
            rows = (
                connection.execute(
                    text(
                        "SELECT event FROM runtime.stream_event "
                        "WHERE run_id=:run AND sequence>:sequence"
                    ),
                    {"run": run_id, "sequence": int(current["run"]["snapshot_sequence"])},
                )
                .scalars()
                .all()
            )
            assert len(rows) == 1
            assert rows[0]["event_type"] == "step.started"
    service.engine.dispose()
