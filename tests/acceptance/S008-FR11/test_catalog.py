import json
import os
import socket
import subprocess
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from threading import Event
from time import monotonic, sleep
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from httpx2 import Response
from pydantic import HttpUrl, SecretStr
from senly.assets.api import install_assets
from senly.assets.revisions import AssetService
from senly.catalog.api import install_catalog
from senly.catalog.launch import PublishedWorkflowWorker
from senly.content.errors import ContentFailure
from senly.content.simulation import SimulatedSourceAuthority, register_simulated_source
from senly.contracts.core_models import Kind, PrincipalView
from senly.contracts.identity_models import CredentialReferenceView
from senly.contracts.registry import SchemaRegistry
from senly.contracts.workflow_trigger_models import PluginTriggerDraft
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    IdentityRecord,
    ResourceGrant,
    ServiceDelegation,
    ServiceOwnership,
    TrustedExecutionContext,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityService
from senly.identity.simulation_environment import capture_environment, restore_environment
from senly.quality.api import install_evaluations
from senly.quality.evaluation import EvaluationService
from senly.quality.worker import EvaluationWorker
from senly.runtime.api import install_runtime
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import RunScope
from senly.runtime.schema_debug import SchemaDebug
from senly.runtime.service import RunService
from senly.runtime.webhooks import PublishedWebhook, WebhookReceiver
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, make_url
from starlette.staticfiles import StaticFiles
from starlette.testclient import TestClient
from uvicorn import Config, Server

from deploy.simulation import create_certificate, write_private
from tests.acceptance.asset_support import publish_revision
from tests.acceptance.published_deployment import ProviderDelivery, ProviderDeployment
from tests.acceptance.published_recovery import runtime_service, verify_process_recovery
from tests.acceptance.published_schedule import scoped_event_session, verify_catalog_schedule
from tests.acceptance.published_webhook import authorize_event_service, verify_catalog_event
from tests.security.test_request_identity import (
    IdentityEnvironment,
    service_identity,
    signing_key,
)
from tests.security.test_request_identity import (
    environment as isolated_environment,
)

__all__ = ["isolated_environment", "service_identity", "signing_key"]


