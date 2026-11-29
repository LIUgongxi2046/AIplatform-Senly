import hmac
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import SecretStr
from senly.agent.context_builder import ContextBuilder
from senly.agent.tool_registry import AgentRole, ToolRegistry
from senly.contracts.catalog import ToolCatalog
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, IdentityRecord, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityService
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.tokenizer import TextCapacityLimits
from senly.runtime.admission import NodeDefinition
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.errors import IdempotencyConflict
from senly.runtime.inspection import RuntimeInspection
from senly.runtime.results import RunScope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from senly.runtime.trigger_events import TriggerPublication, WebhookEvent
from senly.runtime.webhooks import PublishedWebhook, WebhookReceiver
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from test_run_service import scenario
from test_runtime_api import grant

from tests.security.test_request_identity import IdentityEnvironment, service_identity

__all__ = ["service_identity"]


@pytest.mark.parametrize("employee_delegation", [False, True], ids=["service", "employee"])
def test_signed_webhook_admits_original_run_once_and_rechecks_agent_source(
    environment: IdentityEnvironment, service_identity: IdentityRecord, employee_delegation: bool,
) -> None:
    configured, publication, _, request = scenario()
    schemas = configured.results.registry
    runtime = create_engine(
        configured.engine.url.set(username="senly_c03_runtime"), hide_parameters=True,
    )
    gateway = create_engine(
        configured.engine.url.set(username="senly_fr07_gateway"), hide_parameters=True,
    )
    service = RunService(
        StreamStore(runtime, configured.results, timedelta(hours=1)), publication, mode="SIMULATED",
    )
    tools = ToolRegistry(ToolCatalog.model_validate_json(
        (Path(__file__).parents[3] / "design/lld/tool-catalog.json").read_bytes(),
    ), schemas)
    organization = environment.identity.memberships[0].organization_id
    environment_id = environment.settings.environment_id
    executor = service_identity.principal.principal_id
    now = datetime.now(UTC)
    trigger = TriggerPublication(
        trigger_id=uuid4(), revision="1", node_key="trigger-webhook",
        source_system_id=uuid4(), executor_id=executor,
        event_schema_ref="urn:senly:simulation:human-answer:1.0.0",
    )
    downstream = "webhook-follow-up"
    role = tools.bind(AgentRole.PLAN, ())
    admission = replace(publication.admissions[request.manifest_id], trigger=trigger, nodes=(
        NodeDefinition(trigger.node_key, agent_tools=role),
        NodeDefinition(downstream, dependencies=(trigger.node_key,), agent_tools=role),
    ))
    publication.admissions[request.manifest_id] = admission
    owner = service_identity.service_ownership
    assert owner is not None
    base_grant = service_identity.grants[0]
    delegation = service_identity.delegations[0].model_copy(update={
        "resource_ids": (request.application_id,), "actions": ("application.run",),
        "purpose": request.purpose,
    })
    record = service_identity.model_copy(update={
        "policy_version": str(int(service_identity.policy_version) + 1),
        "service_ownership": owner.model_copy(update={"purpose": request.purpose}),
        "delegations": (delegation,),
        "grants": tuple(base_grant.model_copy(update={
            "resource_id": resource, "action": action, "purpose": request.purpose,
            "grant_id": uuid4(),
        }) for resource, action in ((request.application_id, "application.run"),
                                    (trigger.source_system_id, "source_event.read"))),
    })
    store = environment.store
    if not isinstance(store, PostgresIdentityStore):
        pytest.skip("签名 Webhook 持久恢复用例需要 PostgresIdentityStore")
    store.put_identity(record)
    grant(environment, request.application_id, "application.run")
    if employee_delegation:
        grant(environment, trigger.source_system_id, "source_event.read")
    secret = SecretVersion(
        credential_ref=uuid4(), version_id=uuid4(), environment_id=environment_id,
        consumer_ids=frozenset({executor}), purpose="webhook.verify",
        valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(minutes=30),
        revoked_at=None, value=SecretStr(token_urlsafe(40)),
    )
    release = PublishedWebhook(
        environment_id, organization, request.purpose, admission, secret.credential_ref,
        2048, timedelta(minutes=5), timedelta(minutes=3),
        delegation_id=delegation.delegation_id if employee_delegation else None,
    )
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    authenticated = identity.authenticate_service_token(
        SecretStr(environment.token(sub=record.subject)),
    )
    operator = authenticated
    if employee_delegation:
        operator = identity.authenticate(
            Request({"type": "http", "headers": []}),
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token()),
        )

    def grant_operator(resource: UUID, action: str) -> None:
        nonlocal record
        if employee_delegation:
            grant(environment, resource, action)
            return
        record = record.model_copy(update={
            "policy_version": str(int(record.policy_version) + 1),
            "grants": (*record.grants, base_grant.model_copy(update={
                "resource_id": resource, "action": action, "purpose": request.purpose,
                "grant_id": uuid4(),
            })),
        })
        store.put_identity(record)

    def access_request(resource: UUID, action: str) -> AccessRequest:
        return AccessRequest(
            environment_id=environment_id, organization_id=organization,
            resource_id=resource, action=action, purpose=request.purpose,
        )

    def authorize(http_request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(http_request.headers.get("Authorization"))
        user = identity.authenticate(
            http_request, HTTPAuthorizationCredentials(scheme=scheme, credentials=token),
        )
        return identity.authorize(user, access_request(resource, action))

    receiver = WebhookReceiver(
        service, identity, SimulatedSecretProvider(executor, (secret,)),
        {trigger.trigger_id: release}.__getitem__,
    )
    install_runtime(
        app, service, authorize, CursorCodec(SecretStr(token_urlsafe(48)), 3600),
        lambda request: (None, []), webhooks=receiver,
    )
    event = WebhookEvent(
        trigger_id=trigger.trigger_id, trigger_revision=trigger.revision,
        source_system_id=trigger.source_system_id, external_event_id="SIMULATED-库存事件",
        nonce=token_urlsafe(24), sent_at=now, source_object_id="SIMULATED-Store-21",
        source_object_version="17", payload={"reason": "SIMULATED已收到变更"},
    )

    def signed(incoming: WebhookEvent) -> tuple[bytes, str]:
        body = incoming.model_dump_json().encode("utf-8")
        return body, hmac.digest(secret.value.get_secret_value().encode(), body, "sha256").hex()

    try:
        with client:
            body, signature = signed(event)
            with pytest.raises(PermissionError, match="签名"):
                receiver.receive(trigger.trigger_id, authenticated, body, "0" * 64)
            with pytest.raises(PermissionError, match="有效时间"):
                receiver.receive(trigger.trigger_id, authenticated, *signed(event.model_copy(
                    update={"sent_at": now - timedelta(minutes=6)},
                )))
            with pytest.raises(PermissionError, match="版本"):
                receiver.receive(trigger.trigger_id, authenticated, *signed(event.model_copy(
                    update={"trigger_revision": "2"},
                )))
            endpoint = f"/api/v1/triggers/{trigger.trigger_id}/events"
            delivery_headers = {
                "Authorization": "Bearer " + environment.token(sub=record.subject),
                "Content-Type": "application/json", "X-Senly-Signature": signature,
            }
            denied_sender = client.post(endpoint, content=body, headers={
                **delivery_headers, "Authorization": "Bearer " + environment.token(),
            })
            assert denied_sender.status_code == 403, denied_sender.text
            denied_signature = client.post(endpoint, content=body, headers={
                **delivery_headers, "X-Senly-Signature": "0" * 64,
            })
            assert denied_signature.status_code == 403, denied_signature.text
            rejected_body = client.post(endpoint, content=b" " * 2049, headers=delivery_headers)
            assert rejected_body.status_code == 422, rejected_body.text
            with ThreadPoolExecutor(max_workers=2) as deliveries:
                requests = [
                    deliveries.submit(client.post, endpoint, content=body, headers=delivery_headers)
                    for _ in range(2)
                ]
                replies = [delivery.result() for delivery in requests]
            assert all(reply.status_code == 202 for reply in replies)
            received, replay = sorted(replies, key=lambda reply: reply.json()["replayed"])
            assert received.json()["replayed"] is False
            accepted = receiver.receive(trigger.trigger_id, authenticated, body, signature)
            assert accepted.run.execution_state.value == "Running"
            expected_initiator = delegation.initiator_id if employee_delegation else executor
            assert accepted.run.initiator_id == expected_initiator
            assert accepted.replayed
            original = {"event_id": str(accepted.event_id), "run_id": str(accepted.run.run_id)}
            assert received.json() == {**original, "replayed": False}
            assert replay.json() == {**original, "replayed": True}
            repeated = client.post(endpoint, content=body, headers=delivery_headers)
            assert repeated.status_code == 202, repeated.text
            assert repeated.json() == {**original, "replayed": True}
            with pytest.raises(IdempotencyConflict, match="不同正文"):
                receiver.receive(trigger.trigger_id, authenticated, *signed(event.model_copy(
                    update={"source_object_version": "18"},
                )))
            with pytest.raises(IdempotencyConflict, match="随机标识"):
                receiver.receive(trigger.trigger_id, authenticated, *signed(event.model_copy(
                    update={"external_event_id": "SIMULATED-reused-nonce"},
                )))
            attempted = client.post("/api/v1/runs", json={
                **request.model_dump(mode="json", exclude_unset=True),
                "input": {"text": "", "resource_ids": [], "variables": {},
                          "source_event_id": str(accepted.event_id)},
            }, headers={"Authorization": "Bearer " + environment.token(),
                        "Idempotency-Key": "SIMULATED-employee-event"})
            assert attempted.status_code == 403, attempted.text

            run_id = accepted.run.run_id
            grant_operator(run_id, "run.read")
            context = identity.authorize(operator, access_request(run_id, "run.read"))

            def authorize_current(
                connection: Connection, _context: TrustedExecutionContext,
                resource: UUID, action: str,
            ) -> TrustedExecutionContext:
                current = identity.authorize(operator, access_request(resource, action))
                require_current_authorization(
                    connection, store, identity, current, current.resource_id, action,
                    restricted_locks=True, authenticated_identity=operator,
                )
                return current

            control = identity.authorize(
                operator, access_request(request.application_id, "application.run"),
            )
            def revalidate_source(connection: Connection, resource: UUID) -> None:
                authorize_current(connection, context, resource, "run.read")

            state = RuntimeInspection(service).set_trigger_state(
                control, request.application_id, trigger.node_key, False, "SIMULATED-trigger-off",
                visible_ids=[run_id],
                revalidate_source=revalidate_source,
            )
            assert not state.enabled
            with pytest.raises(PermissionError, match="停用"):
                receiver.receive(trigger.trigger_id, authenticated, *signed(event.model_copy(
                    update={
                        "external_event_id": "SIMULATED-after-pause", "nonce": token_urlsafe(24),
                    },
                )))
            assert receiver.receive(trigger.trigger_id, authenticated, body, signature).replayed

            scope = RunScope(environment_id, organization, run_id)
            lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
            assert lease is not None
            selection = ModelSelection(
                manifest_id=request.manifest_id, model_id=uuid4(), revision="1",
                capability="text", node_key=trigger.node_key,
            )
            builder = ContextBuilder(tools, configured.results, authorize_current)
            capacity = TextCapacityLimits(input_tokens=1000, output_tokens=100, context_tokens=1100)
            evidence = [{
                "source_event_id": str(accepted.event_id),
                "trigger_id": str(trigger.trigger_id),
                "trigger_revision": "1", "source_system_id": str(trigger.source_system_id),
                "source_object_id": event.source_object_id, "source_object_version": "17",
                "payload": event.payload,
            }]
            with gateway.begin() as connection:
                result = builder.build(
                    connection, context, lease, selection, capacity, uuid4(), None,
                )
                assert result.payload["evidence"] == evidence
                assert connection.scalar(text("SELECT count(*) FROM runtime.trigger_event")) == 1
            grant_operator(lease.step_id, "result.read")
            with runtime.begin() as connection:
                output = service.results.save(
                    connection, scope, result_ref=uuid4(), resource_type="step_output",
                    object_id=lease.step_id, version=lease.step_version + 1,
                    schema_id=trigger.event_schema_ref, schema_version="1.0.0",
                    content={"reason": "SIMULATED 已核验库存变化"},
                )
                service.commit_step_in_transaction(
                    connection, lease, UUID(output.result_ref), lease.run_version,
                )
            failed_lease = service.claim_step(scope, "runtime-compute", uuid4(), 60)
            assert failed_lease is not None
            assert failed_lease.step_id != lease.step_id
            failed = service.fail_step(
                failed_lease, failed_lease.run_version, ErrorEnvelope(
                    code="SIMULATED_TRIGGER_STEP_FAILED", request_id=uuid4(),
                    message="模拟处理失败",
                    recovery_action=RecoveryAction.READ_CURRENT, retryable=False, related_refs=[],
                ),
            )
            continuation_url = f"/api/v1/runs/{run_id}/continuations"
            command = {
                "expected_version": failed.version, "reason": "核查后继续处理原事件",
            }
            operator_headers = {
                "Authorization": "Bearer " + environment.token(
                    sub=environment.identity.subject if employee_delegation else record.subject,
                ),
                "Idempotency-Key": "SIMULATED-trigger-continue",
            }
            unbound = client.post("/api/v1/runs", json={
                **request.model_dump(mode="json", exclude_unset=True),
                "resumed_from_run_id": str(run_id),
            }, headers={**operator_headers, "Idempotency-Key": "SIMULATED-trigger-without-event"})
            assert unbound.status_code == 403, unbound.text
            continued = client.post(continuation_url, json=command, headers=operator_headers)
            assert continued.status_code == 202, continued.text
            child = continued.json()
            child_id = UUID(child["run_id"])
            assert child_id != run_id
            assert child["resumed_from_run_id"] == str(run_id)
            assert child["manifest_id"] == str(request.manifest_id)
            assert child["initiator_id"] == str(expected_initiator)
            assert child["execution_state"] == "Running"
            for receipt in (
                client.post(continuation_url, json=command, headers=operator_headers),
                client.get(continuation_url, headers=operator_headers),
            ):
                assert receipt.status_code in {200, 202}, receipt.text
                assert receipt.json()["run_id"] == str(child_id)
            conflict = client.post(continuation_url, json=command, headers={
                **operator_headers, "Idempotency-Key": "SIMULATED-second-continuation",
            })
            assert conflict.status_code == 409, conflict.text
            redelivery = receiver.receive(trigger.trigger_id, authenticated, body, signature)
            assert redelivery.run.run_id == run_id
            assert redelivery.run.execution_state.value == "Failed"
            assert redelivery.event_id == accepted.event_id
            grant_operator(child_id, "run.read")
            child_context = identity.authorize(operator, access_request(child_id, "run.read"))
            child_lease = service.claim_step(
                RunScope(environment_id, organization, child_id), "runtime-compute", uuid4(), 60,
            )
            assert child_lease is not None
            next_selection = selection.model_copy(update={"node_key": downstream})
            with gateway.begin() as connection:
                result = builder.build(
                    connection, child_context, child_lease, next_selection, capacity, uuid4(), None,
                )
                assert result.payload["evidence"] == evidence
                assert result.payload["checkpoint"] == {
                    "dependencies": [{
                        "node_key": trigger.node_key, "status": "Skipped",
                        "result": output.model_dump(mode="json"),
                    }],
                    "decisions": [],
                }
                assert connection.scalar(text("SELECT count(*) FROM runtime.trigger_event")) == 1
            operator_record = environment.identity if employee_delegation else record
            policy_version = int(operator_record.policy_version)
            store.put_identity(operator_record.model_copy(update={
                "policy_version": str(policy_version + 1),
                "grants": tuple(
                    item for item in operator_record.grants if item.resource_id != lease.step_id
                ),
            }))
            with pytest.raises(IdentityFailure), gateway.begin() as connection:
                builder.build(
                    connection, child_context, child_lease, next_selection, capacity, uuid4(), None,
                )
            store.put_identity(operator_record.model_copy(update={
                "policy_version": str(policy_version + 2),
                "grants": tuple(
                    item for item in operator_record.grants if item.action != "source_event.read"
                ),
            }))
            with pytest.raises(IdentityFailure), gateway.begin() as connection:
                builder.build(
                    connection, child_context, child_lease, next_selection, capacity, uuid4(), None,
                )
            assert client.get(continuation_url, headers=operator_headers).status_code == 403
            revoked_replay = client.post(continuation_url, json=command, headers=operator_headers)
            assert revoked_replay.status_code == 403, revoked_replay.text
    finally:
        gateway.dispose()
        runtime.dispose()
        configured.engine.dispose()
