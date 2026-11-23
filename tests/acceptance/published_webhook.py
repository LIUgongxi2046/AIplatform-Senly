import base64
import hashlib
import hmac
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from typing import Any, cast
from uuid import UUID, uuid4, uuid5

import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi import FastAPI
from httpx2 import Client, Response
from pydantic import SecretStr
from senly.catalog.launch import PublishedWorkflowWorker
from senly.contracts.workflow_trigger_models import PluginTriggerDraft, WebhookTriggerDraft
from senly.identity.models import IdentityRecord, ResourceGrant
from senly.identity.secrets import SecretVersion
from senly.identity.service import IdentityService
from senly.runtime.admission import SCHEMA_DEBUG_NODE, SCHEMA_DEBUG_VARIABLES
from senly.runtime.errors import IdempotencyConflict
from senly.runtime.schema_debug import SchemaDebug
from senly.runtime.service import RunService
from senly.runtime.trigger_events import PluginEvent, TriggerPublication, WebhookEvent
from senly.runtime.webhooks import (
    CatalogPluginPublication,
    CatalogWebhookPublication,
    PublishedWebhook,
    catalog_plugin_id,
    catalog_webhook_id,
    webhook_router,
)
from senly.runtime.wecom_message import WECOM_APPROVAL_EVENT, WECOM_MESSAGE_EVENT
from sqlalchemy import text
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from deploy.simulation import (
    load_simulated_trigger_bindings,
    simulated_cron_executor,
    write_private,
)
from tests.acceptance.published_deployment import ProviderDelivery
from tests.acceptance.published_recovery import ProviderRecovery
from tests.acceptance.wecom_approval_delivery import (
    WECOM_APPROVAL_APP,
    WECOM_APPROVAL_CORP,
    WECOM_APPROVAL_TEMPLATE,
    approval_delivery,
)
from tests.acceptance.wecom_delivery import assert_wecom_delivery
from tests.security.test_request_identity import IdentityEnvironment


def authorize_event_service(
    environment: IdentityEnvironment, employee: IdentityRecord, service: IdentityRecord,
    *, source_id: UUID, budget_id: UUID, purpose: str,
) -> tuple[IdentityRecord, ResourceGrant]:
    source_grant = service.grants[0].model_copy(update={
        "resource_id": source_id, "action": "source_event.read", "purpose": purpose,
        "grant_id": uuid4(), "approval_ref": uuid4(),
    })
    owner = service.service_ownership
    assert owner is not None
    current = environment.store.read_identity(employee.issuer, employee.subject)
    assert current is not None
    grants = (*tuple(item for item in current.grants if item.action in {
        "application.read", "application.run", "project.read", "asset_revision.read",
        "asset_content.read",
    }), source_grant)
    delegation = service.delegations[0].model_copy(update={
        "budget_scope_id": budget_id, "purpose": purpose,
        "resource_ids": tuple(dict.fromkeys(item.resource_id for item in grants)),
        "actions": tuple(dict.fromkeys(item.action for item in grants)),
    })
    service = service.model_copy(update={
        "policy_version": str(int(service.policy_version) + 1),
        "service_ownership": owner.model_copy(update={"budget_scope_id": budget_id,
                                                       "purpose": purpose}),
        "delegations": (delegation,),
        "grants": tuple(item.model_copy(update={"grant_id": uuid4()}) for item in grants),
    })
    environment.store.put_identity(service)
    environment.store.put_identity(current.model_copy(update={
        "policy_version": str(int(current.policy_version) + 1),
        "grants": (*current.grants, source_grant),
    }))
    return service, source_grant