@pytest.fixture
def provider_deployment(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> ProviderDeployment | None:
    deployed_cases = ("[independent-deployment]", "[independent-provider-continuation]")
    if request.node.name.endswith(deployed_cases):
        return ProviderDeployment.create(tmp_path)
    return None


@pytest.fixture
def environment(
    request: pytest.FixtureRequest, provider_deployment: ProviderDeployment | None,
) -> Iterator[IdentityEnvironment]:
    if provider_deployment is None:
        yield request.getfixturevalue("isolated_environment")
        return
    with provider_deployment.process("cold", resume=False):
        checkpoint = provider_deployment.checkpoint()
    with contextmanager(restore_environment)(
        checkpoint.identity_material, database_url=os.environ["SENLY_IDENTITY_DATABASE_URL"],
    ) as restored:
        yield restored


@pytest.fixture
def catalog_client(environment: IdentityEnvironment) -> Iterator[TestClient]:
    if os.environ.get("SENLY_PUBLISHED_AGENT_BROWSER") == "1":
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            origin = HttpUrl(f"https://localhost:{listener.getsockname()[1]}")
        environment.settings = environment.settings.model_copy(update={"web_origin": origin})
    url = make_url(os.environ["SENLY_TEST_DATABASE_URL"]).set(username="senly_fr11_catalog")
    engine = create_engine(url, hide_parameters=True)
    asset_engine = create_engine(os.environ["SENLY_FR31_DATABASE_URL"], hide_parameters=True)
    runtime_engine = create_engine(url.set(username="senly_c03_runtime"), hide_parameters=True)
    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user
        """)).one()
        assert not any(row)
    root = Path(__file__).parents[3] / "design" / "lld"
    documents = {
        path.name: json.loads(path.read_text()) for path in root.glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
    schemas = SchemaRegistry(documents.pop("catalog.schema.json"), list(documents.values()))
    client = environment.client()
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    organization = environment.identity.memberships[0].organization_id
    request_actor = ContextVar[AuthenticatedIdentity | None]("request_actor", default=None)

    def authenticate(request: Request) -> AuthenticatedIdentity:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
        return identity.authenticate(request, credentials)

    def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        actor = authenticate(request)
        request_actor.set(actor)
        return identity.authorize(actor, AccessRequest(
            environment_id=environment.settings.environment_id, organization_id=organization,
            resource_id=resource, action=action, purpose="SIMULATED-FR11",
        ))

    store = environment.store
    assert isinstance(store, PostgresIdentityStore)

    def current(
        request: Request, connection: Connection, _context: TrustedExecutionContext,
        resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        context = authorize(request, resource, action)
        require_current_authorization(
            connection, store, identity, context, resource, action,
            restricted_locks=True, authenticated_identity=trusted_request_identity(request),
        )
        return context

    def verify_asset_context(
        connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        require_current_authorization(
            connection, store, identity, context, resource, action, restricted_locks=True,
            authenticated_identity=request_actor.get(),
        )
        return context

    assets = AssetService(asset_engine, schemas, verify_asset_context)
    runtime = runtime_service(runtime_engine, schemas)
    debug = SchemaDebug(runtime)
    install_catalog(
        app, engine, schemas, authorize, lambda req, action: authorize(req, organization, action),
        CursorCodec(SecretStr(str(uuid4())), 600), authorize_in_transaction=current,
        evaluation_runtime=runtime, schema_debug=debug, assets=assets,
    )
    install_evaluations(
        app, runtime, schemas, authorize, current, deadline=timedelta(hours=1),
        cursors=CursorCodec(SecretStr(str(uuid4())), 600),
    )
    app.state.evaluation_test_runtime = runtime

    def visible_runs(request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        record = identity.read_current(authenticate(request))
        now = datetime.now(UTC)
        identifiers = [
            grant.resource_id for grant in record.grants
            if (grant.environment_id, grant.organization_id, grant.purpose, grant.action) == (
                environment.settings.environment_id, organization, "SIMULATED-FR11", "run.read",
            ) and grant.revoked_at is None and grant.valid_from <= now < grant.valid_until
        ]
        return (authorize(request, identifiers[0], "run.read"), identifiers) if identifiers else (
            None, [],
        )

    receiver_id = uuid4()
    starts = datetime.now(UTC)
    signed_event_secrets = tuple(SecretVersion(
        credential_ref=uuid4(), version_id=uuid4(),
        environment_id=environment.settings.environment_id,
        consumer_ids=frozenset({receiver_id}), purpose=purpose,
        valid_from=starts - timedelta(minutes=1), valid_until=starts + timedelta(hours=1),
        revoked_at=None, value=SecretStr(token_urlsafe(48)),
    ) for purpose in ("webhook.verify", "webhook.verify", "plugin.verify", "plugin.verify"))
    webhook_publications: dict[UUID, PublishedWebhook] = {}
    app.state.webhook_secrets = signed_event_secrets[:2]
    app.state.plugin_secrets = signed_event_secrets[2:]
    app.state.webhook_publications = webhook_publications
    receiver = WebhookReceiver(
        runtime, identity, SimulatedSecretProvider(receiver_id, signed_event_secrets),
        webhook_publications.__getitem__,
    )
    install_runtime(
        app, runtime, authorize, CursorCodec(SecretStr(str(uuid4())), 600), visible_runs,
        webhooks=receiver, schema_debug=debug,
        published_workflow_assets=lambda request: AssetService(
            runtime.engine, schemas, lambda conn, ctx, resource, action:
            current(request, conn, ctx, resource, action),
        ),
    )

    install_assets(
        app, assets,
        authorize, lambda req, action: authorize(req, organization, action),
        CursorCodec(SecretStr(str(uuid4())), 600), authorize_in_transaction=current,
    )
    try:
        with client:
            yield client
    finally:
        runtime_engine.dispose()
        engine.dispose()
        asset_engine.dispose()


def extend_grants(record: IdentityRecord, *rights: tuple[UUID, str]) -> IdentityRecord:
    now = datetime.now(UTC)
    return record.model_copy(update={
        "policy_version": str(int(record.policy_version) + 1),
        "grants": (*record.grants, *(ResourceGrant(
            environment_id=record.environment_id,
            organization_id=record.memberships[0].organization_id,
            resource_id=resource, action=action, purpose="SIMULATED-FR11", grant_id=uuid4(),
            valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(hours=1),
            revoked_at=None, approval_ref=uuid4(),
        ) for resource, action in rights)),
    })


def project_input(environment: IdentityEnvironment, name: str) -> dict[str, object]:
    return {
        "name": name,
        "owner_id": str(environment.identity.principal.principal_id),
        "definition": {
            "business_domain_ref": None,
            "purpose": "SIMULATED-FR11",
            "scope_ref": str(uuid4()),
            "processing_region": "SIMULATED-ENV01",
            "budget_scope_id": str(uuid4()),
            "service_objective_ref": str(uuid4()),
            "onboarding_ref": None,
        },
    }


def test_application_workflow_editor_saves_graph_and_application_together(
    environment: IdentityEnvironment, catalog_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = extend_grants(
        environment.identity, (organization, "project.create"),
        (organization, "application.create"), (organization, "asset_content.create"),
    )
    environment.store.put_identity(employee)
    headers = {"Authorization": "Bearer " + environment.token()}
    created = catalog_client.post(
        "/api/v1/projects", json=project_input(environment, "SIMULATED 编排工作台"),
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert created.status_code == 201, created.text
    project_id = UUID(created.json()["project_id"])
    schema_refs: list[UUID] = []
    for field in ("input", "output"):
        content = catalog_client.post(
            "/api/v1/asset-contents", json={
                "kind": "APPLICATION_SCHEMA", "schema_version": "1.0.0",
                "content": {"schema": {"type": "object", "title": field}},
            }, headers={**headers, "Idempotency-Key": str(uuid4())},
        )
        assert content.status_code == 201, content.text
        schema_refs.append(UUID(content.json()["content_id"]))
    employee = extend_grants(
        employee, (project_id, "project.read"),
        *((schema_ref, "asset_content.read") for schema_ref in schema_refs),
    )
    environment.store.put_identity(employee)
    definition = {
        "kind": "Workflow", "purpose": "SIMULATED-FR11",
        "configuration_revision_id": str(uuid4()),
        "input_schema_ref": str(schema_refs[0]), "output_schema_ref": str(schema_refs[1]),
        "dependency_versions": [{"resource_id": str(uuid4()), "version": "1"}],
        "required_permissions": [], "budget_scope_id": str(uuid4()),
        "processing_region": "SIMULATED-ENV01", "service_objective_ref": str(uuid4()),
        "channel_config_refs": [], "sdk_compatibility_ref": str(uuid4()),
    }
    created = catalog_client.post(
        "/api/v1/applications",
        json={
            "project_id": str(project_id), "name": "SIMULATED 编排应用",
            "owner_id": str(employee.principal.principal_id), "definition": definition,
        },
        headers={**headers, "Idempotency-Key": str(uuid4())},
    )
    assert created.status_code == 201, created.text
    app_id = UUID(created.json()["application_id"])
    employee = extend_grants(employee, (app_id, "application.read"))
    environment.store.put_identity(employee)
    path = f"/api/v1/applications/{app_id}/workflow"
    empty = catalog_client.get(path, headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["mode"] == "Workflow"
    assert empty.json()["workflow"] is None
    system_variables = empty.json()["system_variables"]
    assert {item["name"] for item in system_variables} == {
        "user_id", "run_id", "organization_id", "application_id", "session_id",
    }
    assert all(
        item["scope"] == "SYSTEM" and "default_value" not in item
        for item in system_variables
    )
    graph = {
        "nodes": [
            {"id": "input", "kind": "start", "title": "接收数据", "x": 130, "y": 100},
            {"id": "output", "kind": "end", "title": "交付日报", "x": 370, "y": 100},
        ],
        "edges": [
            {"id": "first", "source_id": "input", "target_id": "output", "condition": "完成"},
        ],
    }
    key = {**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'}
    denied = catalog_client.put(path, json=graph, headers=key)
    assert denied.status_code == 403, denied.text
    employee = extend_grants(employee, (app_id, "application.update_draft"))
    environment.store.put_identity(employee)
    absent = catalog_client.put(path, headers=key)
    assert absent.status_code == 422, absent.text
    incorrect_media = catalog_client.put(
        path, content="工作流", headers={**key, "Content-Type": "text/plain"},
    )
    assert incorrect_media.status_code == 422, incorrect_media.text
    forbidden = catalog_client.put(
        path, json={**graph, "variables": system_variables},
        headers={**key, "Idempotency-Key": str(uuid4())},
    )
    assert forbidden.status_code == 422, forbidden.text
    assert forbidden.json()["code"] == "CATALOG_SYSTEM_VARIABLE_READ_ONLY"
    reserved = catalog_client.put(
        path, json={
            "nodes": [{**graph["nodes"][0], "id": "sys"}, graph["nodes"][1]],
            "edges": [{**graph["edges"][0], "source_id": "sys"}],
        },
        headers={**key, "Idempotency-Key": str(uuid4())},
    )
    assert reserved.status_code == 422, reserved.text
    assert reserved.json()["code"] == "CATALOG_WORKFLOW_NAMESPACE_RESERVED"
    invalid_coordinates = {
        **graph, "nodes": [{**graph["nodes"][0], "x": "130"}, graph["nodes"][1]],
    }
    invalid_wire = catalog_client.put(
        path, json=invalid_coordinates, headers={**key, "Idempotency-Key": str(uuid4())},
    )
    assert invalid_wire.status_code == 422, invalid_wire.text
    assert invalid_wire.json()["code"] == "CATALOG_WORKFLOW_SCHEMA_INVALID"
    assert catalog_client.get(path, headers=headers).json() == empty.json()
    saved = catalog_client.put(path, json=graph, headers=key)
    assert saved.status_code == 200, saved.text
    assert saved.headers["ETag"] == '"2"'
    first = saved.json()
    assert first["mode"] == "Workflow"
    assert first["workflow"] == graph
    assert first["system_variables"] == system_variables
    assert first["asset_revision"] == "1"
    assert first["application_revision"] == "2"
    assert catalog_client.get(path, headers=headers).json() == first
    assert catalog_client.put(path, json=graph, headers=key).json() == first
    edited_graph = {**graph, "notes": ["保留历史连接"]}
    edited_draft = {**edited_graph, "mode": "Chatflow"}
    stale_headers = {**key, "Idempotency-Key": str(uuid4())}
    stale = catalog_client.put(path, json=edited_draft, headers=stale_headers)
    assert stale.status_code == 409, stale.text
    next_headers = {**stale_headers, "If-Match": '"2"'}
    invalid = catalog_client.put(
        path, json={**edited_graph, "mode": "Prompt"}, headers=next_headers,
    )
    assert invalid.status_code == 422, invalid.text
    second = catalog_client.put(path, json=edited_draft, headers=next_headers)
    assert second.status_code == 200, second.text
    assert second.json()["asset_revision"] == "2"
    assert second.json()["mode"] == "Chatflow"
    assert second.json()["workflow"] == edited_graph
    assert second.json()["workflow_revision_ref"] != first["workflow_revision_ref"]
    assert catalog_client.get(path, params={"revision": 2}, headers=headers).json() == first
    replay = catalog_client.put(path, json=edited_draft, headers=next_headers)
    assert replay.json() == second.json()
    conflict = catalog_client.put(
        path, json={**edited_draft, "mode": "Workflow"}, headers=next_headers,
    )
    assert conflict.status_code == 409, conflict.text
    app = catalog_client.get(f"/api/v1/applications/{app_id}", headers=headers)
    assert app.json()["definition"]["kind"] == "Chatflow"
    assert app.json()["definition"]["workflow_revision_ref"] == (
        second.json()["workflow_revision_ref"]
    )

    package_path = f"/api/v1/applications/{app_id}/workflow-package"
    read_only = catalog_client.get(package_path, params={"revision": 2}, headers=headers)
    assert read_only.status_code == 403, read_only.text
    employee = extend_grants(employee, (app_id, "application.export"))
    environment.store.put_identity(employee)
    exported = catalog_client.get(package_path, params={"revision": 2}, headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.headers["ETag"] == '"2"'
    package = exported.json()
    assert package["kind"] == "senly-workflow"
    assert package["version"] == "2.0"
    assert package["app"]["mode"] == "Workflow"
    assert package["workflow"]["graph"] == graph
    assert package["workflow"]["system_variables"] == system_variables
    assert package["workflow"]["dependencies"] == definition["dependency_versions"]
    preview_path = f"/api/v1/applications/{app_id}/preview-workflow-package"
    preview = catalog_client.post(preview_path, json=package, headers=headers)
    assert preview.status_code == 200, preview.text
    assert preview.json() == package
    invalid_package = {
        **package, "workflow": {**package["workflow"], "graph": invalid_coordinates},
    }
    invalid_preview = catalog_client.post(preview_path, json=invalid_package, headers=headers)
    assert invalid_preview.status_code == 422, invalid_preview.text
    assert invalid_preview.json()["code"] == "CATALOG_WORKFLOW_SCHEMA_INVALID"
    legacy_package: dict[str, Any] = {
        "kind": "senly-workflow", "version": "1.0",
        "app": {"id": "WF-970c412a", "name": "SIMULATED 门店回执", "mode": "Workflow"},
        "workflow": {
            "graph": {
                "nodes": [
                    {"id": "input", "type": "rect", "x": 130, "y": 100,
                     "text": {"value": "接收数据", "x": 130, "y": 100},
                     "properties": {"kind": "start", "config": {}, "timeout": 45, "retry": 0}},
                    {"id": "output", "type": "rect", "x": 370, "y": 100, "text": "交付日报",
                     "properties": {
                         "kind": "end", "config": {"输出变量": "total={{start.total}}"},
                     }},
                ],
                "edges": [
                    {"id": "first", "type": "polyline", "sourceNodeId": "input",
                     "targetNodeId": "output", "text": {"value": "完成", "x": 240, "y": 100}},
                ],
            },
            "input_variables": [{
                "scope": "输入变量", "name": "total", "type": "integer", "required": True,
                "value": 0, "description": "日报合计",
            }],
            "system_variables": [{
                "scope": "系统变量", "name": "sys.user_id", "type": "string", "required": True,
                "value": "SIMULATED-EMPLOYEE-IN-PROTOTYPE", "description": "服务端身份上下文",
            }],
            "dependencies": [],
        },
    }
    legacy = catalog_client.post(preview_path, json=legacy_package, headers=headers)
    assert legacy.status_code == 200, legacy.text
    legacy_preview = legacy.json()
    assert legacy_preview["format"] == "logicflow"
    assert legacy_preview["dependency_review"] == []
    normalized = legacy_preview["package"]
    assert normalized["workflow"]["graph"]["nodes"][0]["timeout_seconds"] == 45
    assert normalized["workflow"]["graph"]["nodes"][0]["title"] == "接收数据"
    assert normalized["workflow"]["graph"]["edges"] == graph["edges"]
    assert normalized["workflow"]["input_variables"][0]["default_value"] == 0
    assert normalized["workflow"]["system_variables"] == system_variables
    assert "SIMULATED-EMPLOYEE-IN-PROTOTYPE" not in legacy.text
    unbound_legacy = {**legacy_package, "version": 2, "workflow": {**legacy_package["workflow"],
        "dependencies": [{
            "type": "model", "id": "企业通用语言模型", "version": "2026.10", "status": "已绑定",
        }],
    }}
    unbound = catalog_client.post(preview_path, json=unbound_legacy, headers=headers)
    assert unbound.status_code == 200, unbound.text
    assert unbound.json()["package"] is None
    assert unbound.json()["dependency_review"] == [{
        "kind": "model", "name": "企业通用语言模型", "source_version": "2026.10", "binding": None,
    }]
    legacy_secret = {**legacy_package, "workflow": {**legacy_package["workflow"],
        "environment_variables": [{"scope": "环境变量", "name": "credential", "type": "secret",
            "credential_ref": "SIMULATED-private-reference", "value": "SIMULATED-DENIED-PLAINTEXT",
            "description": "工具凭证"}],
    }}
    rejected = catalog_client.post(preview_path, json=legacy_secret, headers=headers)
    assert rejected.status_code == 422, rejected.text
    assert "SIMULATED-DENIED-PLAINTEXT" not in rejected.text
    broken = {
        **package, "workflow": {
            **package["workflow"], "graph": {
                **graph, "edges": [{**graph["edges"][0], "target_id": "unknown"}],
            },
        },
    }
    assert catalog_client.post(preview_path, json=broken, headers=headers).status_code == 422
    assert catalog_client.get(path, headers=headers).json() == second.json()
    replace_headers = {**headers, "If-Match": '"3"', "Idempotency-Key": str(uuid4())}
    replacement: dict[str, Any] = {
        "package": package, "reviewed": True, "credential_bindings": {},
    }
    unreviewed = catalog_client.put(
        package_path, json={**replacement, "reviewed": False}, headers=replace_headers,
    )
    assert unreviewed.status_code == 422, unreviewed.text
    invalid_replace = catalog_client.put(
        package_path, json={**replacement, "package": invalid_package}, headers=replace_headers,
    )
    assert invalid_replace.status_code == 422, invalid_replace.text
    assert invalid_replace.json()["code"] == "CATALOG_WORKFLOW_SCHEMA_INVALID"
    assert catalog_client.get(path, headers=headers).json() == second.json()
    wrong_dependency = {**package, "workflow": {**package["workflow"], "dependencies": [
        {**package["workflow"]["dependencies"][0], "version": "2"},
    ]}}
    unrelated = catalog_client.put(
        package_path, json={**replacement, "package": wrong_dependency}, headers=replace_headers,
    )
    assert unrelated.status_code == 422, unrelated.text
    stale_package = catalog_client.put(
        package_path, json=replacement, headers={**replace_headers, "If-Match": '"2"'},
    )
    assert stale_package.status_code == 409, stale_package.text
    replaced = catalog_client.put(package_path, json=replacement, headers=replace_headers)
    assert replaced.status_code == 200, replaced.text
    assert replaced.headers["ETag"] == '"4"'
    assert replaced.json()["mode"] == "Workflow"
    assert replaced.json()["workflow"] == {**graph, "variables": []}
    assert catalog_client.get(path, headers=headers).json() == replaced.json()
    assert catalog_client.get(path, params={"revision": 3}, headers=headers).json() == second.json()
    assert catalog_client.put(
        package_path, json=replacement, headers=replace_headers,
    ).json() == replaced.json()

    variable = {
        "name": "report_credential", "scope": "ENVIRONMENT", "type": "secret",
        "required": True, "purpose": "日报数据凭证", "credential_ref": "UNBOUND",
    }
    with_secret = {**package, "workflow": {
        **package["workflow"], "environment_variables": [variable],
    }}
    binding: dict[str, Any] = {**replacement, "package": with_secret}
    credential_headers = {**headers, "If-Match": '"4"', "Idempotency-Key": str(uuid4())}
    missing = catalog_client.put(package_path, json=binding, headers=credential_headers)
    assert missing.status_code == 422, missing.text
    assert missing.json()["code"] == "CATALOG_PACKAGE_CREDENTIAL_INVALID"

    reference = uuid4()
    binding["credential_bindings"] = {"report_credential": str(reference)}
    unauthorized = catalog_client.put(package_path, json=binding, headers=credential_headers)
    assert unauthorized.status_code == 403, unauthorized.text
    employee = extend_grants(employee, (reference, "credential_reference.read"))
    environment.store.put_identity(employee)
    unregistered = catalog_client.put(package_path, json=binding, headers=credential_headers)
    assert unregistered.status_code == 422, unregistered.text
    assert unregistered.json()["code"] == "CATALOG_PACKAGE_CREDENTIAL_UNAVAILABLE"
    assert catalog_client.get(path, headers=headers).json() == replaced.json()

    now = datetime.now(UTC)
    validity = {
        "valid_from": (now - timedelta(minutes=1)).isoformat(),
        "valid_until": (now + timedelta(minutes=5)).isoformat(),
    }
    version = str(uuid4())
    credential = str(uuid4())
    actor = employee.principal.principal_id
    copy_id = uuid4()
    sim_resource = CredentialReferenceView.model_validate({
        "environment_id": str(environment.settings.environment_id),
        "organization_id": str(organization), "resource_id": str(reference), "version": "1",
        "created_by": str(actor), "created_at": now.isoformat(), "updated_at": now.isoformat(),
        "definition": {
            **validity, "purpose": "SIMULATED-FR11", "credential_ref": credential,
            "consumer_ids": [str(app_id), str(copy_id)], "name": "SIMULATED 日报凭证",
            "provider_ref": str(uuid4()), "owner_id": str(actor), "scope_ref": str(uuid4()),
            "rotation_policy_ref": str(uuid4()), "retention_policy_ref": str(uuid4()),
        },
        "state": "Active", "current_version_id": version,
        "pending_version_id": None, "last_rotated_at": None, "next_rotation_at": None,
        "verification_ref": str(uuid4()), "recovery_condition_ref": None,
        "consumer_set_snapshot_ref": str(uuid4()), "effect_receipts": [],
        "versions": [{
            **validity, "version_id": version, "state": "Active", "revoked_at": None,
            "verification_ref": str(uuid4()), "rotation_ref": str(uuid4()),
        }],
    }).model_dump(mode="json")
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    try:
        with engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO identity.managed_resource(
                    environment_id,organization_id,resource_id,resource_kind,version,
                    payload,created_by,created_at,updated_at
                ) VALUES(:env,:org,:id,'credential-references',1,:payload,:actor,:now,:now)
            """).bindparams(bindparam("payload", type_=JSONB)), {
                "env": environment.settings.environment_id, "org": organization,
                "id": reference, "actor": actor, "now": now, "payload": sim_resource,
            })
            assert connection.scalar(text("""
                SELECT NOT has_column_privilege(
                    'senly_fr11_catalog','identity.managed_resource','payload','SELECT'
                )
            """)) is True
        bound = catalog_client.put(package_path, json=binding, headers=credential_headers)
        assert bound.status_code == 200, bound.text
        assert bound.json()["workflow"]["variables"] == [{
            **variable, "credential_ref": credential,
        }]
        exported_again = catalog_client.get(package_path, headers=headers)
        assert exported_again.status_code == 200, exported_again.text
        assert credential not in exported_again.text and str(reference) not in exported_again.text
        assert exported_again.json()["workflow"]["environment_variables"] == [variable]
        copy_path = f"/api/v1/applications/{app_id}/copy-workflow-package"
        copy_headers = {**headers, "If-Match": '"5"', "Idempotency-Key": str(uuid4())}
        copy_body = {
            **binding, "name": "SIMULATED 日报独立副本", "application_id": str(copy_id),
        }
        creator = employee.model_copy(update={
            "policy_version": str(int(employee.policy_version) + 1),
            "grants": tuple(grant for grant in employee.grants if (
                grant.resource_id, grant.action,
            ) != (organization, "application.create")),
        })
        environment.store.put_identity(creator)
        denied_copy = catalog_client.post(copy_path, json=copy_body, headers=copy_headers)
        assert denied_copy.status_code == 403, denied_copy.text
        employee = extend_grants(creator, (organization, "application.create"))
        environment.store.put_identity(employee)
        stale_copy = catalog_client.post(
            copy_path, json=copy_body, headers={**copy_headers, "If-Match": '"4"'},
        )
        assert stale_copy.status_code == 409, stale_copy.text
        invalid_copy = catalog_client.post(
            copy_path, json={**copy_body, "package": invalid_package}, headers=copy_headers,
        )
        assert invalid_copy.status_code == 422, invalid_copy.text
        assert invalid_copy.json()["code"] == "CATALOG_WORKFLOW_SCHEMA_INVALID"
        unbound_copy = uuid4()
        wrong_consumer = catalog_client.post(
            copy_path, json={**copy_body, "application_id": str(unbound_copy)},
            headers=copy_headers,
        )
        assert wrong_consumer.status_code == 422, wrong_consumer.text
        assert wrong_consumer.json()["code"] == "CATALOG_PACKAGE_CREDENTIAL_UNAVAILABLE"
        copied = catalog_client.post(copy_path, json=copy_body, headers=copy_headers)
        assert copied.status_code == 201, copied.text
        assert copied.headers["ETag"] == '"1"'
        result = copied.json()
        assert result["application_id"] == str(copy_id)
        assert result["project_id"] == str(project_id)
        assert result["revision"] == "1" and result["release_pointer"] is None
        assert result["definition"]["workflow_revision_ref"] != (
            bound.json()["workflow_revision_ref"]
        )
        assert result["definition"]["configuration_revision_id"] != definition[
            "configuration_revision_id"
        ]
        assert result["definition"]["dependency_versions"] == definition["dependency_versions"]
        assert result["definition"]["input_schema_ref"] == str(schema_refs[0])
        assert result["definition"]["output_schema_ref"] == str(schema_refs[1])
        assert catalog_client.post(copy_path, json=copy_body, headers=copy_headers).json() == result
        collision = catalog_client.post(
            copy_path, json={
                **copy_body, "name": "SIMULATED 重复编号", "application_id": str(app_id),
            },
            headers={**copy_headers, "Idempotency-Key": str(uuid4())},
        )
        assert collision.status_code == 409, collision.text
        assert collision.json()["code"] == "CATALOG_RESOURCE_ID_TAKEN"
        duplicate = catalog_client.post(
            copy_path, json={**copy_body, "application_id": str(uuid4())},
            headers={**copy_headers, "Idempotency-Key": str(uuid4())},
        )
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.json()["code"] == "CATALOG_APPLICATION_NAME_TAKEN"
        with engine.begin() as connection:
            assert connection.scalar(text("""
                SELECT COUNT(*) FROM catalog.application
                WHERE environment_id=:env AND organization_id=:org AND application_id=:id
            """), {
                "env": environment.settings.environment_id, "org": organization, "id": unbound_copy,
            }) == 0
        assert catalog_client.get(path, headers=headers).json() == bound.json()
        copy_workflow = f"/api/v1/applications/{copy_id}/workflow"
        assert catalog_client.get(copy_workflow, headers=headers).status_code == 403
        employee = extend_grants(employee, (copy_id, "application.read"))
        environment.store.put_identity(employee)
        first_copy = catalog_client.get(copy_workflow, headers=headers)
        assert first_copy.status_code == 200, first_copy.text
        assert first_copy.json()["asset_revision"] == "1"
        assert first_copy.json()["workflow"] == bound.json()["workflow"]
        employee = extend_grants(employee, (copy_id, "application.update_draft"))
        environment.store.put_identity(employee)
        updated_copy = catalog_client.put(
            f"/api/v1/applications/{copy_id}/workflow-package", json={
                "package": normalized, "reviewed": True, "credential_bindings": {},
            },
            headers={**headers, "If-Match": '"1"', "Idempotency-Key": str(uuid4())},
        )
        assert updated_copy.status_code == 200, updated_copy.text
        assert updated_copy.json()["asset_revision"] == "2"
        assert updated_copy.json()["workflow"]["variables"] == [
            normalized["workflow"]["input_variables"][0],
        ]
        original_copy = catalog_client.get(copy_workflow, params={"revision": 1}, headers=headers)
        assert original_copy.json() == first_copy.json()
        assert catalog_client.get(path, headers=headers).json() == bound.json()

        features = {
            "opening_message": "你好，今天需要核查哪家门店？",
            "suggested_questions": ["查询门店库存", "生成经营日报"],
            "follow_up_questions": True, "voice_input": False, "voice_output": False,
            "file_upload": True, "file_types": ["PDF", "DOCX"], "max_files": 5,
            "show_citations": True, "moderation": "KEYWORDS",
            "moderation_notice": "当前内容需要人工复核", "annotated_replies": False,
            "match_threshold": 0.9, "alternative_answers": False,
        }
        application_path = f"/api/v1/applications/{app_id}"
        old_definition = catalog_client.get(application_path, headers=headers).json()["definition"]
        feature_headers = {
            **headers, "If-Match": '"5"', "Idempotency-Key": str(uuid4()),
        }
        invalid_features = catalog_client.patch(application_path, json={"definition": {
            **old_definition, "chatflow_features": {**features, "match_threshold": 2},
        }}, headers=feature_headers)
        assert invalid_features.status_code == 422, invalid_features.text
        stored_features = catalog_client.patch(application_path, json={"definition": {
            **old_definition, "kind": "Chatflow", "chatflow_features": features,
        }}, headers=feature_headers)
        assert stored_features.status_code == 200, stored_features.text
        assert stored_features.headers["ETag"] == '"6"'
        assert stored_features.json()["definition"]["chatflow_features"] == features
        assert stored_features.json()["definition"]["configuration_revision_id"] != (
            old_definition["configuration_revision_id"]
        )
        assert "chatflow_features" not in catalog_client.get(
            application_path, headers=headers, params={"revision": 5},
        ).json()["definition"]
        packed_features = catalog_client.get(package_path, headers=headers)
        assert packed_features.status_code == 200, packed_features.text
        assert packed_features.json()["workflow"]["features"] == features

        feature_package = {
            **normalized, "app": {**normalized["app"], "mode": "Chatflow"},
            "workflow": {**normalized["workflow"], "features": features},
        }
        target_application = f"/api/v1/applications/{copy_id}"
        restored_features = catalog_client.put(
            f"{target_application}/workflow-package",
            json={"package": feature_package, "reviewed": True, "credential_bindings": {}},
            headers={**headers, "If-Match": '"2"', "Idempotency-Key": str(uuid4())},
        )
        assert restored_features.status_code == 200, restored_features.text
        target_features = catalog_client.get(target_application, headers=headers)
        assert target_features.json()["definition"]["chatflow_features"] == features
        assert target_features.json()["definition"]["kind"] == "Chatflow"
        default_package = {
            **feature_package,
            "workflow": {
                name: value for name, value in feature_package["workflow"].items()
                if name != "features"
            },
        }
        preserved = catalog_client.put(
            f"{target_application}/workflow-package", json={
                "package": default_package, "reviewed": True, "credential_bindings": {},
            }, headers={**headers, "If-Match": '"3"', "Idempotency-Key": str(uuid4())},
        )
        assert preserved.status_code == 200, preserved.text
        assert catalog_client.get(target_application, headers=headers).json()[
            "definition"
        ]["chatflow_features"] == features
        empty_features: dict[str, object] = {}
        empty_settings_package = {
            **default_package,
            "workflow": {**default_package["workflow"], "features": empty_features},
        }
        cleared = catalog_client.put(
            f"{target_application}/workflow-package", json={
                "package": empty_settings_package,
                "reviewed": True, "credential_bindings": {},
            }, headers={**headers, "If-Match": '"4"', "Idempotency-Key": str(uuid4())},
        )
        assert cleared.status_code == 200, cleared.text
        assert "chatflow_features" not in catalog_client.get(
            target_application, headers=headers,
        ).json()["definition"]
        result = catalog_client.post(copy_path, json={
            "name": "SIMULATED Chatflow 独立副本", "application_id": str(uuid4()),
            "package": feature_package, "reviewed": True, "credential_bindings": {},
        }, headers={**headers, "If-Match": '"6"', "Idempotency-Key": str(uuid4())})
        assert result.status_code == 201, result.text
        assert result.json()["definition"]["chatflow_features"] == features

        trigger_drafts = [
            {"name": "门店经营日报", "kind": "SCHEDULE", "enabled": True,
             "cron": "0 9 * * 1-5", "timezone": "Asia/Shanghai"},
            {"name": "审批回执", "kind": "WEBHOOK", "enabled": True,
             "path": "/hooks/approval", "credential_variable": variable["name"]},
            {"name": "资料更新", "kind": "PLUGIN", "enabled": False,
             "plugin": "飞书", "event": "资料更新", "credential_variable": variable["name"]},
        ]
        current = catalog_client.get(application_path, headers=headers).json()["definition"]
        trigger_headers = {**headers, "If-Match": '"6"', "Idempotency-Key": str(uuid4())}
        invalid = catalog_client.patch(application_path, json={"definition": {
            **current, "workflow_triggers": [{**trigger_drafts[0], "cron": "99 9 * * 1-5"}],
        }}, headers=trigger_headers)
        assert invalid.status_code == 422, invalid.text
        assert invalid.json()["code"] == "CATALOG_TRIGGER_CRON_INVALID"
        unknown_zone = {**trigger_drafts[0], "timezone": "Region/Unknown"}
        invalid_zone = catalog_client.patch(application_path, json={"definition": {
            **current, "workflow_triggers": [unknown_zone],
        }}, headers=trigger_headers)
        assert invalid_zone.status_code == 422, invalid_zone.text
        assert invalid_zone.json()["code"] == "CATALOG_TRIGGER_TIMEZONE_INVALID"
        undeclared = {**trigger_drafts[1], "credential_variable": "missing"}
        unknown_secret = catalog_client.patch(application_path, json={"definition": {
            **current, "workflow_triggers": [undeclared],
        }}, headers=trigger_headers)
        assert unknown_secret.status_code == 422, unknown_secret.text
        assert unknown_secret.json()["code"] == "CATALOG_TRIGGER_CREDENTIAL_UNAVAILABLE"
        duplicate_path = {**trigger_drafts[1], "name": "重复触发路径"}
        duplicate_triggers = catalog_client.patch(application_path, json={"definition": {
            **current, "workflow_triggers": [trigger_drafts[1], duplicate_path],
        }}, headers=trigger_headers)
        assert duplicate_triggers.status_code == 422, duplicate_triggers.text
        assert duplicate_triggers.json()["code"] == "CATALOG_TRIGGER_DUPLICATE"
        saved_triggers = catalog_client.patch(application_path, json={"definition": {
            **current, "workflow_triggers": trigger_drafts,
        }}, headers=trigger_headers)
        assert saved_triggers.status_code == 200, saved_triggers.text
        assert saved_triggers.headers["ETag"] == '"7"'
        assert saved_triggers.json()["definition"]["workflow_triggers"] == trigger_drafts
        assert saved_triggers.json()["definition"]["configuration_revision_id"] != (
            current["configuration_revision_id"]
        )
        historical = catalog_client.get(package_path, params={"revision": 6}, headers=headers)
        assert historical.json()["workflow"]["triggers"] == []
        trigger_export = catalog_client.get(package_path, headers=headers)
        assert trigger_export.status_code == 200, trigger_export.text
        assert trigger_export.json()["workflow"]["triggers"] == trigger_drafts
        assert credential not in trigger_export.text
        assert trigger_export.json()["workflow"]["environment_variables"] == [variable]
        attempted_remove = catalog_client.put(path, json={
            **trigger_export.json()["workflow"]["graph"], "mode": "Chatflow", "variables": [],
        }, headers={**headers, "If-Match": '"7"', "Idempotency-Key": str(uuid4())})
        assert attempted_remove.status_code == 422, attempted_remove.text
        assert attempted_remove.json()["code"] == "CATALOG_TRIGGER_CREDENTIAL_UNAVAILABLE"
        assert catalog_client.get(package_path, headers=headers).json() == trigger_export.json()
        reimported = catalog_client.put(package_path, json={
            **binding, "package": trigger_export.json(),
        }, headers={**headers, "If-Match": '"7"', "Idempotency-Key": str(uuid4())})
        assert reimported.status_code == 200, reimported.text
        assert catalog_client.get(package_path, headers=headers).json() == trigger_export.json()
        portable = {
            **feature_package,
            "workflow": {**feature_package["workflow"], "triggers": trigger_drafts[:1]},
        }
        imported = catalog_client.put(f"{target_application}/workflow-package", json={
            "package": portable, "reviewed": True, "credential_bindings": {},
        }, headers={**headers, "If-Match": '"5"', "Idempotency-Key": str(uuid4())})
        assert imported.status_code == 200, imported.text
        assert catalog_client.get(target_application, headers=headers).json()[
            "definition"
        ]["workflow_triggers"] == trigger_drafts[:1]
        import_copy = catalog_client.post(copy_path, json={
            "name": "SIMULATED 定时任务副本", "application_id": str(uuid4()),
            "package": portable, "reviewed": True, "credential_bindings": {},
        }, headers={**headers, "If-Match": '"8"', "Idempotency-Key": str(uuid4())})
        assert import_copy.status_code == 201, import_copy.text
        assert import_copy.json()["definition"]["workflow_triggers"] == trigger_drafts[:1]
        environment.store.put_identity(employee.model_copy(update={
            "policy_version": str(int(employee.policy_version) + 1),
            "grants": tuple(grant for grant in employee.grants if (
                grant.resource_id, grant.action,
            ) != (app_id, "application.read")),
        }))
        assert catalog_client.get(package_path, headers=headers).status_code == 403
        replay_after_revoke = catalog_client.post(copy_path, json=copy_body, headers=copy_headers)
        assert replay_after_revoke.status_code == 403
    finally:
        engine.dispose()


def test_application_drafts_pin_workflow_asset_revisions(
    environment: IdentityEnvironment, catalog_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = extend_grants(environment.identity, *(
        (organization, action) for action in (
            "project.create", "application.create", "asset_content.create", "asset_revision.create",
        )
    ))
    environment.store.put_identity(employee)
    headers = {"Authorization": "Bearer " + environment.token()}

    def create(path: str, data: dict[str, object]) -> dict[str, object]:
        response = catalog_client.post(
            "/api/v1/" + path, json=data, headers={**headers, "Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 201, response.text
        return response.json()

    project = create("projects", project_input(environment, "SIMULATED 工作流项目"))
    project_id = UUID(str(project["project_id"]))
    employee = extend_grants(employee, (project_id, "project.read"))
    environment.store.put_identity(employee)
    definition = {
        "kind": "Workflow", "purpose": "SIMULATED-FR11", "configuration_revision_id": str(uuid4()),
        "input_schema_ref": str(uuid4()), "output_schema_ref": str(uuid4()),
        "dependency_versions": [{"resource_id": str(uuid4()), "version": "1"}],
        "required_permissions": [], "budget_scope_id": str(uuid4()),
        "processing_region": "SIMULATED-ENV01", "service_objective_ref": str(uuid4()),
        "channel_config_refs": [], "sdk_compatibility_ref": str(uuid4()),
    }
    application = create("applications", {
        "project_id": str(project_id), "name": "SIMULATED 门店工作流",
        "owner_id": project["owner_id"], "definition": definition,
    })
    application_id = UUID(str(application["application_id"]))
    employee = extend_grants(
        employee, (application_id, "application.read"),
        (application_id, "application.update_draft"),
    )
    environment.store.put_identity(employee)
    application_url = f"/api/v1/applications/{application_id}"
    legacy_system = {
        "name": "user_id", "scope": "SYSTEM", "type": "string", "required": True,
        "purpose": "旧版发起人变量",
    }

    def register_graph(notes: list[str], asset_id: str | None = None) -> dict[str, object]:
        nonlocal employee
        source = create("asset-contents", {
            "kind": "WORKFLOW", "schema_version": "1.0.0",
            "content": {"nodes": [], "edges": [], "notes": notes, "variables": [legacy_system]},
        })
        content_id = UUID(str(source["content_id"]))
        employee = extend_grants(employee, (content_id, "asset_content.read"))
        environment.store.put_identity(employee)
        return create("asset-revisions", {
            "asset_id": asset_id, "revision": "1" if asset_id is None else "2",
            "kind": "WORKFLOW", "schema_version": "1.0.0", "content_ref": str(content_id),
        })

    first = register_graph(["接入门店岗位"])
    first_ref = UUID(str(first["asset_revision_id"]))
    first_edit = {**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'}
    first_body = {"definition": {**definition, "workflow_revision_ref": str(first_ref)}}
    ungranted = catalog_client.patch(application_url, json=first_body, headers=first_edit)
    assert ungranted.status_code == 403, ungranted.text
    employee = extend_grants(
        employee, (first_ref, "asset_revision.read"),
        (UUID(str(first["asset_id"])), "asset_revision.create"),
    )
    environment.store.put_identity(employee)
    saved = catalog_client.patch(application_url, json=first_body, headers=first_edit)
    assert saved.status_code == 200, saved.text
    assert saved.json()["definition"]["workflow_revision_ref"] == str(first_ref)
    assert saved.json()["release_pointer"] is None
    replay = catalog_client.patch(application_url, json=first_body, headers=first_edit)
    assert replay.json() == saved.json()

    second = register_graph(["接入区域岗位"], str(first["asset_id"]))
    second_ref = UUID(str(second["asset_revision_id"]))
    employee = extend_grants(employee, (second_ref, "asset_revision.read"))
    environment.store.put_identity(employee)
    second_edit = {**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"2"'}
    incompatible = catalog_client.patch(
        application_url, headers=second_edit,
        json={"definition": {
            **definition, "kind": "Prompt", "workflow_revision_ref": str(second_ref),
        }},
    )
    assert incompatible.status_code == 422, incompatible.text
    assert incompatible.json()["code"] == "CATALOG_WORKFLOW_KIND_REQUIRED"
    next_draft = catalog_client.patch(
        application_url, headers=second_edit,
        json={"definition": {**definition, "workflow_revision_ref": str(second_ref)}},
    )
    assert next_draft.status_code == 200, next_draft.text
    assert next_draft.json()["definition"]["workflow_revision_ref"] == str(second_ref)
    assert next_draft.json()["configuration_checksum"] != saved.json()["configuration_checksum"]
    assert catalog_client.get(application_url, headers=headers).json() == next_draft.json()
    history = catalog_client.get(application_url, params={"revision": 2}, headers=headers)
    assert history.json() == saved.json()
    metadata = catalog_client.get(f"/api/v1/asset-revisions/{first_ref}", headers=headers)
    assert metadata.status_code == 200, metadata.text
    assert metadata.json()["content_ref"] == first["content_ref"]
    workflow_url = application_url + "/workflow"
    previous = catalog_client.get(workflow_url, headers=headers)
    assert previous.status_code == 200, previous.text
    assert previous.json()["workflow"]["variables"] == [legacy_system]
    updated = catalog_client.put(
        workflow_url, json=previous.json()["workflow"],
        headers={**headers, "If-Match": '"3"', "Idempotency-Key": str(uuid4())},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["workflow"]["variables"] == []
    assert updated.json()["system_variables"] == previous.json()["system_variables"]
    pinned = catalog_client.get(workflow_url, params={"revision": 3}, headers=headers)
    assert pinned.status_code == 200 and pinned.json() == previous.json(), pinned.text


def test_create_draft_project_through_developer_api(
    environment: IdentityEnvironment, catalog_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = extend_grants(
        environment.identity, (organization, "project.create"), (organization, "project.read"),
        (organization, "application.create"), (organization, "application.read"),
    )
    environment.store.put_identity(employee)
    headers = {"Authorization": "Bearer " + environment.token()}
    creation = {**headers, "Idempotency-Key": str(uuid4())}
    body = project_input(environment, "SIMULATED 门店分析")
    created = catalog_client.post("/api/v1/projects", json=body, headers=creation)
    assert created.status_code == 201, created.text
    assert created.headers["ETag"] == '"1"'
    project = created.json()
    project_id = UUID(project["project_id"])
    project_url = f"/api/v1/projects/{project_id}"
    assert catalog_client.get(project_url, headers=headers).status_code == 403
    assert catalog_client.get("/api/v1/projects", headers=headers).json()["items"] == []
    employee = extend_grants(
        employee, (project_id, "project.read"), (project_id, "project.update_draft"),
    )
    environment.store.put_identity(employee)

    unversioned = catalog_client.patch(project_url, json={"name": "缺少版本"}, headers=creation)
    assert unversioned.status_code == 428
    change = {**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'}
    with ThreadPoolExecutor(max_workers=2) as requests:
        responses = [
            requests.submit(catalog_client.patch, project_url, json={"name": name}, headers={
                **change, "Idempotency-Key": str(uuid4()),
            })
            for name in ("SIMULATED 门店经营", "SIMULATED 门店业务")
        ]
        current, rejected = sorted(
            (result.result() for result in responses), key=lambda response: response.status_code,
        )
    assert current.status_code == 200, current.text
    assert rejected.status_code == 409, rejected.text
    assert current.headers["ETag"] == '"2"'
    assert catalog_client.get(project_url, headers=headers).json() == current.json()
    historical = catalog_client.get(project_url, headers=headers, params={"revision": 1})
    assert historical.json() == project
    assert historical.headers["ETag"] == '"1"'
    replay = catalog_client.post("/api/v1/projects", json=body, headers=creation)
    assert replay.json() == project
    conflicting = catalog_client.post(
        "/api/v1/projects", json={**body, "name": "其他"}, headers=creation,
    )
    assert conflicting.status_code == 409, conflicting.text

    definition = {
        "kind": "Workflow", "purpose": "SIMULATED-FR11", "configuration_revision_id": str(uuid4()),
        "input_schema_ref": str(uuid4()), "output_schema_ref": str(uuid4()),
        "dependency_versions": [{"resource_id": str(uuid4()), "version": "1"}],
        "required_permissions": [], "budget_scope_id": str(uuid4()),
        "processing_region": "SIMULATED-ENV01", "service_objective_ref": str(uuid4()),
        "channel_config_refs": [], "sdk_compatibility_ref": str(uuid4()),
    }
    app_body = {
        "project_id": str(project_id), "name": "SIMULATED 经营日报应用",
        "owner_id": project["owner_id"], "definition": definition,
    }
    app_created = catalog_client.post("/api/v1/applications", json=app_body, headers=creation)
    assert app_created.status_code == 201, app_created.text
    application = app_created.json()
    assert application["project_id"] == str(project_id)
    assert application["status"] == "Draft" and application["release_pointer"] is None
    app_id = UUID(application["application_id"])
    app_url = f"/api/v1/applications/{app_id}"
    employee = extend_grants(
        employee, (app_id, "application.read"), (app_id, "application.update_draft"),
    )
    environment.store.put_identity(employee)
    updated = catalog_client.patch(app_url, json={"name": "SIMULATED 日报"}, headers=change)
    assert updated.status_code == 200, updated.text
    assert updated.json()["release_pointer"] is None
    channel = str(uuid4())
    malformed = catalog_client.patch(app_url, json={
        "definition": {**definition, "channel_config_refs": [channel, channel]},
    }, headers={**headers, "If-Match": '"2"', "Idempotency-Key": str(uuid4())})
    assert malformed.status_code == 422, malformed.text
    assert malformed.json()["code"] == "INVALID_CATALOG_DEFINITION"
    assert catalog_client.get(app_url, headers=headers).json() == updated.json()
    projects = catalog_client.get("/api/v1/projects", headers=headers, params={
        "application_kind": "Workflow", "status": "Draft", "search": "门店",
    })
    assert projects.status_code == 200, projects.text
    assert projects.json()["items"] == [current.json()]
    applications = catalog_client.get("/api/v1/applications", headers=headers, params={
        "project_id": str(project_id), "kind": "Workflow",
    })
    assert applications.status_code == 200, applications.text
    assert applications.json()["items"] == [updated.json()]

    submit_body = {
        "revision": "2", "reason": "提交当前应用修订审核", "evaluation_ref": None,
        "dependency_versions": definition["dependency_versions"],
    }
    submission = {**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"2"'}
    denied = catalog_client.post(f"{app_url}/submit", json=submit_body, headers=submission)
    assert denied.status_code == 403, denied.text
    employee = extend_grants(employee, (app_id, "application.submit"))
    environment.store.put_identity(employee)
    unversioned_submit = catalog_client.post(f"{app_url}/submit", json=submit_body, headers={
        **headers, "Idempotency-Key": str(uuid4()),
    })
    assert unversioned_submit.status_code == 428, unversioned_submit.text
    stale = catalog_client.post(f"{app_url}/submit", json={**submit_body, "revision": "1"},
                                headers=submission)
    assert stale.status_code == 409, stale.text
    changed = catalog_client.post(f"{app_url}/submit", json={
        **submit_body, "dependency_versions": [],
    }, headers=submission)
    assert changed.status_code == 409, changed.text
    evaluated = catalog_client.post(f"{app_url}/submit", json={
        **submit_body, "evaluation_ref": str(uuid4()),
    }, headers=submission)
    assert evaluated.status_code == 409, evaluated.text
    assert catalog_client.get(app_url, headers=headers).json() == updated.json()
    with ThreadPoolExecutor(max_workers=2) as requests:
        submissions = [requests.submit(catalog_client.post, f"{app_url}/submit", json=submit_body,
                                       headers=submission) for _ in range(2)]
        receipts = [item.result() for item in submissions]
    for receipt in receipts:
        assert receipt.status_code == 202, receipt.text
        assert receipt.headers["ETag"] == '"2"'
    pending = receipts[0].json()
    assert receipts[1].json() == pending
    assert pending["status"] == "ReviewPending" and pending["review_state"] == "PendingReview"
    assert pending["definition"] == updated.json()["definition"]
    assert pending["release_pointer"] is None
    assert catalog_client.get(app_url, headers=headers).json() == pending
    assert catalog_client.get("/api/v1/applications", headers=headers, params={
        "status": "ReviewPending",
    }).json()["items"] == [pending]
    assert catalog_client.get("/api/v1/applications", headers=headers, params={
        "status": "Draft",
    }).json()["items"] == []
    conflict = catalog_client.post(f"{app_url}/submit", json={
        **submit_body, "reason": "修改原请求",
    }, headers=submission)
    assert conflict.status_code == 409, conflict.text
    duplicate = catalog_client.post(f"{app_url}/submit", json=submit_body, headers={
        **submission, "Idempotency-Key": str(uuid4()),
    })
    assert duplicate.status_code == 409, duplicate.text
    next_draft = catalog_client.patch(app_url, json={"name": "SIMULATED 日报修订"}, headers={
        **headers, "If-Match": '"2"', "Idempotency-Key": str(uuid4()),
    })
    assert next_draft.status_code == 200 and next_draft.json()["status"] == "Draft", next_draft.text
    assert catalog_client.get(app_url, params={"revision": "2"}, headers=headers).json() == pending
    replay = catalog_client.post(f"{app_url}/submit", json=submit_body, headers=submission)
    assert replay.status_code == 202 and replay.json() == pending, replay.text
    newer = {**submit_body, "revision": "3"}
    with ThreadPoolExecutor(max_workers=2) as requests:
        competing = [requests.submit(catalog_client.post, f"{app_url}/submit", json=newer, headers={
            **headers, "If-Match": '"3"', "Idempotency-Key": str(uuid4()),
        }) for _ in range(2)]
        first, second = sorted((item.result() for item in competing),
                               key=lambda receipt: receipt.status_code)
    assert first.status_code == 202, first.text
    assert second.status_code == 409, second.text
    assert first.json()["revision"] == "3" and first.json()["status"] == "ReviewPending"
    assert catalog_client.get(app_url, headers=headers).json() == first.json()

    other = environment.identity.model_copy(update={
        "subject": "simulation-catalog-team-2",
        "principal": employee.principal.model_copy(update={"principal_id": uuid4()}),
        "memberships": (employee.memberships[0].model_copy(update={"membership_id": uuid4()}),),
        "grants": (),
    })
    other = extend_grants(other, (organization, "project.read"), (organization, "application.read"),
                          (app_id, "application.read"))
    environment.store.put_identity(other)
    other_headers = {"Authorization": "Bearer " + environment.token(sub=other.subject)}
    assert catalog_client.get(project_url, headers=other_headers).status_code == 403
    assert catalog_client.get(app_url, headers=other_headers).status_code == 403
    denied = catalog_client.post(f"{app_url}/submit", json=submit_body, headers={
        **other_headers, "Idempotency-Key": str(uuid4()),
    })
    assert denied.status_code == 403, denied.text
    assert catalog_client.get("/api/v1/projects", headers=other_headers).json()["items"] == []
    assert catalog_client.get("/api/v1/applications", headers=other_headers).json()["items"] == []

    revoked = employee.model_copy(update={
        "grants": tuple(item for item in employee.grants if item.action != "application.submit"),
        "policy_version": str(int(employee.policy_version) + 1),
    })
    environment.store.put_identity(revoked)
    over_scope = catalog_client.post(f"{app_url}/submit", json=submit_body, headers=submission)
    assert over_scope.status_code == 403, over_scope.text


def test_application_evaluation_assets_bind_their_project(
    environment: IdentityEnvironment, catalog_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = extend_grants(
        environment.identity, (organization, "project.create"),
        (organization, "asset_content.create"), (organization, "asset_revision.create"),
        (organization, "asset_revision.read"),
    )
    environment.store.put_identity(employee)
    headers = {"Authorization": "Bearer " + environment.token()}

    def write_headers() -> dict[str, str]:
        return {**headers, "Idempotency-Key": str(uuid4())}

    project_response = catalog_client.post("/api/v1/projects", headers=write_headers(),
                                           json=project_input(environment, "SIMULATED 评估项目"))
    assert project_response.status_code == 201, project_response.text
    project_id = UUID(project_response.json()["project_id"])
    other_response = catalog_client.post("/api/v1/projects", headers=write_headers(),
                                         json=project_input(environment, "SIMULATED 其他评估项目"))
    assert other_response.status_code == 201, other_response.text
    other_project_id = UUID(other_response.json()["project_id"])
    dataset = {
        "kind": "EVALUATION_DATASET", "name": "SIMULATED 发布固定样本",
        "project_id": str(project_id), "purpose": "VALIDATION", "passing_threshold": 0.9,
        **{field: str(uuid4()) for field in (
            "source_set_ref", "purpose_approval_ref", "scope_ref", "retention_policy_id",
            "threshold_basis_ref", "source_time_partition_ref", "leakage_check_ref",
        )},
    }
    evaluator = {
        "kind": "EVALUATOR", "name": "SIMULATED 输出评估规则", "project_id": str(project_id),
        "evaluator_kind": "RULE", "rule_version_ref": str(uuid4()), "code_source_ref": None,
        "model_configuration_ref": None, "prompt_version": None,
        "input_schema_ref": "urn:senly:lld:shared:1.0.0#/$defs/RunInput",
        "output_schema_ref": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSampleResult",
        **{field: str(uuid4()) for field in (
            "scope_ref", "budget_scope_id", "service_objective_ref",
        )},
    }
    feedback = {
        "kind": "EVALUATION_FEEDBACK_RULE", "name": "SIMULATED 质量反馈",
        "project_id": str(project_id), "sampling_ratio": 1, "trigger": "ANOMALY_OR_FEEDBACK",
        "enqueue_for_triage": True, "target_dataset_id": None,
        **{field: str(uuid4()) for field in (
            "scope_ref", "purpose_approval_ref", "retention_policy_id",
        )},
    }

    def register(content: dict[str, Any]) -> Response:
        return catalog_client.post("/api/v1/asset-contents", headers=write_headers(), json={
            "kind": content["kind"], "schema_version": "1.0.0", "content": content,
        })

    denied = register(dataset)
    assert denied.status_code == 403, denied.text
    employee = extend_grants(
        employee, (project_id, "project.read"), (other_project_id, "project.read"),
    )
    environment.store.put_identity(employee)
    for body in (dataset, evaluator, feedback):
        content = register(body)
        assert content.status_code == 201, content.text
        content_id = UUID(content.json()["content_id"])
        employee = extend_grants(employee, (content_id, "asset_content.read"))
        environment.store.put_identity(employee)
        revision = catalog_client.post("/api/v1/asset-revisions", headers=write_headers(), json={
            "asset_id": None, "kind": body["kind"], "revision": "1", "schema_version": "1.0.0",
            "content_ref": str(content_id),
        })
        assert revision.status_code == 201, revision.text
        view = revision.json()
        resource = UUID(view["asset_revision_id"])
        employee = extend_grants(employee, (resource, "asset_revision.read"))
        environment.store.put_identity(employee)
        page = catalog_client.get("/api/v1/asset-revisions", headers=headers, params={
            "kind": view["kind"], "project_id": str(project_id),
        })
        assert page.status_code == 200 and page.json()["items"] == [view], page.text

    other_content = register({**feedback, "project_id": str(other_project_id)})
    assert other_content.status_code == 201, other_content.text
    other_content_id = UUID(other_content.json()["content_id"])
    employee = extend_grants(
        employee, (other_content_id, "asset_content.read"),
        (UUID(view["asset_id"]), "asset_revision.create"),
    )
    environment.store.put_identity(employee)
    moved = catalog_client.post("/api/v1/asset-revisions", headers=write_headers(), json={
        "asset_id": view["asset_id"], "kind": feedback["kind"],
        "revision": "2", "schema_version": "1.0.0",
        "content_ref": str(other_content_id),
    })
    assert moved.status_code == 409, moved.text

    revoked = employee.model_copy(update={
        "grants": tuple(item for item in employee.grants if item.resource_id != project_id),
        "policy_version": str(int(employee.policy_version) + 1),
    })
    environment.store.put_identity(revoked)
    denied = catalog_client.get(f"/api/v1/asset-revisions/{resource}", headers=headers)
    assert denied.status_code == 403, denied.text
    denied = catalog_client.get(f'/api/v1/asset-contents/{view["content_ref"]}', headers=headers)
    assert denied.status_code == 403, denied.text


@pytest.mark.parametrize("scenario", [
    "input-schema", "workflow-output", "independent-review", "human-review", "independent-human",
    pytest.param("independent-deployment", marks=pytest.mark.integration),
    pytest.param("independent-provider-continuation", marks=pytest.mark.integration),
])
def test_evaluation_dataset_reads_the_published_fixed_samples_and_current_source(
    environment: IdentityEnvironment, catalog_client: TestClient, scenario: str, tmp_path: Path,
    service_identity: IdentityRecord, provider_deployment: ProviderDeployment | None,
) -> None:
    workflow_rule = scenario != "input-schema"
    independent = scenario.startswith("independent-")
    human_review = scenario in {
        "human-review", "independent-human", "independent-provider-continuation",
    }
    organization = environment.identity.memberships[0].organization_id
    employee = environment.identity
    headers = {"Authorization": "Bearer " + environment.token()}

    def grant(*rights: tuple[UUID, str]) -> None:
        nonlocal employee
        employee = extend_grants(employee, *rights)
        environment.store.put_identity(employee)

    def write_headers(**extra: str) -> dict[str, str]:
        headers["Authorization"] = "Bearer " + environment.token()
        return {**headers, "Idempotency-Key": str(uuid4()), **extra}

    def content(body: dict[str, Any]) -> Response:
        return catalog_client.post("/api/v1/asset-contents", headers=write_headers(), json={
            "kind": body["kind"], "schema_version": "1.0.0", "content": body,
        })

    def revision(body: dict[str, Any]) -> dict[str, Any]:
        original = content(body)
        assert original.status_code == 201, original.text
        content_id = UUID(original.json()["content_id"])
        grant((content_id, "asset_content.read"))
        response = catalog_client.post("/api/v1/asset-revisions", headers=write_headers(), json={
            "asset_id": None, "revision": "1", "kind": body["kind"], "schema_version": "1.0.0",
            "content_ref": str(content_id),
        })
        assert response.status_code == 201, response.text
        result = response.json()
        revision_id = UUID(result["asset_revision_id"])
        grant(*tuple((revision_id, "asset_revision." + action) for action in (
            "read", "validate", "submit", "review", "publish",
        )), (UUID(result["asset_id"]), "asset_revision.read"))
        return result

    grant((organization, "project.create"), (organization, "asset_content.create"),
          (organization, "asset_revision.create"), (organization, "application.create"))
    project = catalog_client.post("/api/v1/projects", headers=write_headers(),
                                  json=project_input(environment, "SIMULATED 固定评估样本"))
    assert project.status_code == 201, project.text
    project_id = UUID(project.json()["project_id"])
    grant((project_id, "project.read"))
    authority = SimulatedSourceAuthority(
        source_id=uuid4(), source_version="SIMULATED-QUALITY-v1", license_ref=uuid4(),
        retention_policy_id=uuid4(), acl_version=1, purpose="SIMULATED-FR11",
        max_bytes=100000, max_pages=10,
    )
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    try:
        policy_id = uuid4()
        register_simulated_source(
            engine, environment_id=employee.environment_id, organization_id=organization,
            principal_id=employee.principal.principal_id, authority=authority,
            policy_id=policy_id, policy_version=1,
        )
        source = {
            "source_ref": str(authority.source_id), "source_version": authority.source_version,
            "license_ref": str(authority.license_ref),
        }
        policy = {
            "project_id": str(project_id),
            "purpose": "INDEPENDENT_ACCEPTANCE" if independent else "VALIDATION",
            "retention_policy_id": str(authority.retention_policy_id),
            **{key: str(uuid4()) for key in (
                "scope_ref", "purpose_approval_ref", "source_time_partition_ref",
                "leakage_check_ref",
            )},
        }
        samples: list[dict[str, Any]] = []
        input_source = {
            "kind": "EVALUATION_SAMPLE_INPUT", "project_id": str(project_id),
            "retention_policy_id": policy["retention_policy_id"], **source,
        }
        reviewer_id = uuid4() if independent else employee.principal.principal_id
        cases = ((True, "核对日报日期"), (True, "拒绝缺少日期"), (False, "核对日报备注"))
        for index, (required, prompt) in enumerate(cases):
            valid_input = independent or index == 0 or (workflow_rule and index == 2)
            date = f"2026-11-{22 + index}" if independent else "2026-11-22"
            body: dict[str, Any] = {
                **input_source,
                "input": {"text": prompt, "resource_ids": [],
                          "variables": {"day": date} if valid_input else {}},
            }
            original = content(body)
            assert original.status_code == 201, original.text
            input_id = UUID(original.json()["content_id"])
            grant((input_id, "asset_content.read"))
            samples.append({
                "environment_id": str(employee.environment_id),
                "organization_id": str(organization),
                "sample_id": str(uuid4()), **source, "input_ref": str(input_id),
                "expected_evidence_ids": [], "expected_business_rule": prompt,
                "actor_scope": policy["scope_ref"], "risk_class": "SIMULATED NORMAL",
                "annotator_id": str(employee.principal.principal_id),
                "reviewer_id": str(reviewer_id),
                "evaluation_version": str(uuid4()),
                "required": required, "source_run_id": None,
            })
        sample_set = {"kind": "EVALUATION_SAMPLE_SET", **policy, "samples": samples}
        duplicate = content({**sample_set, "samples": [samples[0], samples[0]]})
        assert duplicate.status_code == 422, duplicate.text
        wrong_license = content({**sample_set, "samples": [{
            **samples[0], "license_ref": str(uuid4()),
        }]})
        assert wrong_license.status_code == 409, wrong_license.text
        invalid_review = content({**sample_set, "purpose": "INDEPENDENT_ACCEPTANCE", "samples": [
            {**samples[0], "reviewer_id": samples[0]["annotator_id"]},
        ]})
        assert invalid_review.status_code == 422, invalid_review.text
        assert invalid_review.json()["code"] == "QUALITY_SAMPLE_REVIEW_REQUIRED"
        caller_event = content({**input_source, "input": {
            "text": "核对日报", "resource_ids": [], "variables": {},
            "source_event_id": str(uuid4()),
        }})
        assert caller_event.status_code == 422, caller_event.text
        draft_set = revision(sample_set)
        dataset = {
            "kind": "EVALUATION_DATASET", "name": "SIMULATED 日报评估集", **policy,
            "source_set_ref": draft_set["asset_revision_id"], "passing_threshold": 1,
            "threshold_basis_ref": str(uuid4()),
        }
        saved_dataset = revision(dataset)
        dependency = [{"resource_id": draft_set["asset_id"], "version": "1"}]
        dataset_url = f'/api/v1/asset-revisions/{saved_dataset["asset_revision_id"]}'

        def validate(url: str, dependencies: list[dict[str, str]]) -> Response:
            return catalog_client.post(
                f"{url}/validate", headers=write_headers(**{"If-Match": '"1"'}),
                json={"revision": "1", "dependency_versions": dependencies},
            )

        unpublished = validate(dataset_url, dependency)
        assert unpublished.status_code == 409, unpublished.text
        publish_revision(catalog_client, headers, draft_set)
        unpinned = validate(dataset_url, [])
        assert unpinned.status_code == 409, unpinned.text
        other_scope = revision({**dataset, "scope_ref": str(uuid4())})
        other_url = f'/api/v1/asset-revisions/{other_scope["asset_revision_id"]}'
        incompatible = validate(other_url, dependency)
        assert incompatible.status_code == 409, incompatible.text
        assert incompatible.json()["code"] == "QUALITY_SAMPLE_SET_CHANGED"
        published = publish_revision(catalog_client, headers, saved_dataset, dependency)
        newer_content = content({**sample_set, "samples": samples[:1]})
        assert newer_content.status_code == 201, newer_content.text
        newer_id = UUID(newer_content.json()["content_id"])
        sample_asset_id = UUID(draft_set["asset_id"])
        grant((newer_id, "asset_content.read"), (sample_asset_id, "asset_revision.create"))
        newer = catalog_client.post("/api/v1/asset-revisions", headers=write_headers(), json={
            "asset_id": str(sample_asset_id), "revision": "2", "kind": sample_set["kind"],
            "schema_version": "1.0.0", "content_ref": str(newer_id),
        })
        assert newer.status_code == 201, newer.text
        assert newer.json()["revision"] == "2" and newer.json()["status"] == "Draft"
        dataset_read = catalog_client.get(f"{dataset_url}/content", headers=headers)
        assert dataset_read.status_code == 200, dataset_read.text
        assert dataset_read.json()["revision"] == published
        set_url = f'/api/v1/asset-revisions/{draft_set["asset_revision_id"]}/content'
        fixed = catalog_client.get(set_url, headers=headers)
        assert fixed.status_code == 200, fixed.text
        assert fixed.json()["content"]["content"]["samples"] == samples
        rule = revision({
            "kind": "EVALUATION_WORKFLOW_RULE" if workflow_rule else "EVALUATION_SCHEMA_RULE",
            "project_id": str(project_id),
            "expectations": [
                {"sample_id": item["sample_id"], **(
                    {"output": {"day": f"2026-11-{22 + index}" if independent else (
                        "2026-11-22" if index == 0 else "2026-11-21"
                    )}}
                    if workflow_rule else {"valid": index != 1}
                )} for index, item in enumerate(samples)
            ],
        })
        publish_revision(catalog_client, headers, rule)
        method = revision({
            "kind": "EVALUATOR", "name": "SIMULATED 日报字段评估器",
            "project_id": str(project_id), "evaluator_kind": "RULE",
            "rule_version_ref": rule["asset_revision_id"], "code_source_ref": None,
            "model_configuration_ref": None, "prompt_version": None,
            "input_schema_ref": "urn:senly:lld:shared:1.0.0#/$defs/RunInput",
            "output_schema_ref": "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSampleResult",
            "scope_ref": policy["scope_ref"], "budget_scope_id": str(uuid4()),
            "service_objective_ref": str(uuid4()),
        })
        schema = catalog_client.post("/api/v1/asset-contents", headers=write_headers(), json={
            "kind": "APPLICATION_SCHEMA", "schema_version": "1.0.0", "content": {"schema": {
                "type": "object", "required": ["day"], "additionalProperties": False,
                "properties": {"day": {"type": "string", "format": "date"}},
            }},
        })
        assert schema.status_code == 201, schema.text
        schema_ref = UUID(schema.json()["content_id"])
        grant((schema_ref, "asset_content.read"))
        output_ref = uuid4()
        if workflow_rule:
            output_schema = catalog_client.post(
                "/api/v1/asset-contents", headers=write_headers(), json={
                    "kind": "APPLICATION_SCHEMA", "schema_version": "1.0.0", "content": {
                        "schema": {"type": "object", "required": ["day"],
                                   "properties": {"day": {"type": "string"}}},
                    },
                },
            )
            assert output_schema.status_code == 201, output_schema.text
            output_ref = UUID(output_schema.json()["content_id"])
            grant((output_ref, "asset_content.read"))
        configured = catalog_client.post("/api/v1/applications", headers=write_headers(), json={
            "project_id": str(project_id), "name": "SIMULATED 经营日报",
            "owner_id": str(employee.principal.principal_id),
            "definition": {
                "kind": "Workflow", "purpose": authority.purpose,
                "dependency_versions": dependency, "required_permissions": [],
                "channel_config_refs": [], "processing_region": "SIMULATED-ENV01",
                "input_schema_ref": str(schema_ref), "output_schema_ref": str(output_ref),
                **{key: str(uuid4()) for key in (
                    "configuration_revision_id",
                    "budget_scope_id", "service_objective_ref", "sdk_compatibility_ref",
                )},
            },
        })
        assert configured.status_code == 201, configured.text
        app_id = UUID(configured.json()["application_id"])
        grant((app_id, "application.submit"), (app_id, "application.read"),
              (app_id, "application.update_draft"))
        app_url = f"/api/v1/applications/{app_id}"
        unpublished_app = catalog_client.get(app_url, headers=headers, params={"published": True})
        assert unpublished_app.status_code == 404, unpublished_app.text
        candidate_revision = 1
        workflow_graph: dict[str, Any] = {}
        trigger_drafts = [
            {"name": "SIMULATED 日报计划", "kind": "SCHEDULE", "enabled": True,
             "cron": "0 9 * * 1-5", "timezone": "Asia/Shanghai"},
            {"name": "SIMULATED 审批回执", "kind": "WEBHOOK", "enabled": True,
             "path": "/hooks/daily-approval", "credential_variable": "report_credential"},
            {"name": "SIMULATED 资料更新", "kind": "PLUGIN", "enabled": False,
             "plugin": "飞书", "event": "资料更新", "credential_variable": "plugin_credential"},
        ]
        if independent and not human_review:
            trigger_drafts.append({**trigger_drafts[0], "name": "SIMULATED 定时授权复验"})
        if independent and (not human_review or provider_deployment is not None):
            plugin_events = {
                "企业微信": "message", "飞书": "im.message.receive_v1", "GitHub": "push",
            }
            trigger_drafts.extend({
                "name": f"SIMULATED {plugin} 日报", "kind": "PLUGIN", "enabled": True,
                "plugin": plugin, "event": event_name,
                "credential_variable": "plugin_credential",
            } for plugin, event_name in plugin_events.items())
            if provider_deployment is not None:
                trigger_drafts.append({
                    "name": "SIMULATED 企业微信审批完成", "kind": "PLUGIN", "enabled": True,
                    "plugin": "企业微信", "event": "审批完成",
                    "credential_variable": "plugin_credential",
                })
        if workflow_rule:
            workflow_graph = {
                "nodes": [
                    {"id": "start", "kind": "start", "title": "接收日报", "x": 0, "y": 0},
                    {"id": "end", "kind": "end", "title": "交付日报", "x": 200, "y": 0,
                     "configuration": {"输出变量": "day={{start.day}}"}},
                ],
                "edges": [{"id": "link", "source_id": "start", "target_id": "end",
                           "condition": "完成"}],
                "variables": [{"name": "day", "scope": "INPUT", "type": "string",
                               "required": True, "purpose": "原日报日期"}],
            }
            if independent:
                state = cast(FastAPI, catalog_client.app).state
                for name, credentials in (
                    ("report_credential", state.webhook_secrets),
                    ("plugin_credential", state.plugin_secrets),
                ):
                    credential = cast(tuple[SecretVersion, ...], credentials)[0]
                    workflow_graph["variables"].append({
                        "name": name, "scope": "ENVIRONMENT", "type": "secret",
                        "required": False, "purpose": "企业事件签名凭证",
                        "credential_ref": str(credential.credential_ref),
                    })
            if human_review:
                workflow_graph["nodes"].append({
                    "id": "confirm", "kind": "human-input", "title": "确认原日报",
                    "x": 100, "y": 0, "configuration": {
                        "送达方式": "Web 应用", "接收人": str(employee.principal.principal_id),
                        "表单": "确认当前日报", "处理动作": "批准:approve,退回:reject",
                        "等待小时": "1",
                    },
                })
                workflow_graph["edges"] = [
                    {"id": "await", "source_id": "start", "target_id": "confirm",
                     "condition": "完成"},
                    {"id": "decided", "source_id": "confirm", "target_id": "end",
                     "condition": "完成"},
                ]
            saved = catalog_client.put(f"{app_url}/workflow", json=workflow_graph,
                                       headers=write_headers(**{"If-Match": '"1"'}))
            assert saved.status_code == 200, saved.text
            candidate_revision = int(saved.json()["application_revision"])
        if independent:
            current = catalog_client.get(app_url, headers=headers)
            assert current.status_code == 200, current.text
            registered = catalog_client.patch(app_url, json={"definition": {
                **current.json()["definition"], "workflow_triggers": trigger_drafts,
            }}, headers=write_headers(**{"If-Match": f'"{candidate_revision}"'}))
            assert registered.status_code == 200, registered.text
            candidate_revision = int(registered.json()["revision"])
        candidate = catalog_client.post(f"{app_url}/submit", json={
            "revision": str(candidate_revision), "reason": "提交固定版本进入独立评估",
            "evaluation_ref": None, "dependency_versions": dependency,
        }, headers=write_headers(**{"If-Match": f'"{candidate_revision}"'}))
        assert candidate.status_code == 202, candidate.text
        manifest = UUID(candidate.json()["evaluation_manifest_id"])
        request = {"manifest_id": str(manifest), "dataset_version": published["asset_revision_id"],
                   "evaluator_version": method["asset_revision_id"]}
        evaluation_headers = write_headers()
        denied = catalog_client.post(
            "/api/v1/evaluations", json=request, headers=evaluation_headers,
        )
        assert denied.status_code == 403, denied.text
        grant((manifest, "evaluation.run"))
        unready = catalog_client.post(
            "/api/v1/evaluations", json=request, headers=evaluation_headers,
        )
        assert unready.status_code == 409, unready.text
        publish_revision(catalog_client, headers, method)
        with ThreadPoolExecutor(max_workers=2) as pending:
            attempts = [pending.submit(catalog_client.post, "/api/v1/evaluations", json=request,
                                       headers=evaluation_headers) for _ in range(2)]
            receipts = [item.result() for item in attempts]
        for accepted in receipts:
            assert accepted.status_code == 202, accepted.text
        result = receipts[0].json()
        assert receipts[1].json() == result
        evaluation_id = UUID(result["evaluation_id"])
        snapshot_url = f"/api/v1/evaluations/{evaluation_id}/snapshot"
        unreadable = catalog_client.get(snapshot_url, headers=headers)
        assert unreadable.status_code == 403, unreadable.text
        grant((evaluation_id, "evaluation.read_snapshot"))
        snapshot = catalog_client.get(snapshot_url, headers=headers)
        assert snapshot.status_code == 200, snapshot.text
        assert snapshot.json()["original_denominator"] == "3"
        assert snapshot.json()["fixed_sample_set_ref"] == draft_set["asset_revision_id"]
        assert snapshot.json()["manifest_id"] == str(manifest)
        if not independent:
            updated = catalog_client.patch(app_url, json={"name": "SIMULATED 新日报草稿"},
                headers=write_headers(**{"If-Match": f'"{candidate_revision}"'}))
            assert updated.status_code == 200, updated.text
            assert updated.json()["revision"] == str(candidate_revision + 1)
            if workflow_rule:
                original_workflow_ref = updated.json()["definition"]["workflow_revision_ref"]
                workflow_graph["nodes"][1]["configuration"]["输出变量"] = "day=2026-11-23"
                graph_update = catalog_client.put(f"{app_url}/workflow", json=workflow_graph,
                    headers=write_headers(**{"If-Match": f'"{candidate_revision + 1}"'}))
                assert graph_update.status_code == 200, graph_update.text
                assert graph_update.json()["workflow_revision_ref"] != original_workflow_ref
        assert catalog_client.get(snapshot_url, headers=headers).json() == snapshot.json()
        altered = catalog_client.post("/api/v1/evaluations", headers=evaluation_headers, json={
            **request, "evaluator_version": str(uuid4()),
        })
        assert altered.status_code == 409, altered.text

        with engine.connect() as connection:
            row = connection.execute(text("""
                SELECT r.application_id,r.manifest_id,r.status,j.queue,j.status AS job_status,
                       e.fixed_samples,e.dependency_snapshot
                FROM quality.evaluation e JOIN runtime.run r
                    USING(environment_id,organization_id,run_id,manifest_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
                  AND e.evaluation_id=:evaluation_id AND e.run_id=:run_id
            """), {"environment_id": employee.environment_id, "organization_id": organization,
                   "evaluation_id": evaluation_id, "run_id": UUID(result["run_id"])}).one()
        assert (row.application_id, row.manifest_id, row.status) == (app_id, manifest, "Running")
        assert (row.queue, row.job_status) == ("quality-evaluation", "Ready")
        assert row.fixed_samples == samples
        assert row.dependency_snapshot["revision"] == str(candidate_revision)
        grant((evaluation_id, "evaluation.execute"), (evaluation_id, "evaluation.read"),
              (evaluation_id, "evaluation.read_samples"))
        if workflow_rule:
            grant((UUID(result["run_id"]), "run.read"))
        eval_url = f"/api/v1/evaluations/{evaluation_id}"
        pending_view = catalog_client.get(eval_url, headers=headers)
        assert pending_view.status_code == 200, pending_view.text
        assert pending_view.json()["verdict"] == "NOT_RUN"
        assert pending_view.json()["summary"]["not_run_count"] == "3"
        page = catalog_client.get(f"{eval_url}/samples", headers=headers, params={"limit": 1})
        assert page.status_code == 200, page.text
        first_page = page.json()
        assert first_page["items"][0]["state"] == "NOT_RUN"
        assert first_page["items"][0]["score"] is None
        assert first_page["next_cursor"] is not None

        def decide_samples(dispatch: Callable[[], bool]) -> None:
            nonlocal first_page
            pending = catalog_client.get(eval_url, headers=headers)
            assert pending.status_code == 200, pending.text
            assert pending.json()["state"] == "Running"
            assert pending.json()["result_snapshot_ref"] is None
            with engine.connect() as connection:
                children = connection.execute(text("""
                    SELECT run_id,admission->'evaluation_sample'->>'sample_id' AS sample_id,status
                    FROM runtime.run WHERE environment_id=:environment_id
                      AND organization_id=:organization_id AND parent_run_id=:parent
                """), {"environment_id": employee.environment_id,
                       "organization_id": organization, "parent": UUID(result["run_id"])}).all()
            assert len(children) == len(samples)
            by_sample = {child.sample_id: child for child in children}
            pending_decisions = [
                (by_sample[sample["sample_id"]],
                 "APPROVE" if independent or index == 0 else "REJECT")
                for index, sample in enumerate(samples) if independent or index != 1
            ]
            if not independent:
                assert by_sample[samples[1]["sample_id"]].status == "Failed"
            assert all(child.status == "WaitingHuman" for child, _ in pending_decisions)
            grant(*((child.run_id, "run.read") for child, _ in pending_decisions))
            inbox = catalog_client.get(
                "/api/v1/waits", headers=headers, params={"status": "Pending"},
            )
            assert inbox.status_code == 200, inbox.text
            waits = {item["run_id"]: item for item in inbox.json()["items"]}
            assert set(waits) == {str(child.run_id) for child, _ in pending_decisions}
            for child, _ in pending_decisions:
                wait = waits[str(child.run_id)]
                route = f'/api/v1/waits/{wait["wait_id"]}/decisions'
                unauthorized = catalog_client.post(route, headers=write_headers(), json={
                    "decision": {"kind": "APPROVE"}, "parameter_hash": wait["parameter_hash"],
                    "expected_version": wait["version"], "evidence_refs": [],
                })
                assert unauthorized.status_code == 403, unauthorized.text
                grant((UUID(wait["wait_id"]), "wait.decide"))
            previous_grant = catalog_client.get(f"{eval_url}/samples", headers=headers, params={
                "cursor": first_page["next_cursor"],
            })
            assert previous_grant.status_code == 403, previous_grant.text
            refreshed = catalog_client.get(f"{eval_url}/samples", headers=headers, params={
                "limit": 1,
            })
            assert refreshed.status_code == 200, refreshed.text
            first_page = refreshed.json()
            for index, (child, decision) in enumerate(pending_decisions):
                run_id = child.run_id
                wait = waits[str(run_id)]
                route = f'/api/v1/waits/{wait["wait_id"]}/decisions'
                body = {"decision": {"kind": decision}, "parameter_hash": wait["parameter_hash"],
                        "expected_version": wait["version"], "evidence_refs": []}
                decision_headers = write_headers()
                if index == 0:
                    source_status = text("""
                        UPDATE content.source_current SET active=:active,revision=revision+1
                        WHERE environment_id=:environment_id AND organization_id=:organization_id
                          AND source_id=:source
                    """)
                    source_scope = {"environment_id": employee.environment_id,
                                    "organization_id": organization,
                                    "source": authority.source_id}
                    with engine.begin() as connection:
                        connection.execute(source_status, {**source_scope, "active": False})
                    denied = catalog_client.post(route, headers=decision_headers, json=body)
                    assert denied.status_code == 403, denied.text
                    assert denied.json()["code"] == "QUALITY_SAMPLE_SOURCE_DENIED", denied.text
                    with engine.begin() as connection:
                        connection.execute(source_status, {**source_scope, "active": True})
                saved = catalog_client.post(route, headers=decision_headers, json=body)
                assert saved.status_code == 201, saved.text
                repeated = catalog_client.post(route, headers=decision_headers, json=body)
                assert repeated.status_code == 201, repeated.text
                assert repeated.json() == saved.json()
                same_run = catalog_client.get(f"/api/v1/runs/{run_id}", headers=headers)
                assert same_run.status_code == 200, same_run.text
                assert same_run.json()["execution_state"] == (
                    "Succeeded" if decision == "APPROVE" else "Rejected"
                )
                assert dispatch() == (index == len(pending_decisions) - 1)

        _execute_quality_worker(
            catalog_client, environment, employee, evaluation_id, engine, authority, policy_id,
            after_claim=decide_samples if human_review else None,
        )
        headers["Authorization"] = "Bearer " + environment.token()
        view = catalog_client.get(eval_url, headers=headers)
        assert view.status_code == 200, view.text
        if independent:
            assert view.json()["state"] == "Completed" and view.json()["verdict"] == "Passed"
            assert view.json()["summary"]["passed_count"] == "3"
            pending = catalog_client.post("/api/v1/evaluations", json=request,
                                           headers=write_headers())
            assert pending.status_code == 202, pending.text
            pending_id = UUID(pending.json()["evaluation_id"])
            grant((app_id, "application.review"), (app_id, "application.publish"),
                  (app_id, "application.run"),
                  (pending_id, "evaluation.read"))
            browser = human_review and os.environ.get("SENLY_PUBLISHED_AGENT_BROWSER") == "1"
            if browser:
                grant((organization, "application.read"), (app_id, "run.read"),
                      (app_id, "wait.decide"), (app_id, "result.read"), (app_id, "run.cancel"),
                      (app_id, "application.debug"))
            _approve_application_evaluation(
                catalog_client, environment, employee, reviewer_id, app_id, candidate_revision,
                evaluation_id, UUID(view.json()["result_snapshot_ref"]), pending_id,
                engine, authority, policy_id, human_review=human_review,
                trigger_drafts=trigger_drafts, scheduler_identity=service_identity,
                test_directory=tmp_path,
                browser_directory=tmp_path if browser else None,
                provider_deployment=provider_deployment,
            )
            return
        assert view.json()["state"] == "Completed" and view.json()["verdict"] == "Failed"
        assert view.json()["summary"]["passed_count"] == ("1" if workflow_rule else "2")
        assert view.json()["summary"]["failed_count"] == ("2" if workflow_rule else "1")
        assert view.json()["summary"]["all_required_passed"] is not workflow_rule
        assert view.json()["run_id"] == result["run_id"]
        previous = catalog_client.get(f"{eval_url}/samples", headers=headers, params={
            "cursor": first_page["next_cursor"],
        })
        assert previous.status_code == 200, previous.text
        assert previous.json()["result_snapshot_ref"] == first_page["result_snapshot_ref"]
        assert [item["state"] for item in previous.json()["items"]] == ["NOT_RUN", "NOT_RUN"]
        failures = catalog_client.get(f"{eval_url}/samples", headers=headers, params={
            "state": "Failed",
        })
        assert failures.status_code == 200, failures.text
        assert failures.json()["original_denominator"] == "3"
        assert failures.json()["result_snapshot_ref"] == view.json()["result_snapshot_ref"]
        assert [item["sample"] for item in failures.json()["items"]] == (
            samples[1:] if workflow_rule else [samples[2]]
        )
        with engine.connect() as connection:
            scored = connection.execute(text("""
                SELECT q.report,q.observations,r.status AS run_status,j.status AS job_status
                FROM quality.evaluation_result q JOIN quality.evaluation e
                    USING(environment_id,organization_id,evaluation_id)
                JOIN runtime.run r USING(environment_id,organization_id,run_id)
                JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id,job_id)
                WHERE q.environment_id=:environment_id AND q.organization_id=:organization_id
                  AND q.evaluation_id=:evaluation_id
            """), {"environment_id": employee.environment_id, "organization_id": organization,
                   "evaluation_id": evaluation_id}).one()
        assert (scored.run_status, scored.job_status) == ("Succeeded", "Completed")
        items = scored.report["samples"]
        assert [item["sample"] for item in items] == samples
        assert [item["state"] for item in items] == [
            "Passed", "Failed" if workflow_rule else "Passed", "Failed",
        ]
        observed = [scored.observations[item["actual_result_ref"]] for item in items]
        if workflow_rule:
            assert [item["run_state"] for item in observed] == [
                "Succeeded", "Failed", "Rejected" if human_review else "Succeeded",
            ]
            with engine.connect() as connection:
                child_runs = connection.execute(text("""
                    SELECT run_id,status,manifest_id FROM runtime.run
                    WHERE environment_id=:environment AND organization_id=:organization
                      AND parent_run_id=:parent
                """), {"environment": employee.environment_id, "organization": organization,
                       "parent": UUID(result["run_id"])}).all()
            actual_runs = {(str(row.run_id), row.status, row.manifest_id) for row in child_runs}
            assert actual_runs == {
                (item["case_run_id"], item["run_state"], manifest) for item in observed
            }
            if human_review:
                assert items[2]["response_kind"] == "REFUSAL"
                assert observed[2]["output_sha256"] is None
            else:
                assert observed[0]["output_sha256"] == observed[2]["output_sha256"]
            assert observed[0]["expected_sha256"] != observed[2]["expected_sha256"]
        else:
            assert [item["actual_valid"] for item in observed] == [True, False, False]
            assert observed[1]["issues"] == [{"path": [], "keyword": "required"}]
        employee = employee.model_copy(update={
            "policy_version": str(int(employee.policy_version) + 1),
            "grants": tuple(item for item in employee.grants if item.resource_id != schema_ref),
        })
        environment.store.put_identity(employee)
        for path in (eval_url, f"{eval_url}/samples"):
            denied = catalog_client.get(path, headers=headers)
            assert denied.status_code == 403, denied.text
        grant((schema_ref, "asset_content.read"))
        with engine.begin() as connection:
            connection.execute(text("""
                UPDATE content.source_license SET revoked_at=statement_timestamp()
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND license_ref=:license_ref
            """), {"environment_id": employee.environment_id, "organization_id": organization,
                   "license_ref": authority.license_ref})
        denied = catalog_client.get(f"{dataset_url}/content", headers=headers)
        assert denied.status_code == 403, denied.text
        denied = catalog_client.get(snapshot_url, headers=headers)
        assert denied.status_code == 403, denied.text
        denied = catalog_client.get(eval_url, headers=headers)
        assert denied.status_code == 403, denied.text
        denied = catalog_client.get(f"{eval_url}/samples", headers=headers)
        assert denied.status_code == 403, denied.text
        historical = catalog_client.get(dataset_url, headers=headers)
        assert historical.status_code == 200 and historical.json() == published, historical.text
    finally:
        engine.dispose()


def _approve_application_evaluation(
    client: TestClient, environment: IdentityEnvironment, employee: IdentityRecord,
    reviewer_id: UUID, application_id: UUID, revision: int, evaluation_id: UUID,
    result_ref: UUID, pending_id: UUID, engine: Engine, source: SimulatedSourceAuthority,
    policy_id: UUID, *, human_review: bool, browser_directory: Path | None,
    trigger_drafts: list[dict[str, Any]], scheduler_identity: IdentityRecord, test_directory: Path,
    provider_deployment: ProviderDeployment | None,
) -> None:
    organization = employee.memberships[0].organization_id
    reviewer = employee.model_copy(update={
        "subject": "SIMULATED-independent-application-reviewer",
        "principal": PrincipalView(principal_id=reviewer_id, kind=Kind.EMPLOYEE,
                                   display_name="SIMULATED独立发布审核员", status="Active"),
        "memberships": tuple(item.model_copy(update={"membership_id": uuid4()})
                             for item in employee.memberships),
        "grants": tuple(item.model_copy(update={"grant_id": uuid4()}) for item in employee.grants
                        if item.action in {"project.read", "application.read", "evaluation.read",
                                           "asset_revision.read", "asset_content.read"}),
    })
    environment.store.put_identity(reviewer)
    register_simulated_source(
        engine, environment_id=employee.environment_id, organization_id=organization,
        principal_id=reviewer_id, authority=source, policy_id=policy_id, policy_version=1,
    )
    route = f"/api/v1/applications/{application_id}"
    reviewer_headers = {"Authorization": "Bearer " + environment.token(sub=reviewer.subject),
                        "If-Match": f'"{revision}"', "Idempotency-Key": str(uuid4())}
    body = {"revision": str(revision), "decision": "APPROVE", "reason": "复核日报样本输出",
            "evaluation_ref": str(evaluation_id), "evidence_refs": [str(result_ref)]}
    denied = client.post(f"{route}/review", json=body, headers=reviewer_headers)
    assert denied.status_code == 403, denied.text
    author_headers = {**reviewer_headers, "Authorization": "Bearer " + environment.token()}
    own = client.post(f"{route}/review", json=body, headers=author_headers)
    assert own.status_code == 409, own.text
    assert own.json()["code"] == "CATALOG_REVIEW_NOT_INDEPENDENT"
    reviewer = extend_grants(reviewer, (application_id, "application.review"),
                             (organization, "application.read"))
    environment.store.put_identity(reviewer)
    pending = client.post(f"{route}/review", headers=reviewer_headers,
                          json={**body, "evaluation_ref": str(pending_id)})
    assert pending.status_code == 409, pending.text
    assert pending.json()["code"] == "CATALOG_REVIEW_EVALUATION_PENDING"
    with ThreadPoolExecutor(max_workers=2) as workers:
        attempts = [workers.submit(client.post, f"{route}/review", json=body,
                                   headers=reviewer_headers) for _ in range(2)]
        responses = [attempt.result() for attempt in attempts]
    assert all(response.status_code == 200 for response in responses), responses[0].text
    approved = responses[0].json()
    assert responses[1].json() == approved
    assert approved["review_state"] == "Approved" and approved["status"] == "ReviewPending"
    assert approved["evaluation_ref"] == str(evaluation_id) and approved["release_pointer"] is None
    assert client.get(route, headers=author_headers).json() == approved
    directory = client.get("/api/v1/applications", headers=reviewer_headers,
                           params={"status": "ReviewPending"})
    assert directory.status_code == 200 and directory.json()["items"] == [approved]
    changed = client.post(f"{route}/review", headers=reviewer_headers,
                          json={**body, "decision": "REJECT"})
    assert changed.status_code == 409 and changed.json()["code"] == "IDEMPOTENCY_CONFLICT"
    duplicate = client.post(f"{route}/review", json=body,
                            headers={**reviewer_headers, "Idempotency-Key": str(uuid4())})
    assert duplicate.status_code == 409, duplicate.text
    with engine.connect() as connection:
        archived = connection.execute(text("""
            SELECT review_id,reviewer_id,evaluation_result_ref FROM catalog.application_review
            WHERE environment_id=:environment AND organization_id=:organization
              AND application_id=:application AND revision=:revision
        """), {"environment": employee.environment_id, "organization": organization,
               "application": application_id, "revision": revision}).one()
    assert archived == (UUID(approved["review_ref"]), reviewer_id, result_ref)
    release_body = {
        "application_id": str(application_id), "revision": str(revision),
        "evaluation_id": str(evaluation_id), "review_ref": approved["review_ref"],
        "dependency_versions": approved["definition"]["dependency_versions"],
        "reason": "发布通过独立签核的日报工作流",
    }
    release_headers = {**author_headers, "Idempotency-Key": str(uuid4())}
    wrong_review = client.post(f"{route}/publish", headers=release_headers, json={
        **release_body, "review_ref": str(uuid4()),
    })
    assert wrong_review.status_code == 409, wrong_review.text
    wrong_dependency = client.post(f"{route}/publish", headers=release_headers, json={
        **release_body, "dependency_versions": [
            {**release_body["dependency_versions"][0], "version": "2"},
        ],
    })
    assert wrong_dependency.status_code == 409, wrong_dependency.text
    denied_release = client.post(f"{route}/publish", json=release_body, headers=reviewer_headers)
    assert denied_release.status_code == 403, denied_release.text
    with ThreadPoolExecutor(max_workers=2) as workers:
        publications = list(workers.map(
            lambda _: client.post(f"{route}/publish", json=release_body, headers=release_headers),
            range(2),
        ))
    assert all(response.status_code == 200 for response in publications), publications[0].text
    published = publications[0].json()
    assert publications[1].json() == published
    pointer = published["release_pointer"]
    assert published["status"] == "Published" and pointer["status"] == "ACTIVE"
    assert published["definition"]["workflow_triggers"] == trigger_drafts
    assert client.get(route, headers=author_headers).json() == published
    listed = client.get("/api/v1/applications", headers=reviewer_headers,
                        params={"status": "Published"})
    assert listed.status_code == 200 and listed.json()["items"] == [published]
    with engine.connect() as connection:
        manifest = connection.execute(text("""
            SELECT m.checksum,m.dependency_versions,m.approved_evaluation_id,p.version,m.definition
            FROM catalog.release_manifest m JOIN catalog.release_pointer p
              USING(environment_id,organization_id,application_id,manifest_id)
            WHERE environment_id=:environment AND organization_id=:organization
              AND application_id=:application
        """), {"environment": employee.environment_id, "organization": organization,
               "application": application_id}).one()
    assert manifest.checksum == approved["configuration_checksum"]
    assert manifest.dependency_versions == release_body["dependency_versions"]
    assert manifest.definition["workflow_triggers"] == trigger_drafts
    assert (manifest.approved_evaluation_id, str(manifest.version)) == (
        evaluation_id, pointer["version"],
    )
    updated_triggers = [
        {**trigger_drafts[0], "cron": "15 10 * * 1-5", "enabled": False},
        {**trigger_drafts[1], "path": "/hooks/next-daily-approval"},
        {**trigger_drafts[2], "event": "版本发布", "enabled": True},
    ]
    updated = client.patch(route, json={"name": "SIMULATED 下一版日报", "definition": {
        **published["definition"], "workflow_triggers": updated_triggers,
    }}, headers={**author_headers, "Idempotency-Key": str(uuid4())})
    assert updated.status_code == 200 and updated.json()["review_state"] == "Draft"
    assert updated.json()["release_pointer"] == pointer
    assert updated.json()["definition"]["workflow_triggers"] == updated_triggers
    visible_release = client.get(route, headers=author_headers, params={"published": True})
    assert visible_release.status_code == 200, visible_release.text
    assert visible_release.json() == published
    visible_list = client.get("/api/v1/applications", headers=reviewer_headers,
                              params={"status": "Published"})
    assert visible_list.status_code == 200, visible_list.text
    assert visible_list.json()["items"] == [published]
    inconsistent_revision = client.get(route, headers=author_headers, params={
        "published": True, "revision": revision,
    })
    assert inconsistent_revision.status_code == 422, inconsistent_revision.text
    original = client.get(route, headers=author_headers, params={"revision": revision})
    assert original.status_code == 200 and original.json() == published
    repeated = client.post(f"{route}/review", json=body, headers=reviewer_headers)
    assert repeated.status_code == 200 and repeated.json() == published
    replay = client.post(f"{route}/publish", json=release_body, headers=release_headers)
    assert replay.status_code == 200 and replay.json() == published
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    run_input = {
        "application_id": str(application_id), "manifest_id": pointer["manifest_id"],
        "purpose": "SIMULATED-FR11", "deadline_at": deadline.isoformat(),
        "input": {"text": "生成经营日报", "resource_ids": [],
                  "variables": {"day": "2026-11-24"}},
    }
    launch_headers = {**author_headers, "Idempotency-Key": str(uuid4())}
    unapproved = client.post("/api/v1/runs", headers=launch_headers, json={
        **run_input, "manifest_id": approved["evaluation_manifest_id"],
    })
    assert unapproved.status_code == 403, unapproved.text
    invalid = client.post("/api/v1/runs", headers=launch_headers, json={
        **run_input, "input": {**run_input["input"], "variables": {"day": "Invalid date"}},
    })
    assert invalid.status_code == 422, invalid.text
    with ThreadPoolExecutor(max_workers=2) as workers:
        launches = list(workers.map(
            lambda _: client.post("/api/v1/runs", json=run_input, headers=launch_headers),
            range(2),
        ))
    assert all(response.status_code == 202 for response in launches), launches[0].text
    launched = launches[0].json()
    assert launched["manifest_id"] == pointer["manifest_id"]
    initial_state = "Running" if human_review else "Succeeded"
    assert launched["execution_state"] == initial_state
    assert (launches[1].json()["run_id"], launches[1].json()["execution_state"]) == (
        launched["run_id"], initial_state,
    )
    repeated_run = client.post("/api/v1/runs", json=run_input, headers=launch_headers)
    assert repeated_run.status_code == 202 and repeated_run.json()["run_id"] == launched["run_id"]
    conflict = client.post("/api/v1/runs", headers=launch_headers, json={
        **run_input, "input": {**run_input["input"], "variables": {"day": "2026-11-25"}},
    })
    assert conflict.status_code == 409, conflict.text
    def _refresh_actor_headers() -> None:
        reviewer_headers["Authorization"] = "Bearer " + environment.token(sub=reviewer.subject)
        author_headers["Authorization"] = "Bearer " + environment.token()
        release_headers["Authorization"] = author_headers["Authorization"]

    if human_review:
        _refresh_actor_headers()
        employee = _advance_published_review(
            client, environment, employee, author_headers, application_id, launched,
        )
        rejected = client.post("/api/v1/runs", json=run_input, headers={
            **author_headers, "Idempotency-Key": str(uuid4()),
        })
        assert rejected.status_code == 202, rejected.text
        _refresh_actor_headers()
        employee = _advance_published_review(
            client, environment, employee, author_headers, application_id, rejected.json(),
            decision_kind="REJECT",
        )
    with engine.connect() as connection:
        records = connection.execute(text("""
            SELECT r.run_id,r.status,r.admission,r.manifest_id,p.content,p.result_ref,p.object_id
            FROM runtime.run r JOIN runtime.result p USING(environment_id,organization_id,run_id)
            WHERE r.environment_id=:environment AND r.organization_id=:organization
              AND r.application_id=:application AND r.client_key=:key
              AND p.schema_id='urn:senly:lld:runtime:1.0.0#/$defs/SchemaDebugReport'
              AND p.content->>'passed'='true'
        """), {"environment": employee.environment_id, "organization": organization,
               "application": application_id, "key": launch_headers["Idempotency-Key"]}).one()
        jobs = connection.execute(text("""
            SELECT queue,status,fence FROM runtime.job WHERE run_id=:run
              AND environment_id=:environment AND organization_id=:organization
        """), {"environment": employee.environment_id, "organization": organization,
               "run": records.run_id}).all()
    assert str(records.run_id) == launched["run_id"] and records.status == "Succeeded"
    expected_jobs = [("application-workflow", "Completed", 1)] * 2
    if human_review:
        expected_jobs.append(("application-workflow", "Completed", 2))
    assert sorted(jobs) == expected_jobs
    assert records.content["application_revision"] == str(revision)
    assert records.content["workflow"]["output"] == {"day": "2026-11-24"}
    result_path = f"/api/v1/results/{records.result_ref}"
    _refresh_actor_headers()
    assert client.get(result_path, headers=author_headers).status_code == 403
    environment.store.put_identity(extend_grants(
        employee, (records.run_id, "run.read"), (records.object_id, "result.read"),
    ))
    result = client.get(result_path, headers=author_headers)
    assert result.status_code == 200, result.text
    assert result.json()["content"] == records.content
    legacy_debug = None
    if human_review and provider_deployment is None:
        _refresh_actor_headers()
        legacy_debug = verify_legacy_debug_continuation(
            client, environment, engine, author_headers, application_id, updated.json()["revision"],
        )
    if browser_directory is not None:
        assert legacy_debug is not None
        browser_check_published_agent(
            client, environment, published, browser_directory, legacy_debug,
        )
    if human_review:
        if browser_directory is None and provider_deployment is None:
            current_employee = environment.store.read_identity(employee.issuer, employee.subject)
            assert current_employee is not None
            _refresh_actor_headers()
            employee = verify_published_continuation(
                client, environment, current_employee, author_headers, application_id, run_input,
            )
            _refresh_actor_headers()
            employee = verify_debug_continuation(
                client, environment, employee, author_headers, application_id,
                updated.json()["revision"],
            )
        app = cast(FastAPI, client.app)
        identity = cast(IdentityService, app.state.identity_service)
        source_id = uuid4()
        purpose = published["definition"]["purpose"]
        executor, source_grant = authorize_event_service(
            environment, employee, scheduler_identity, source_id=source_id,
            budget_id=UUID(published["definition"]["budget_scope_id"]), purpose=purpose,
        )
        actor = environment.store.read_identity(employee.issuer, employee.subject)
        assert actor is not None
        available = {(grant.resource_id, grant.action) for grant in actor.grants}
        actions = ("run.read", "result.read", "wait.decide")
        if provider_deployment is not None:
            actions += ("run.cancel",)
        actor = extend_grants(actor, *((application_id, action)
                                       for action in actions
                                       if (application_id, action) not in available))
        environment.store.put_identity(actor)
        origin = str(environment.settings.web_origin).rstrip("/")
        browser_actor = scoped_event_session(client, origin, identity, actor, purpose)
        if provider_deployment is None:
            verify_catalog_event(
                client, environment, engine, executor, published, source_id, browser_actor,
                test_directory, human_review=True,
            )
        else:
            deliveries: list[ProviderDelivery] = []
            for declaration in trigger_drafts:
                if declaration["kind"] == "PLUGIN" and declaration["enabled"]:
                    delivery = verify_catalog_event(
                        client, environment, engine, executor, published, source_id, browser_actor,
                        test_directory, human_review=True,
                        plugin=PluginTriggerDraft.model_validate(declaration), deployment_only=True,
                    )
                    assert delivery is not None
                    deliveries.append(delivery)

            def source_session(allowed: bool) -> dict[str, str]:
                current_actor = environment.store.read_identity(employee.issuer, employee.subject)
                assert current_actor is not None
                other_grants = tuple(item for item in current_actor.grants
                                     if item.grant_id != source_grant.grant_id)
                rights = (*other_grants, source_grant) if allowed else other_grants
                current_actor = current_actor.model_copy(update={
                    "policy_version": str(int(current_actor.policy_version) + 1), "grants": rights,
                })
                environment.store.put_identity(current_actor)
                return scoped_event_session(client, origin, identity, current_actor, purpose)

            provider_deployment.verify_continuations(source_session, deliveries)
    else:
        verify_catalog_schedule(
            client, environment, engine, employee, scheduler_identity, published, test_directory,
            deployment=provider_deployment,
        )
    reviewer_headers["Authorization"] = "Bearer " + environment.token(sub=reviewer.subject)
    release_headers["Authorization"] = "Bearer " + environment.token()
    outdated = client.post(f"{route}/review", json=body,
                           headers={**reviewer_headers, "Idempotency-Key": str(uuid4())})
    assert outdated.status_code == 409
    assert outdated.json()["code"] == "CATALOG_REVIEW_CANDIDATE_CHANGED"
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE content.source_license SET revoked_at=statement_timestamp()
            WHERE environment_id=:environment AND organization_id=:organization
              AND license_ref=:license_ref
        """), {"environment": employee.environment_id, "organization": organization,
               "license_ref": source.license_ref})
    assert client.post(f"{route}/review", json=body, headers=reviewer_headers).status_code == 403
    revoked = client.post(f"{route}/publish", json=release_body, headers=release_headers)
    assert revoked.status_code == 403


def browser_check_published_agent(
    client: TestClient, environment: IdentityEnvironment, published: dict[str, Any],
    directory: Path, legacy_debug: dict[str, str],
) -> None:
    app = cast(FastAPI, client.app)
    origin = environment.settings.web_origin
    if origin.port is None:
        raise ValueError("网页联调需要独立服务端口")
    root = Path(__file__).parents[3]
    app.mount("/", StaticFiles(directory=root / "apps/web/dist/app", html=True))
    create_certificate(directory)
    identity = cast(IdentityService, app.state.identity_service)
    actor = environment.store.read_identity(
        environment.identity.issuer, environment.identity.subject,
    )
    assert actor is not None
    membership = actor.memberships[0]

    def scoped_cookies(employee: IdentityRecord) -> list[dict[str, str | bool]]:
        browser_session = identity.create_browser_session(
            employee.issuer, employee.subject, datetime.now(UTC), None,
        )
        cookies = {"senly_session": browser_session.session_cookie.get_secret_value(),
                   "senly_csrf": browser_session.csrf_cookie.get_secret_value()}
        scope_headers = {"Cookie": "; ".join(f"{name}={value}" for name, value in cookies.items())}
        selected_membership = employee.memberships[0]
        selected = client.post("/api/v1/session/scope", headers={
            **scope_headers, "Origin": str(origin).rstrip("/"),
            "X-CSRF-Token": cookies["senly_csrf"], "Idempotency-Key": str(uuid4()),
        }, json={
            "environment_id": str(selected_membership.environment_id),
            "organization_id": str(selected_membership.organization_id),
            "membership_id": str(selected_membership.membership_id),
            "position_id": str(selected_membership.position_id),
            "purpose": "SIMULATED-FR11", "policy_version": employee.policy_version,
            "expected_scope_version": None,
        })
        assert selected.status_code == 200, selected.text
        return [{"name": name, "value": value, "domain": "localhost",
                 "path": "/", "secure": True, "httpOnly": name == "senly_session"}
                for name, value in cookies.items()]

    outsider = actor.model_copy(update={
        "principal": PrincipalView(principal_id=uuid4(), kind=Kind.EMPLOYEE,
                                   display_name="模拟应用同岗员工", status="Active"),
        "subject": "SIMULATED-published-unassigned", "policy_version": "1",
        "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
        "grants": tuple(grant.model_copy(update={"grant_id": uuid4()}) for grant in actor.grants
                        if str(grant.resource_id) == published["application_id"]),
    })
    environment.store.put_identity(outsider)
    config = directory / "published-agent-browser.json"
    receipt_path = directory / "published-agent-result.json"
    worker_material = capture_environment(environment)
    worker_identity_path = directory / "worker-identity.json"
    write_private(worker_identity_path, worker_material.get_secret_value().encode())
    write_private(config, json.dumps({
        "origin": str(origin), "application_id": published["application_id"],
        "project_id": published["project_id"],
        "name": published["name"], "revision": published["revision"],
        "manifest_id": published["release_pointer"]["manifest_id"],
        "cookies": scoped_cookies(actor), "unassigned_cookies": scoped_cookies(outsider),
        "receipt_path": str(receipt_path),
        "accepted_path": str(directory / "published-agent-accepted.json"),
        "review_ready_path": str(directory / "published-agent-review-ready.json"),
        "continuation_path": str(directory / "published-agent-continuation.json"),
        "debug_continuation_path": str(directory / "debug-continuation.json"),
        "legacy_debug": legacy_debug,
    }).encode())
    server = Server(Config(
        app, host="127.0.0.1", port=origin.port, lifespan="off", access_log=False,
        ssl_keyfile=str(directory / "localhost-key.pem"),
        ssl_certfile=str(directory / "localhost-cert.pem"), log_level="warning",
    ))
    runtime = cast(RunService, app.state.evaluation_test_runtime)
    stop = Event()
    with ThreadPoolExecutor(max_workers=2) as thread:
        serving = thread.submit(server.run)
        executing = thread.submit(
            verify_process_recovery, runtime, membership.environment_id,
            membership.organization_id, directory, stop,
        )
        try:
            until = monotonic() + 15
            while not server.started and not serving.done() and monotonic() < until:
                sleep(0.05)
            assert server.started and not serving.done()
            with (directory / "published-agent-browser.log").open("w", encoding="utf-8") as log:
                with subprocess.Popen(
                    ["node", "--test", "tests/web/published-agent-launch.check.mjs"], cwd=root,
                    env={**os.environ, "SENLY_PUBLISHED_AGENT_CONFIG": str(config)},
                    stdout=log, stderr=subprocess.STDOUT,
                ) as browser:
                    try:
                        until = monotonic() + 285
                        while browser.poll() is None and monotonic() < until:
                            if executing.done():
                                executing.result()
                            sleep(0.1)
                        assert browser.poll() is not None, "网页进程超过联调窗口"
                    finally:
                        if browser.poll() is None:
                            browser.kill()
                            browser.wait(timeout=10)
            assert browser.returncode == 0, (directory / "published-agent-browser.log").read_text()
            receipt = json.loads(receipt_path.read_text())
            recovery = executing.result(timeout=10)
            assert recovery.final_results is not None
            (result_ref,) = recovery.final_results
            assert receipt == {
                "run_id": str(recovery.run_id), "wait_id": str(recovery.wait_id),
                "decision_ref": str(recovery.decision_ref),
                "result_ref": str(result_ref),
            }
            restricted = actor.model_copy(update={
                "policy_version": str(int(actor.policy_version) + 1),
                "grants": tuple(grant for grant in actor.grants if (
                    str(grant.resource_id), grant.action,
                ) != (published["application_id"], "result.read")),
            })
            environment.store.put_identity(restricted)
            current = scoped_cookies(restricted)
            headers = {"Cookie": "; ".join(f'{item["name"]}={item["value"]}' for item in current)}
            run = client.get(f'/api/v1/runs/{receipt["run_id"]}', headers=headers)
            assert run.status_code == 200 and run.json()["execution_state"] == "Succeeded"
            unavailable = client.get(f'/api/v1/results/{receipt["result_ref"]}', headers=headers)
            assert unavailable.status_code == 403, unavailable.text
        finally:
            stop.set()
            server.should_exit = True
            serving.result(timeout=10)
    worker_identity_path.unlink()


def verify_legacy_debug_continuation(
    client: TestClient, environment: IdentityEnvironment, engine: Engine, headers: dict[str, str],
    application_id: UUID, revision: str,
) -> dict[str, str]:
    actor = environment.store.read_identity(
        environment.identity.issuer, environment.identity.subject,
    )
    assert actor is not None
    if not any(grant.resource_id == application_id and grant.action == "application.debug"
               for grant in actor.grants):
        actor = extend_grants(actor, (application_id, "application.debug"))
        environment.store.put_identity(actor)
    history = f"/api/v1/applications/{application_id}/debug-runs"
    response = client.post(history, headers={**headers, "Idempotency-Key": str(uuid4())}, json={
        "application_revision": revision, "scope": "workflow", "scenario": "standard",
        "input": {"day": "2026-11-28"},
        "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    })
    assert response.status_code == 201, response.text
    original = response.json()
    assert original["execution_state"] == "WaitingHuman"
    run_id = UUID(original["run_id"])
    start = next(step for step in original["report"]["workflow"]["steps"]
                 if step["node_id"] == "start")
    assert start["state"] == "Succeeded" and start["result_ref"] is not None
    actor = extend_grants(actor, (run_id, "run.read"), (run_id, "run.cancel"))
    environment.store.put_identity(actor)
    source = f"/api/v1/runs/{run_id}"
    snapshot = client.get(source, headers=headers)
    assert snapshot.status_code == 200, snapshot.text
    cancelled = client.post(f"{source}/cancel", headers={
        **headers, "Idempotency-Key": str(uuid4()),
    }, json={"expected_version": snapshot.json()["version"], "reason": "保留已完成的原步骤"})
    assert cancelled.status_code == 200, cancelled.text
    terminal = cancelled.json()["run"]
    assert terminal["execution_state"] == "Cancelled"
    partition = {"environment": actor.environment_id,
                 "organization": actor.memberships[0].organization_id, "run": run_id}
    with engine.begin() as connection:
        legacy = connection.execute(text("""
            UPDATE runtime.run SET admission=admission #- '{schema_debug,workflow,resume}'
            WHERE (environment_id,organization_id,run_id)=(:environment,:organization,:run)
              AND status='Cancelled' AND admission#>'{schema_debug,workflow,resume}' IS NOT NULL
            RETURNING run_id
        """), partition).scalar_one()
        assert legacy == run_id

    route = f"{source}/continuations"
    lookup = client.get(route, headers=headers)
    assert lookup.status_code == 409, lookup.text
    assert lookup.json()["code"] == "DEBUG_CONTINUATION_EVIDENCE_UNAVAILABLE"
    submitted = client.post(route, headers={**headers, "Idempotency-Key": str(uuid4())}, json={
        "expected_version": terminal["version"], "reason": "继续核验原步骤",
    })
    assert submitted.status_code == 409, submitted.text
    assert submitted.json()["code"] == lookup.json()["code"]
    assert submitted.json()["message"] == lookup.json()["message"]
    rights = tuple(item for item in actor.grants if (item.resource_id, item.action) != (
        application_id, "application.debug",
    ))
    assert len(rights) < len(actor.grants)
    withheld = actor.model_copy(update={
        "grants": rights, "policy_version": str(int(actor.policy_version) + 1),
    })
    environment.store.put_identity(withheld)
    forbidden = client.get(route, headers=headers)
    assert forbidden.status_code == 403, forbidden.text
    environment.store.put_identity(actor.model_copy(update={
        "policy_version": str(int(withheld.policy_version) + 1),
    }))
    latest = client.get(source, headers=headers)
    assert latest.status_code == 200, latest.text
    assert (latest.json()["version"], latest.json()["execution_state"]) == (
        terminal["version"], "Cancelled",
    )
    stored = client.get(history, headers=headers, params={"run_id": str(run_id)})
    assert stored.status_code == 200, stored.text
    (record,) = stored.json()["items"]
    assert record["execution_state"] == "Cancelled"
    assert start in record["report"]["workflow"]["steps"]
    with engine.connect() as connection:
        counts = connection.execute(text("""
            SELECT (SELECT count(*) FROM runtime.run
                    WHERE (environment_id,organization_id,resumed_from_run_id)
                        =(:environment,:organization,:run)),
                   (SELECT count(*) FROM runtime.command
                    WHERE (environment_id,organization_id,run_id)
                        =(:environment,:organization,:run) AND operation_id='continueRun')
        """), partition).one()
    assert counts == (0, 0)
    return {"run_id": str(run_id), "revision_ref": original["report"]["workflow"]["revision_ref"],
            "start_ref": start["result_ref"], "version": terminal["version"]}


def verify_debug_continuation(
    client: TestClient, environment: IdentityEnvironment, employee: IdentityRecord,
    headers: dict[str, str], application_id: UUID, revision: str,
) -> IdentityRecord:
    current = extend_grants(employee, (application_id, "application.debug"))
    environment.store.put_identity(current)

    def post(path: str, body: dict[str, Any], key: str | None = None):
        return client.post(path, json=body, headers={
            **headers, "Idempotency-Key": key or str(uuid4()),
        })

    debug_path = f"/api/v1/applications/{application_id}/debug-runs"
    submitted = post(debug_path, {
        "application_revision": revision, "scope": "workflow", "scenario": "standard",
        "input": {"day": "2026-11-27"},
        "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    })
    assert submitted.status_code == 201, submitted.text
    original = submitted.json()
    assert original["execution_state"] == "WaitingHuman"
    original_id = UUID(original["run_id"])
    current = extend_grants(current, (original_id, "run.read"), (original_id, "run.cancel"))
    environment.store.put_identity(current)
    source = f"/api/v1/runs/{original_id}"
    snapshot = client.get(source, headers=headers).json()
    cancelled = post(f"{source}/cancel", {
        "expected_version": snapshot["version"], "reason": "取消本次调试并保留原节点结果",
    })
    assert cancelled.status_code == 200, cancelled.text
    terminal = cancelled.json()["run"]
    continuation = f"{source}/continuations"
    reason = {"expected_version": terminal["version"], "reason": "核验剩余节点"}
    key = str(uuid4())
    input_schema = UUID(original["report"]["input_schema_ref"])
    restricted = current.model_copy(update={
        "policy_version": str(int(current.policy_version) + 1),
        "grants": tuple(item for item in current.grants if (
            item.resource_id, item.action,
        ) != (input_schema, "asset_content.read")),
    })
    environment.store.put_identity(restricted)
    assert post(continuation, reason, key).status_code == 403
    assert client.get(continuation, headers=headers).status_code == 403
    current = current.model_copy(update={"policy_version": str(int(restricted.policy_version) + 1)})
    environment.store.put_identity(current)
    resumed = post(continuation, reason, key)
    assert resumed.status_code == 202, resumed.text
    child = resumed.json()
    assert child["resumed_from_run_id"] == str(original_id)
    assert child["manifest_id"] == terminal["manifest_id"]
    assert child["execution_state"] == "WaitingHuman"
    assert post(continuation, reason, key).json()["run_id"] == child["run_id"]
    child_url = f"/api/v1/runs/{child['run_id']}"
    current = extend_grants(current, (UUID(child["run_id"]), "run.read"))
    environment.store.put_identity(current)
    (wait,) = client.get(f"{child_url}/waits", headers=headers).json()["items"]
    current = extend_grants(current, (UUID(wait["wait_id"]), "wait.decide"))
    environment.store.put_identity(current)
    decision = post(f"/api/v1/waits/{wait['wait_id']}/decisions", {
        "expected_version": wait["version"], "parameter_hash": wait["parameter_hash"],
        "evidence_refs": [], "decision": {"kind": "APPROVE"},
    })
    assert decision.status_code == 201, decision.text
    results = client.get(debug_path, headers=headers, params={"run_id": child["run_id"]})
    assert results.status_code == 200, results.text
    (finished,) = results.json()["items"]
    assert finished["run_id"] == child["run_id"]
    assert finished["execution_state"] == "Succeeded"
    assert finished["session_id"] == original["session_id"]
    assert finished["report"]["application_revision"] == revision
    report = finished["report"]["workflow"]
    assert report["output"] == {"day": "2026-11-27"}
    start = next(step for step in report["steps"] if step["node_id"] == "start")
    predecessor = next(step for step in original["report"]["workflow"]["steps"]
                       if step["node_id"] == "start")
    assert start["state"] == "Skipped" and start["result_ref"] == predecessor["result_ref"]
    assert start["output"] == predecessor["output"]
    unchanged = client.get(source, headers=headers).json()
    assert unchanged["version"] == terminal["version"]
    assert unchanged["execution_state"] == "Cancelled"
    return current


def verify_published_continuation(
    client: TestClient, environment: IdentityEnvironment, employee: IdentityRecord,
    headers: dict[str, str], application_id: UUID, run_input: dict[str, Any],
) -> IdentityRecord:
    state = cast(FastAPI, client.app).state
    runtime = cast(RunService, state.evaluation_test_runtime)
    identity = cast(IdentityService, state.identity_service)
    organization = employee.memberships[0].organization_id
    worker = PublishedWorkflowWorker(SchemaDebug(runtime), identity)

    def post(path: str, body: dict[str, Any], key: str | None = None):
        return client.post(path, json=body, headers={
            **headers, "Idempotency-Key": key or str(uuid4()),
        })

    def dispatch() -> bool:
        return worker.dispatch_once(employee.environment_id, organization)

    response = post("/api/v1/runs", run_input)
    assert response.status_code == 202, response.text
    original_id = UUID(response.json()["run_id"])
    assert dispatch()
    current = environment.store.read_identity(employee.issuer, employee.subject)
    assert current is not None
    current = extend_grants(current, (original_id, "run.read"), (original_id, "run.cancel"))
    environment.store.put_identity(current)
    path = f"/api/v1/runs/{original_id}"
    waiting = client.get(path, headers=headers).json()
    assert waiting["execution_state"] == "WaitingHuman"
    cancelled = post(f"{path}/cancel", {
        "expected_version": waiting["version"], "reason": "停止原任务并保留已有输入",
    })
    assert cancelled.status_code == 200, cancelled.text
    original = cancelled.json()["run"]
    assert original["execution_state"] == "Cancelled"
    original_steps = client.get(f"{path}/steps", headers=headers).json()["items"]
    original_step = next(item for item in original_steps if item["node_key"] == "start")
    assert original_step["status"] == "Succeeded" and original_step["result_ref"]
    body = {"expected_version": original["version"], "reason": "完成日报的人工确认和交付"}
    continuation = f"{path}/continuations"
    assert post(continuation, body).status_code == 403
    current = extend_grants(current, (application_id, "result.read"))
    environment.store.put_identity(current)
    assert client.get(continuation, headers=headers).json() is None
    key = str(uuid4())
    accepted = post(continuation, body, key)
    assert accepted.status_code == 202, accepted.text
    child = accepted.json()
    child_id = UUID(child["run_id"])
    assert child["resumed_from_run_id"] == str(original_id) and child_id != original_id
    assert child["manifest_id"] == original["manifest_id"]
    assert child["initiator_id"] == original["initiator_id"]
    assert post(continuation, body, key).json()["run_id"] == str(child_id)
    assert post(continuation, {**body, "reason": "另外的处理依据"}, key).status_code == 409
    child_scope = RunScope(employee.environment_id, organization, child_id)
    with ThreadPoolExecutor(max_workers=1) as probes:
        with runtime.engine.begin() as processing:
            runtime.stream.locked_run(processing, child_scope)
            loading = probes.submit(client.get, continuation, headers=headers)
            assert loading.result(timeout=10).json()["run_id"] == str(child_id)
    current = extend_grants(current, (child_id, "run.read"))
    environment.store.put_identity(current)
    child_path = f"/api/v1/runs/{child_id}"
    restricted = current.model_copy(update={
        "policy_version": str(int(current.policy_version) + 1),
        "grants": tuple(item for item in current.grants if (
            item.resource_id, item.action,
        ) != (application_id, "result.read")),
    })
    environment.store.put_identity(restricted)
    assert client.get(continuation, headers=headers).status_code == 403
    assert post(continuation, body, key).status_code == 403
    assert not dispatch()
    assert client.get(child_path, headers=headers).json()["execution_state"] == "Running"
    current = current.model_copy(update={"policy_version": str(int(restricted.policy_version) + 1)})
    environment.store.put_identity(current)
    assert dispatch()
    waiting_child = client.get(child_path, headers=headers)
    assert waiting_child.status_code == 200, waiting_child.text
    assert waiting_child.json()["execution_state"] == "WaitingHuman"
    steps = client.get(f"{child_path}/steps", headers=headers).json()["items"]
    reused = next(item for item in steps if item["node_key"] == "start")
    assert reused["status"] == "Skipped" and reused["result_ref"] is None
    (wait,) = client.get(f"{child_path}/waits", headers=headers).json()["items"]
    assert wait["run_id"] == str(child_id) and wait["status"] == "Pending"
    current = extend_grants(current, (UUID(wait["wait_id"]), "wait.decide"))
    environment.store.put_identity(current)
    decision = post(f"/api/v1/waits/{wait['wait_id']}/decisions", {
        "expected_version": wait["version"], "parameter_hash": wait["parameter_hash"],
        "evidence_refs": [], "decision": {"kind": "APPROVE"},
    })
    assert decision.status_code == 201, decision.text
    assert dispatch()
    final = client.get(child_path, headers=headers)
    assert final.status_code == 200 and final.json()["execution_state"] == "Succeeded"
    child_steps = client.get(f"{child_path}/steps", headers=headers).json()["items"]
    end = next(item for item in child_steps if item["node_key"] == "end")
    current = extend_grants(current, (UUID(end["step_id"]), "result.read"))
    environment.store.put_identity(current)
    result = client.get(f"/api/v1/results/{end['result_ref']}", headers=headers)
    assert result.status_code == 200, result.text
    trace = result.json()["content"]["workflow"]
    assert trace["output"] == run_input["input"]["variables"]
    start = next(item for item in trace["steps"] if item["node_id"] == "start")
    assert start["state"] == "Skipped" and start["result_ref"] == original_step["result_ref"]
    unchanged = client.get(path, headers=headers).json()
    assert unchanged["version"] == original["version"]
    assert unchanged["execution_state"] == "Cancelled"
    return current


def _advance_published_review(
    client: TestClient, environment: IdentityEnvironment, employee: IdentityRecord,
    headers: dict[str, str], application_id: UUID, launched: dict[str, Any],
    *, decision_kind: str = "APPROVE",
) -> IdentityRecord:
    app = cast(FastAPI, client.app)
    runtime = cast(RunService, app.state.evaluation_test_runtime)
    identity = cast(IdentityService, app.state.identity_service)
    organization = employee.memberships[0].organization_id
    run_id = UUID(launched["run_id"])

    def dispatch(_: int) -> bool:
        worker = PublishedWorkflowWorker(SchemaDebug(runtime), identity)
        return worker.dispatch_once(employee.environment_id, organization)

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(dispatch, range(2))) == [False, True]
    employee = extend_grants(employee, (run_id, "run.read"))
    environment.store.put_identity(employee)
    run_url = f"/api/v1/runs/{run_id}"
    waiting = client.get(run_url, headers=headers)
    assert waiting.status_code == 200, waiting.text
    assert waiting.json()["execution_state"] == "WaitingHuman"
    inbox = client.get("/api/v1/waits", headers=headers, params={"status": "Pending"})
    assert inbox.status_code == 200, inbox.text
    (wait,) = [item for item in inbox.json()["items"] if item["run_id"] == str(run_id)]
    wait_id = UUID(wait["wait_id"])
    assert not dispatch(0)
    url = f"/api/v1/waits/{wait_id}/decisions"
    decision = {"decision": {"kind": decision_kind}, "parameter_hash": wait["parameter_hash"],
                "expected_version": wait["version"], "evidence_refs": []}
    decision_headers = {**headers, "Idempotency-Key": str(uuid4())}
    assert client.post(url, headers=decision_headers, json=decision).status_code == 403
    employee = extend_grants(employee, (wait_id, "wait.decide"))
    environment.store.put_identity(employee)
    approved = client.post(url, headers=decision_headers, json=decision)
    assert approved.status_code == 201, approved.text
    queued = client.get(run_url, headers=headers)
    assert queued.status_code == 200, queued.text
    assert queued.json()["run_id"] == str(run_id)
    if decision_kind == "APPROVE":
        assert queued.json()["execution_state"] == "Running"
        without_origin = employee.model_copy(update={
            "policy_version": str(int(employee.policy_version) + 1),
            "grants": tuple(grant for grant in employee.grants if (
                grant.resource_id, grant.action,
            ) != (application_id, "application.run")),
        })
        environment.store.put_identity(without_origin)
        assert not dispatch(0)
        previous = client.get(run_url, headers=headers)
        assert previous.status_code == 200 and previous.json()["execution_state"] == "Running"
        denied = client.post(url, headers=decision_headers, json=decision)
        assert denied.status_code == 403, denied.text
        employee = employee.model_copy(update={
            "policy_version": str(int(without_origin.policy_version) + 1),
        })
        environment.store.put_identity(employee)
        with ThreadPoolExecutor(max_workers=2) as workers:
            assert sorted(workers.map(dispatch, range(2))) == [False, True]
        finished = client.get(run_url, headers=headers)
        assert finished.status_code == 200, finished.text
        assert finished.json()["execution_state"] == "Succeeded"
        assert finished.json()["run_id"] == str(run_id)
    else:
        assert queued.json()["execution_state"] == "Rejected"
    repeated = client.post(url, headers=decision_headers, json=decision)
    assert repeated.status_code == 201, repeated.text
    assert repeated.json() == approved.json()
    assert not dispatch(0)
    return employee


def _execute_quality_worker(
    client: TestClient, environment: IdentityEnvironment, employee: IdentityRecord,
    evaluation_id: UUID, engine: Engine, source: SimulatedSourceAuthority, policy_id: UUID,
    *, after_claim: Callable[[Callable[[], bool]], None] | None = None,
) -> None:
    app = cast(FastAPI, client.app)
    identity = cast(IdentityService, app.state.identity_service)
    runtime = cast(RunService, app.state.evaluation_test_runtime)
    store = identity.store
    assert isinstance(store, PostgresIdentityStore)
    organization = employee.memberships[0].organization_id
    now = datetime.now(UTC)
    ownership = ServiceOwnership(
        organization_id=organization, department_id=uuid4(),
        responsible_employee_id=employee.principal.principal_id, cost_center_id=uuid4(),
        budget_scope_id=uuid4(), purpose="SIMULATED-FR11", approval_ref=uuid4(),
        valid_from=now - timedelta(minutes=1), valid_until=now + timedelta(minutes=30),
    )
    allowed = {"evaluation.execute", "evaluation.run", "application.read", "project.read",
               "asset_revision.read", "asset_content.read", "run.read"}
    grants = tuple(item.model_copy(update={"grant_id": uuid4()}) for item in employee.grants
                   if item.action in allowed)
    executor_id, delegation_id = uuid4(), uuid4()
    delegation = ServiceDelegation(
        **ownership.model_dump(), delegation_id=delegation_id,
        environment_id=employee.environment_id,
        executor_id=executor_id, initiator_id=employee.principal.principal_id,
        initiator_issuer=employee.issuer, initiator_subject=employee.subject,
        initiator_authentication_version=employee.authentication_version,
        executor_authentication_version=employee.authentication_version,
        resource_ids=tuple(dict.fromkeys(item.resource_id for item in grants)),
        actions=tuple(sorted(allowed)), revoked_at=None,
    )
    subject = "SIMULATED-quality-worker"
    registration = employee.model_copy(update={
        "subject": subject,
        "principal": PrincipalView(principal_id=executor_id, kind=Kind.SERVICE,
                                   display_name="SIMULATED 质量评估服务", status="Active"),
        "memberships": tuple(item.model_copy(update={"membership_id": uuid4()})
                             for item in employee.memberships),
        "grants": grants, "service_ownership": ownership,
        "delegations": (delegation.model_copy(update={"revoked_at": now}),),
    })
    store.put_identity(registration)
    authenticated = identity.authenticate_service_token(SecretStr(environment.token(sub=subject)))

    def current(resource: UUID, action: str) -> TrustedExecutionContext:
        return identity.authorize(authenticated, AccessRequest(
            environment_id=employee.environment_id, organization_id=organization,
            resource_id=resource, action=action, purpose=ownership.purpose,
            delegation_id=delegation_id,
        ))

    def authorize_worker(
        connection: Connection, _context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        context = current(resource, action)
        require_current_authorization(connection, store, identity, context, resource, action,
                                      restricted_locks=True, authenticated_identity=authenticated)
        return context

    worker = EvaluationWorker(EvaluationService(
        runtime, AssetService(runtime.engine, runtime.results.registry, authorize_worker),
        timedelta(hours=1),
    ), identity)
    assert not worker.dispatch_once(authenticated, uuid4())
    store.put_identity(registration.model_copy(update={
        "policy_version": str(int(registration.policy_version) + 1), "delegations": (delegation,),
    }))
    context = current(evaluation_id, "evaluation.execute")
    with pytest.raises(ContentFailure, match="来源用途授权"):
        worker.run_once(context, authenticated, uuid4())
    register_simulated_source(
        engine, environment_id=employee.environment_id, organization_id=organization,
        principal_id=executor_id, authority=source, policy_id=policy_id, policy_version=1,
    )
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = tuple(workers.map(lambda owner: worker.dispatch_once(authenticated, owner),
                                    (uuid4(), uuid4())))
    assert sorted(results) == [False, True]
    assert not worker.dispatch_once(authenticated, uuid4())
    if after_claim is not None:
        after_claim(lambda: worker.dispatch_once(authenticated, uuid4()))
        assert not worker.dispatch_once(authenticated, uuid4())


def test_catalog_cursor_keeps_original_revision_and_rechecks_visibility(
    environment: IdentityEnvironment, catalog_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = extend_grants(
        environment.identity, (organization, "project.create"), (organization, "project.read"),
    )
    environment.store.put_identity(employee)
    headers = {"Authorization": "Bearer " + environment.token()}
    directory = "/api/v1/projects"
    projects: dict[str, UUID] = {}
    for name in ("SIMULATED Alpha", "SIMULATED Bravo", "SIMULATED Charlie"):
        created = catalog_client.post(directory, json=project_input(environment, name), headers={
            **headers, "Idempotency-Key": str(uuid4()),
        })
        assert created.status_code == 201, created.text
        projects[name] = UUID(created.json()["project_id"])

    invalid_owner = catalog_client.post(directory, json={
        **project_input(environment, "SIMULATED Invalid"), "owner_id": str(uuid4()),
    }, headers={**headers, "Idempotency-Key": str(uuid4())})
    assert invalid_owner.status_code == 422, invalid_owner.text
    assert invalid_owner.json()["code"] == "CATALOG_OWNER_UNAVAILABLE"

    bravo = projects["SIMULATED Bravo"]
    employee = extend_grants(
        employee, *((resource, "project.read") for resource in projects.values()),
        (bravo, "project.update_draft"),
    )
    environment.store.put_identity(employee)
    query = {"sort": "NAME_ASC", "limit": 1}
    first = catalog_client.get(directory, params=query, headers=headers)
    assert first.status_code == 200, first.text
    start = first.json()
    assert start["items"][0]["name"] == "SIMULATED Alpha"
    assert start["next_cursor"]
    changed = catalog_client.patch(
        f"{directory}/{bravo}", json={"name": "SIMULATED Zulu"},
        headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert changed.status_code == 200, changed.text
    position = {**query, "cursor": start["next_cursor"]}
    second = catalog_client.get(directory, params=position, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["as_of"] == start["as_of"]
    assert second.json()["items"][0]["name"] == "SIMULATED Bravo"
    assert second.json()["items"][0]["revision"] == "1"
    different_filter = catalog_client.get(directory, params={**position, "search": "Zulu"},
                                          headers=headers)
    assert different_filter.status_code == 403, different_filter.text
    new_query = catalog_client.get(directory, params={**query, "search": "Zulu"}, headers=headers)
    assert new_query.json()["items"][0]["revision"] == "2"

    environment.store.put_identity(employee.model_copy(update={
        "policy_version": str(int(employee.policy_version) + 1),
        "grants": tuple(grant for grant in employee.grants if grant.resource_id != bravo),
    }))
    revoked = catalog_client.get(directory, params=position, headers=headers)
    assert revoked.status_code == 403, revoked.text
    assert catalog_client.get(f"{directory}/{bravo}", headers=headers).status_code == 403


def test_template_creates_independent_project_and_application_drafts(
    environment: IdentityEnvironment, catalog_client: TestClient,
) -> None:
    organization = environment.identity.memberships[0].organization_id
    employee = extend_grants(
        environment.identity, (organization, "project.create"), (organization, "project.read"),
        (organization, "application.create"), (organization, "application.read"),
    )
    environment.store.put_identity(employee)
    headers = {"Authorization": "Bearer " + environment.token()}

    def command() -> dict[str, str]:
        return {**headers, "Idempotency-Key": str(uuid4())}

    source = project_input(environment, "SIMULATED 起始项目")
    created = catalog_client.post("/api/v1/projects", json=source, headers=command())
    assert created.status_code == 201, created.text
    original = created.json()
    source_id = UUID(original["project_id"])
    employee = extend_grants(employee, (source_id, "project.read"))
    environment.store.put_identity(employee)
    configuration = {
        "kind": "Workflow", "purpose": "SIMULATED-FR11", "configuration_revision_id": str(uuid4()),
        "input_schema_ref": str(uuid4()), "output_schema_ref": str(uuid4()),
        "dependency_versions": [{"resource_id": str(uuid4()), "version": "5"}],
        "required_permissions": ["asset_revision.read"], "budget_scope_id": str(uuid4()),
        "processing_region": "SIMULATED-ENV01", "service_objective_ref": str(uuid4()),
        "channel_config_refs": [str(uuid4())], "sdk_compatibility_ref": str(uuid4()),
    }
    app = catalog_client.post("/api/v1/applications", json={
        "project_id": str(source_id), "name": source["name"], "owner_id": source["owner_id"],
        "definition": configuration,
    }, headers=command())
    assert app.status_code == 201, app.text
    template_app_id = UUID(app.json()["application_id"])
    body = {
        **source, "name": "SIMULATED 新建项目",
        "template": {
            "project_id": str(source_id), "project_revision": "1",
            "application_id": str(template_app_id), "application_revision": "1",
        },
    }
    denied = catalog_client.post("/api/v1/projects", json=body, headers=command())
    assert denied.status_code == 403, denied.text
    employee = extend_grants(employee, (template_app_id, "application.read"))
    environment.store.put_identity(employee)
    request_headers = command()
    copied = catalog_client.post("/api/v1/projects", json=body, headers=request_headers)
    assert copied.status_code == 201, copied.text
    project = copied.json()
    assert project["project_id"] != str(source_id)
    assert project["revision"] == "1" and project["release_refs"] == []
    replay = catalog_client.post("/api/v1/projects", json=body, headers=request_headers)
    assert replay.json() == project
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    try:
        with engine.begin() as connection:
            application_id = connection.scalar(text("""
                SELECT application_id FROM catalog.application
                WHERE environment_id=:environment AND organization_id=:organization
                  AND project_id=:project
            """), {
                "environment": environment.settings.environment_id, "organization": organization,
                "project": UUID(project["project_id"]),
            })
    finally:
        engine.dispose()
    assert isinstance(application_id, UUID)
    assert application_id != template_app_id
    employee = extend_grants(employee, (UUID(project["project_id"]), "project.read"),
                             (application_id, "application.read"))
    environment.store.put_identity(employee)
    application = catalog_client.get(f"/api/v1/applications/{application_id}", headers=headers)
    assert application.status_code == 200, application.text
    assert application.json()["definition"] == {**configuration, "channel_config_refs": []}
    assert application.json()["release_pointer"] is None
    assert catalog_client.get(f"/api/v1/projects/{source_id}", headers=headers).json() == original