def verify_catalog_event(
    client: TestClient, environment: IdentityEnvironment, engine: Engine,
    service: IdentityRecord, published: dict[str, Any], source_id: UUID,
    employee_headers: dict[str, str], directory: Path, *, human_review: bool = False,
    plugin: PluginTriggerDraft | None = None, deployment_only: bool = False,
) -> ProviderDelivery | None:
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    runtime = cast(RunService, app.state.evaluation_test_runtime)
    original_secret, other_secret = cast(
        tuple[SecretVersion, SecretVersion],
        app.state.plugin_secrets if plugin is not None else app.state.webhook_secrets,
    )
    registrations = cast(dict[UUID, PublishedWebhook], app.state.webhook_publications)
    definition = published["definition"]
    declaration = WebhookTriggerDraft.model_validate(next(
        trigger for trigger in definition["workflow_triggers"] if trigger["kind"] == "WEBHOOK"
    ))
    application_id = UUID(published["application_id"])
    manifest_id = UUID(published["release_pointer"]["manifest_id"])
    organization = service.memberships[0].organization_id
    if plugin is None:
        trigger_id = catalog_webhook_id(application_id, declaration.name)
        node_key = f"trigger-webhook:{trigger_id}"
    else:
        trigger_id = catalog_plugin_id(application_id, plugin.name)
        node_key = f"trigger-plugin:{trigger_id}"
    trigger = TriggerPublication(
        trigger_id=trigger_id, revision=published["revision"],
        node_key=node_key, source_system_id=source_id,
        executor_id=service.principal.principal_id, event_schema_ref=SCHEMA_DEBUG_VARIABLES,
    )
    admission: CatalogWebhookPublication | CatalogPluginPublication
    if plugin is None:
        admission = CatalogWebhookPublication(
            application_id, manifest_id, declaration.name, declaration.path, trigger,
        )
    else:
        admission = CatalogPluginPublication(
            application_id, manifest_id, plugin.name, plugin.plugin, plugin.event, trigger,
        )
    registration = PublishedWebhook(
        service.environment_id, organization, definition["purpose"], admission,
        original_secret.credential_ref, 2048, timedelta(minutes=5), timedelta(minutes=3),
        delegation_id=service.delegations[0].delegation_id,
    )
    endpoint = f"/api/v1/triggers/{trigger_id}/events"
    base_headers = {"Authorization": "Bearer " + environment.token(sub=service.subject),
                    "Content-Type": "application/json"}
    days = {"企业微信": "2026-11-28", "飞书": "2026-11-29", "GitHub": "2026-11-30"}
    day = days[plugin.plugin] if plugin is not None else "2026-11-27"
    webhook = WebhookEvent(
        trigger_id=trigger_id, trigger_revision=trigger.revision, source_system_id=source_id,
        external_event_id="SIMULATED 日报发布事件", nonce=token_urlsafe(24),
        sent_at=datetime.now(UTC), source_object_id="SIMULATED-store-report",
        source_object_version="1",
        payload={"day": day},
    )

    def receive(
        incoming: WebhookEvent, secret: SecretVersion = original_secret,
        target: TestClient = client,
    ) -> Response:
        body = incoming.model_dump_json().encode()
        signature = hmac.digest(secret.value.get_secret_value().encode(), body, "sha256").hex()
        return target.post(endpoint, content=body, headers={
            **base_headers, "X-Senly-Signature": signature,
        })

    registrations[trigger_id] = registration
    if isinstance(admission, CatalogWebhookPublication):
        event = webhook
        registrations[trigger_id] = replace(
            registration, admission=replace(admission, path="/other"),
        )
        assert receive(event).status_code == 403
    else:
        event = PluginEvent.model_validate({
            **webhook.model_dump(), "plugin": admission.plugin, "event": admission.event,
        })
        if plugin is not None and not plugin.enabled:
            assert receive(event).status_code == 403
            with engine.connect() as connection:
                assert connection.scalar(text("""
                    SELECT count(*) FROM runtime.trigger_event
                    WHERE environment_id=:environment AND organization_id=:organization
                      AND trigger_id=:trigger
                """), {"environment": service.environment_id, "organization": organization,
                       "trigger": trigger_id}) == 0
            return None
        assert receive(webhook).status_code == 422
        assert receive(event.model_copy(update={"event": "版本发布"})).status_code == 403
        other = "GitHub" if admission.plugin != "GitHub" else "飞书"
        assert receive(event.model_copy(update={"plugin": other})).status_code == 403
        changed = replace(admission, event="版本发布")
        registrations[trigger_id] = replace(registration, admission=changed)
        assert receive(event.model_copy(update={"event": changed.event})).status_code == 403
    registrations[trigger_id] = replace(registration, credential_ref=other_secret.credential_ref)
    assert receive(event, other_secret).status_code == 403
    registrations[trigger_id] = registration
    assert receive(event, other_secret).status_code == 403
    assert receive(event.model_copy(update={"source_system_id": uuid4()})).status_code == 403
    invalid = receive(event.model_copy(update={"payload": {"day": "invalid date"}}))
    assert invalid.status_code == 422, invalid.text
    private = directory / str(trigger_id)
    private.mkdir(mode=0o700)
    binding: dict[str, Any] = {
        "application_id": str(application_id), "manifest_id": str(manifest_id),
        "name": admission.name, "revision": trigger.revision, "purpose": registration.purpose,
        "source_system_id": str(source_id), "executor_id": str(trigger.executor_id),
        "event_schema_ref": trigger.event_schema_ref, "credential_ref": str(
            original_secret.credential_ref,
        ), "max_body_bytes": 2048, "signature_window_seconds": 300,
        "run_timeout_seconds": 180, "delegation_id": str(registration.delegation_id),
        **({"kind": "WEBHOOK", "path": admission.path}
           if isinstance(admission, CatalogWebhookPublication)
           else {"kind": "PLUGIN", "plugin": admission.plugin, "event": admission.event}),
    }
    configuration: dict[str, Any] = {
        "version": 1, "environment_id": str(service.environment_id),
        "organization_id": str(organization), "cron": [], "signed_events": [binding],
    }
    config_path = private / "trigger-bindings.json"
    credentials_path = private / "trigger-credentials.json"
    github_secret = None
    feishu_credentials = None
    wecom_credentials = None
    credential_versions = [original_secret]
    if plugin is not None and plugin.plugin == "GitHub" and plugin.event == "push":
        github_secret = original_secret.model_copy(update={
            "credential_ref": uuid4(), "version_id": uuid4(), "purpose": "github.verify",
            "value": SecretStr(token_urlsafe(48)),
        })
        credential_versions.append(github_secret)
        binding["github_push"] = {
            "repository_id": 12345, "credential_ref": str(github_secret.credential_ref),
            "input_fields": {"day": "head_commit_date"},
        }
    if plugin is not None and (plugin.plugin, plugin.event) == ("飞书", "im.message.receive_v1"):
        feishu_credentials = tuple(original_secret.model_copy(update={
            "credential_ref": uuid4(), "version_id": uuid4(), "purpose": purpose,
            "value": SecretStr(token_urlsafe(48)),
        }) for purpose in ("feishu.encrypt", "feishu.challenge"))
        encrypt_key, verification_token = feishu_credentials
        credential_versions.extend(feishu_credentials)
        binding["feishu_message"] = {
            "app_id": "cli_simulated", "tenant_key": "simulated_tenant",
            "encrypt_key_ref": str(encrypt_key.credential_ref),
            "verification_token_ref": str(verification_token.credential_ref),
            "input_fields": {"day": "message_date"},
        }
    wecom_approval = plugin is not None and (plugin.plugin, plugin.event) == (
        "企业微信", WECOM_APPROVAL_EVENT,
    )
    if wecom_approval or (
        plugin is not None and (plugin.plugin, plugin.event) == ("企业微信", WECOM_MESSAGE_EVENT)
    ):
        encryption_key = original_secret.model_copy(update={
            "credential_ref": uuid4(), "version_id": uuid4(), "purpose": "wecom.encrypt",
            "value": SecretStr(base64.b64encode(token_bytes(32)).decode().rstrip("=")),
        })
        token = original_secret.model_copy(update={
            "credential_ref": uuid4(), "version_id": uuid4(), "purpose": "wecom.verify",
            "value": SecretStr(uuid4().hex),
        })
        wecom_credentials = (encryption_key, token)
        credential_versions.extend(wecom_credentials)
        references = {"encrypt_key_ref": str(encryption_key.credential_ref),
                      "token_ref": str(token.credential_ref)}
        if wecom_approval:
            binding["wecom_approval"] = {
                **references, "corp_id": WECOM_APPROVAL_CORP, "agent_id": WECOM_APPROVAL_APP,
                "template_id": WECOM_APPROVAL_TEMPLATE, "input_fields": {"day": "approval_date"},
            }
        else:
            binding["wecom_message"] = {
                **references, "corp_id": "ww_simulated", "agent_id": 1000002,
                "input_fields": {"day": "message_date"},
            }
    write_private(credentials_path, json.dumps({
        "version": 1, "consumer_id": str(next(iter(original_secret.consumer_ids))),
        "credentials": [{**item.model_dump(mode="json"), "value": item.value.get_secret_value()}
                        for item in credential_versions],
    }).encode())
    workflow = SchemaDebug(runtime)
    if plugin is None and not human_review:
        write_private(config_path, json.dumps({
            **configuration, "organization_id": str(uuid4()),
        }).encode())
        with pytest.raises(PermissionError, match="环境或组织"):
            load_simulated_trigger_bindings(private, workflow, identity, organization)
        write_private(config_path, json.dumps({
            **configuration, "signed_events": [binding, binding],
        }).encode())
        with pytest.raises(ValueError, match="重复编号"):
            load_simulated_trigger_bindings(private, workflow, identity, organization)
    write_private(config_path, json.dumps(configuration).encode())

    def configured_app() -> FastAPI:
        schedules, receiver = load_simulated_trigger_bindings(
            private, SchemaDebug(runtime), identity, organization,
            provider_executor=lambda principal: simulated_cron_executor(
                environment, identity, principal,
            ),
        )
        assert not schedules and receiver is not None
        deployed = FastAPI()
        deployed.include_router(webhook_router(receiver))
        return deployed

    with TestClient(configured_app()) as configured, ThreadPoolExecutor(max_workers=2) as workers:
        requests = [workers.submit(receive, event, original_secret, configured) for _ in range(2)]
        receipts = [item.result() for item in requests]
    assert [receipt.status_code for receipt in receipts] == [202, 202], [r.text for r in receipts]
    original, repeated = sorted((receipt.json() for receipt in receipts),
                                key=lambda item: item["replayed"])
    assert repeated == {**original, "replayed": True}
    assert original["replayed"] is False
    run_id = UUID(original["run_id"])
    assert receive(event.model_copy(update={"nonce": token_urlsafe(24)})).status_code == 409
    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT e.event_id,e.document,r.manifest_id,r.input,r.status,j.status AS job_status
            FROM runtime.trigger_event e
              JOIN runtime.run r USING(environment_id,organization_id,run_id)
              JOIN runtime.job j USING(environment_id,organization_id,run_id)
            WHERE e.environment_id=:environment AND e.organization_id=:organization
              AND e.trigger_id=:trigger
        """), {"environment": service.environment_id, "organization": organization,
               "trigger": trigger_id}).one()
    assert (row.event_id, row.manifest_id, row.status, row.job_status) == (
        UUID(original["event_id"]), manifest_id, "Running", "Ready",
    )
    assert row.document["event"]["payload"] == {"day": day}
    if plugin is not None:
        assert (row.document["event"]["plugin"], row.document["event"]["event"]) == (
            plugin.plugin, plugin.event,
        )
    assert row.input["source_event_id"] == original["event_id"] and row.input["variables"] == {}
    direct = client.post("/api/v1/runs", headers={
        **employee_headers, "Idempotency-Key": str(uuid4()),
    }, json={
        "application_id": str(application_id), "manifest_id": str(manifest_id),
        "purpose": registration.purpose,
        "deadline_at": (datetime.now(UTC) + timedelta(minutes=3)).isoformat(),
        "input": row.input,
    })
    assert direct.status_code == 403, direct.text
    worker = PublishedWorkflowWorker(SchemaDebug(runtime), identity)
    assert worker.dispatch_once(service.environment_id, organization)
    if human_review:
        run_url = f"/api/v1/runs/{run_id}"
        waiting = client.get(run_url, headers=employee_headers)
        assert waiting.status_code == 200 and waiting.json()["execution_state"] == "WaitingHuman"
        waits = client.get(f"{run_url}/waits", headers=employee_headers)
        assert waits.status_code == 200, waits.text
        (wait,) = waits.json()["items"]
        decision = client.post(f'/api/v1/waits/{wait["wait_id"]}/decisions', headers={
            **employee_headers, "Idempotency-Key": str(uuid4()),
        }, json={
            "decision": {"kind": "APPROVE"}, "parameter_hash": wait["parameter_hash"],
            "expected_version": wait["version"], "evidence_refs": [],
        })
        assert decision.status_code == 201, decision.text
        resumed = PublishedWorkflowWorker(SchemaDebug(runtime), identity)
        assert resumed.dispatch_once(service.environment_id, organization)
    assert not worker.dispatch_once(service.environment_id, organization)
    run = client.get(f"/api/v1/runs/{run_id}", headers=employee_headers)
    assert run.status_code == 200, run.text
    assert run.json()["execution_state"] == "Succeeded"
    result_ref = uuid5(run_id, SCHEMA_DEBUG_NODE)
    result = client.get(f"/api/v1/results/{result_ref}", headers=employee_headers)
    assert result.status_code == 200, result.text
    assert result.json()["content"]["workflow"]["output"] == {"day": day}
    pause_source = run_id
    if github_secret is not None:
        recovery = ProviderRecovery(
            private, environment, engine, organization, trigger_id, "github",
        )
        native_path = f"/api/v1/triggers/{trigger_id}/github"
        native_payload: dict[str, Any] = {
            "repository": {"id": 12345}, "ref": "refs/heads/main",
            "before": "1" * 40, "after": "2" * 40, "created": False, "deleted": False,
            "forced": False, "head_commit": {"timestamp": "2026-11-30T01:00:00+08:00"},
            "commits": [], "pusher": {"name": "SIMULATED"},
        }
        native_body = json.dumps(native_payload).encode()

        def github_signature(body: bytes) -> str:
            assert github_secret is not None
            digest = hmac.digest(github_secret.value.get_secret_value().encode(), body, "sha256")
            return f"sha256={digest.hex()}"

        def send_deployment(target: Client) -> Response:
            body = json.dumps({**native_payload, "after": "3" * 40}).encode()
            return target.post(native_path, content=body, headers={
                "Content-Type": "application/json", "X-GitHub-Event": "push",
                "X-Hub-Signature-256": github_signature(body),
                "X-GitHub-Delivery": str(uuid4()),
            })

        def verify_registration(target: Client) -> None:
            ping = {"repository": {"id": 12345}, "hook_id": 72, "hook": {"id": 72}}
            ping_body = json.dumps(ping).encode()
            headers = {
                "Content-Type": "application/json", "X-GitHub-Event": "ping",
                "X-Hub-Signature-256": github_signature(ping_body),
            }
            with engine.connect() as connection:
                count = text("""
                    SELECT count(*) FROM runtime.trigger_event
                    WHERE environment_id=:environment AND organization_id=:organization
                      AND trigger_id=:trigger
                """)
                scope = {"environment": service.environment_id, "organization": organization,
                         "trigger": trigger_id}
                original_count = connection.scalar(count, scope)
                checked = target.post(native_path, content=ping_body, headers=headers)
                assert checked.status_code == 204 and checked.content == b"", checked.text
                tampered = target.post(native_path, content=ping_body + b" ", headers=headers)
                assert tampered.status_code == 403, tampered.text
                for mismatch in ({"repository": {"id": 9}}, {"hook": {"id": 73}}):
                    wrong = json.dumps({**ping, **mismatch}).encode()
                    rejected = target.post(native_path, content=wrong, headers={
                        **headers, "X-Hub-Signature-256": github_signature(wrong),
                    })
                    assert rejected.status_code == 403, rejected.text
                mislabeled_push = target.post(native_path, content=native_body, headers={
                    **headers, "X-Hub-Signature-256": github_signature(native_body),
                })
                assert mislabeled_push.status_code == 422, mislabeled_push.text
                mislabeled_ping = target.post(native_path, content=ping_body, headers={
                    **headers, "X-GitHub-Event": "push",
                })
                assert mislabeled_ping.status_code == 422, mislabeled_ping.text
                assert connection.scalar(count, scope) == original_count

        if deployment_only:
            return ProviderDelivery(recovery, lambda target: (send_deployment(target),),
                                    verify_registration)

        headers = {"Content-Type": "application/json", "X-GitHub-Event": "push",
                   "X-Hub-Signature-256": github_signature(native_body)}
        with TestClient(configured_app()) as configured:
            with pytest.raises(PermissionError, match="签名"):
                configured.post(native_path, content=native_body + b" ", headers=headers)
            with pytest.raises(PermissionError, match="订阅"):
                configured.post(native_path, content=native_body,
                                headers={**headers, "X-GitHub-Event": "issues"})
            wrong_repo = json.dumps({**native_payload, "repository": {"id": 9}}).encode()
            with pytest.raises(PermissionError, match="仓库"):
                configured.post(native_path, content=wrong_repo, headers={
                    **headers, "X-Hub-Signature-256": github_signature(wrong_repo),
                })
        with recovery.receiver("receive") as (configured, receive_pid):
            delivery = configured.post(native_path, content=native_body, headers={
                **headers, "X-GitHub-Delivery": str(uuid4()),
            })
        assert delivery.status_code == 202, delivery.text
        native_receipt = delivery.json()
        received = recovery.snapshot()
        with engine.connect() as connection:
            source = connection.execute(text("""
                SELECT body_digest,document FROM runtime.trigger_event
                WHERE environment_id=:environment AND organization_id=:organization
                  AND event_id=:event
            """), {"environment": service.environment_id, "organization": organization,
                   "event": UUID(native_receipt["event_id"])}).one()
        assert source.body_digest == hashlib.sha256(native_body).hexdigest()
        assert source.document["event"]["source_object_id"] == "12345"
        assert source.document["event"]["source_object_version"] == native_payload["after"]
        with recovery.receiver("replay") as (restarted, replay_pid):
            duplicate = restarted.post(native_path, content=native_body, headers={
                **headers, "X-GitHub-Delivery": str(uuid4()),
            })
        assert duplicate.status_code == 202, duplicate.text
        assert duplicate.json() == {**native_receipt, "replayed": True}
        recovery.finish(received, (receive_pid, replay_pid))
        native_id = UUID(native_receipt["run_id"])
        pause_source = native_id
        native_ref = uuid5(native_id, SCHEMA_DEBUG_NODE)
        native_result = client.get(f"/api/v1/results/{native_ref}", headers=employee_headers)
        assert native_result.status_code == 200, native_result.text
        assert native_result.json()["content"]["workflow"]["output"] == {"day": "2026-11-29"}

    feishu_event = None
    if feishu_credentials is not None:
        recovery = ProviderRecovery(
            private, environment, engine, organization, trigger_id, "feishu",
        )
        source, feishu_event = assert_feishu_message(
            configured_app, client, employee_headers, feishu_credentials, recovery, worker,
            deployment_only=deployment_only,
        )
        if deployment_only:
            return ProviderDelivery(recovery, lambda target: (feishu_event(target, True),))
        assert source is not None
        pause_source = source
    wecom_event = None
    if wecom_credentials is not None:
        if wecom_approval:
            return approval_delivery(wecom_credentials, ProviderRecovery(
                private, environment, engine, organization, trigger_id, "wecom-approval",
            ))
        recovery = ProviderRecovery(
            private, environment, engine, organization, trigger_id, "wecom",
        )
        source, wecom_event = assert_wecom_delivery(
            configured_app, client, employee_headers, wecom_credentials, recovery, worker,
            deployment_only=deployment_only,
        )
        if deployment_only:
            return ProviderDelivery(recovery, lambda target: (wecom_event(target, True),))
        assert source is not None
        pause_source = source
    paused = client.post(f"/api/v1/triggers/{trigger.node_key}/state", headers={
        **employee_headers, "Idempotency-Key": str(uuid4()),
    }, json={"application_id": str(application_id), "enabled": False})
    assert paused.status_code == 201, paused.text
    assert paused.json()["source_run_id"] == str(pause_source)
    with TestClient(configured_app()) as rebuilt:
        replay = receive(event, target=rebuilt)
        assert replay.status_code == 202 and replay.json() == repeated
        if feishu_event is not None:
            assert feishu_event(rebuilt, False).status_code == 200
            with pytest.raises(PermissionError, match="停用"):
                feishu_event(rebuilt, True)
        if wecom_event is not None:
            assert wecom_event(rebuilt, False).status_code == 200
            with pytest.raises(PermissionError, match="停用"):
                wecom_event(rebuilt, True)
    assert receive(event.model_copy(update={
        "external_event_id": "SIMULATED 后续日报", "nonce": token_urlsafe(24),
    })).status_code == 403
    return None


def assert_feishu_message(
    configured_app: Callable[[], FastAPI], client: TestClient, employee_headers: dict[str, str],
    credentials: tuple[SecretVersion, ...], recovery: ProviderRecovery,
    worker: PublishedWorkflowWorker, *, deployment_only: bool = False,
) -> tuple[UUID | None, Callable[[Client, bool], Response]]:
    endpoint = f"/api/v1/triggers/{recovery.trigger_id}/feishu"
    environment_id = recovery.environment.settings.environment_id
    key, token = (entry.value.get_secret_value() for entry in credentials)
    headers = {"Content-Type": "application/json"}

    def encrypt(plaintext: bytes) -> bytes:
        iv = token_bytes(16)
        padder = padding.PKCS7(128).padder()
        padded = padder.update(plaintext) + padder.finalize()
        cipher = Cipher(algorithms.AES(hashlib.sha256(key.encode()).digest()), modes.CBC(iv))
        encryptor = cipher.encryptor()
        ciphertext = iv + encryptor.update(padded) + encryptor.finalize()
        return json.dumps({"encrypt": base64.b64encode(ciphertext).decode()}).encode()

    def signed(body: bytes, *, age: int = 0) -> dict[str, str]:
        timestamp = str(int(datetime.now(UTC).timestamp()) - age)
        nonce = token_urlsafe(24)
        signature = hashlib.sha256((timestamp + nonce + key).encode() + body).hexdigest()
        return {**headers, "X-Lark-Request-Timestamp": timestamp,
                "X-Lark-Request-Nonce": nonce, "X-Lark-Signature": signature}

    challenge = {"type": "url_verification", "challenge": token_urlsafe(24), "token": token}
    event_id = uuid4().hex
    published_header = {"event_id": event_id, "event_type": "im.message.receive_v1",
                        "app_id": "cli_simulated", "tenant_key": "simulated_tenant"}
    created = datetime(2026, 11, 29, 17, 0, tzinfo=UTC)
    message = {"message_id": "om_" + uuid4().hex, "chat_id": "oc_" + uuid4().hex,
               "chat_type": "p2p", "message_type": "text",
               "create_time": str(int(created.timestamp() * 1000)),
               "content": json.dumps({"text": "SIMULATED 日报"})}
    plaintext = json.dumps({"schema": "2.0", "header": published_header,
                            "event": {"message": message}}).encode()

    def send(target: Client, new_event: bool = False) -> Response:
        event = json.dumps({
            "schema": "2.0", "header": {**published_header, "event_id": uuid4().hex},
            "event": {"message": message},
        }).encode() if new_event else plaintext
        body = encrypt(event)
        return target.post(endpoint, content=body, headers=signed(body))

    if deployment_only:
        return None, send

    with TestClient(configured_app()) as configured:
        bad_challenge = encrypt(json.dumps({**challenge, "token": token_urlsafe(24)}).encode())
        with pytest.raises(ValueError, match="地址校验"):
            configured.post(endpoint, content=bad_challenge, headers=headers)
        body = encrypt(plaintext)
        with pytest.raises(ValueError):
            configured.post(endpoint, content=body, headers=headers)
        with pytest.raises(PermissionError, match="签名"):
            configured.post(endpoint, content=body + b" ", headers=signed(body))
        with pytest.raises(PermissionError, match="有效时间"):
            configured.post(endpoint, content=body, headers=signed(body, age=301))
        for field, value in (("tenant_key", "other_tenant"), ("app_id", "cli_other")):
            wrong_scope = encrypt(json.dumps({
                "schema": "2.0", "header": {**published_header, field: value},
                "event": {"message": message},
            }).encode())
            with pytest.raises(PermissionError, match="应用或租户"):
                configured.post(endpoint, content=wrong_scope, headers=signed(wrong_scope))
        assert not worker.dispatch_once(environment_id, recovery.organization)
    with recovery.receiver("receive") as (configured, receive_pid):
        checked = configured.post(endpoint, content=encrypt(json.dumps(challenge).encode()),
                                  headers=headers)
        assert checked.status_code == 200, checked.text
        assert checked.json() == {"challenge": challenge["challenge"]}
        assert recovery.snapshot() == []
        accepted = send(configured)
        assert accepted.status_code == 200 and accepted.json() == {}, accepted.text
    received = recovery.snapshot()
    with recovery.receiver("replay") as (rebuilt, replay_pid):
        replay = send(rebuilt)
        assert replay.status_code == 200 and replay.json() == {}, replay.text
    with TestClient(configured_app()) as rebuilt:
        conflict = encrypt(json.dumps({
            "schema": "2.0", "header": published_header,
            "event": {"message": {**message, "chat_type": "group"}},
        }).encode())
        with pytest.raises(IdempotencyConflict):
            rebuilt.post(endpoint, content=conflict, headers=signed(conflict))
    with recovery.engine.connect() as connection:
        source = connection.execute(text("""
            SELECT run_id,body_digest,document FROM runtime.trigger_event
            WHERE environment_id=:environment AND organization_id=:organization
              AND trigger_id=:trigger AND external_event_id=:external_id
        """), {"environment": environment_id, "organization": recovery.organization,
               "trigger": recovery.trigger_id, "external_id": f"feishu:{event_id}"}).one()
    assert source.body_digest == hashlib.sha256(plaintext).hexdigest()
    recorded = PluginEvent.model_validate(source.document["event"])
    assert (recorded.source_object_id, recorded.source_object_version, recorded.payload) == (
        message["message_id"], message["create_time"], {"day": "2026-11-29"},
    )
    recovery.finish(received, (receive_pid, replay_pid))
    result = client.get(f"/api/v1/results/{uuid5(source.run_id, SCHEMA_DEBUG_NODE)}",
                        headers=employee_headers)
    assert result.status_code == 200, result.text
    assert result.json()["content"]["workflow"]["output"] == {"day": "2026-11-29"}
    return source.run_id, send
