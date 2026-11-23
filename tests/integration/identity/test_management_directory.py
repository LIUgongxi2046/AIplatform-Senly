import json
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Event
from typing import cast
from uuid import UUID, uuid4

import httpx2 as httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from joserfc.jwk import RSAKey
from pydantic import SecretStr
from senly.contracts.core_models import SessionScope, SessionScopeSelectionInput
from senly.contracts.identity_models import (
    CredentialReferenceView,
    IdentityLifecycle,
    IdentityMappingView,
    IdentitySource,
    OrganizationDefinition,
    OrganizationKind,
    OrganizationView,
    WorkspaceView,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi
from senly.governance.audit import AuditStore
from senly.identity.directory import IdentityDirectory, install_identity_directory
from senly.identity.directory_export import IdentityDirectoryExport, install_identity_exports
from senly.identity.errors import IdentityFailure
from senly.identity.export_manifest import (
    EXPORT_INPUT_SCHEMA,
    EXPORT_RESULT_SCHEMA_REF,
    simulated_identity_export_manifest,
)
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    ResourceGrant,
    TrustedExecutionContext,
)
from senly.identity.organizations import (
    OrganizationService,
    RetentionPolicy,
    SimulatedRetentionPolicySource,
    install_organizations,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import verify_scope_version
from senly.identity.service import IdentityService
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import ResultStore
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import MetaData, Table, create_engine, insert, text, update
from starlette.testclient import TestClient

from tests.security.test_request_identity import (
    IdentityEnvironment,
    create_environment,
    start_browser_login,
)

AFTER_AUTHENTICATE: list[Callable[[AuthenticatedIdentity], None]] = []


@pytest.fixture
def directory_environment() -> Iterator[IdentityEnvironment]:
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    yield from create_environment(key, use_postgres=True)


def seed_organization(
    environment: IdentityEnvironment,
    name: str,
    region_ref: UUID | None = None,
    resource_id: UUID | None = None,
) -> OrganizationView:
    now = datetime.now(UTC)
    view = OrganizationView(
        environment_id=environment.settings.environment_id,
        organization_id=environment.identity.memberships[0].organization_id,
        resource_id=resource_id or uuid4(),
        version="1",
        created_by=environment.identity.principal.principal_id,
        created_at=now,
        updated_at=now,
        definition=OrganizationDefinition(
            name=name,
            code="SIMULATED-directory-organization",
            kind=OrganizationKind.DEPARTMENT,
            parent_organization_id=None,
            legal_entity_id=None,
            region_ref=region_ref,
            owner_id=environment.identity.principal.principal_id,
            source=IdentitySource(
                source_system_id=uuid4(),
                external_id="SIMULATED-directory-organization",
                source_version="SIMULATED-directory-v1",
                source_record_ref="urn:senly:simulation:directory:organization",
            ),
        ),
        status=IdentityLifecycle.Pending,
        verification_ref=None,
    )
    persist_view(environment, "organizations", view)
    return view


def persist_view(
    environment: IdentityEnvironment,
    kind: str,
    view: OrganizationView | IdentityMappingView | WorkspaceView | CredentialReferenceView,
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    metadata = MetaData(schema="identity")
    resource = Table("managed_resource", metadata, autoload_with=store.engine)
    revision = Table("managed_revision", metadata, autoload_with=store.engine)
    with store.transaction() as connection:
        connection.execute(
            insert(resource).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                resource_id=view.resource_id,
                resource_kind=kind,
                version=1,
                payload=view.model_dump(mode="json"),
                created_by=view.created_by,
                created_at=view.created_at,
                updated_at=view.updated_at,
            )
        )
        connection.execute(
            insert(revision).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                resource_id=view.resource_id,
                version=1,
                payload=view.model_dump(mode="json"),
                actor_id=view.created_by,
                operation_id="SIMULATED-directory-fixture",
                request_hash="a" * 64,
                created_at=view.created_at,
            )
        )


@pytest.fixture
def directory_client(directory_environment: IdentityEnvironment) -> Iterator[TestClient]:
    environment = directory_environment
    root = Path(__file__).resolve().parents[3]
    documents = {
        path.name: json.loads(path.read_text())
        for path in (root / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
    schemas = SchemaRegistry(
        documents["identity.schema.json"],
        [document for name, document in documents.items() if name != "identity.schema.json"],
    )
    catalog = ResourceApi.model_validate_json(
        (root / "services/platform/openapi/identity.resources.json").read_bytes()
    )
    client = environment.client()
    application = cast(FastAPI, client.app)
    service = cast(IdentityService, application.state.identity_service)
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    simulated_scope_id = uuid4()

    def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        identity = service.authenticate(request, credentials)
        context = service.authorize(
            identity,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=environment.identity.memberships[0].organization_id,
                resource_id=resource,
                action=action,
                purpose=environment.identity.grants[0].purpose,
            ),
        )
        if AFTER_AUTHENTICATE:
            AFTER_AUTHENTICATE.pop(0)(identity)
        return context

    def current_scope(request: Request) -> SessionScope:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        if token:
            identity = service.authenticate(
                request, HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
            )
            record = service.read_current(identity)
            membership = record.memberships[0]
            assert membership.membership_id is not None and membership.position_id is not None
            return SessionScope(
                scope_id=simulated_scope_id,
                scope_version="1",
                environment_id=record.environment_id,
                organization_id=membership.organization_id,
                membership_id=membership.membership_id,
                position_id=membership.position_id,
                purpose=environment.identity.grants[0].purpose,
                policy_version=record.policy_version,
                selected_at=now,
                expires_at=identity.expires_at,
            )
        session = service.session_view(service.authenticate(request, None))
        if session.current_scope is None:
            raise IdentityFailure(403, "SESSION_SCOPE_REQUIRED", "当前目录需要有效组织与岗位选择")
        return session.current_scope

    directory = IdentityDirectory(store, service, schemas, catalog)

    def collection_authority(request: Request, action: str) -> TrustedExecutionContext:
        return authorize(request, environment.identity.memberships[0].organization_id, action)

    export_engine = create_engine(store.engine.url.set(username="senly_identity_export"))
    runtime_schemas = SchemaRegistry(
        documents["shared.schema.json"],
        [document for name, document in documents.items() if name != "shared.schema.json"]
        + [EXPORT_INPUT_SCHEMA],
    )
    results = ResultStore(
        runtime_schemas,
        {
            "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
            "urn:senly:lld:shared:1.0.0#/$defs/MessageContent": "1.0.0",
            "urn:senly:lld:shared:1.0.0#/$defs/MessageResult": "1.0.0",
            "urn:senly:lld:tools:1.0.0#/$defs/ActionResult": "1.0.0",
            EXPORT_RESULT_SCHEMA_REF: "1.0.0",
        },
    )
    export_application_id, export_manifest_id = uuid4(), uuid4()
    runs = RunService(
        StreamStore(export_engine, results, timedelta(hours=1)),
        simulated_identity_export_manifest(export_application_id, export_manifest_id, results),
        mode="SIMULATED",
    )

    install_identity_directory(
        application,
        directory,
        authorize,
        collection_authority,
        CursorCodec(SecretStr(str(uuid4())), 3600),
        current_scope,
    )
    now = datetime.now(UTC)
    policies = SimulatedRetentionPolicySource(
        (
            RetentionPolicy(
                environment_id=environment.settings.environment_id,
                organization_id=environment.identity.memberships[0].organization_id,
                retention_policy_id=uuid4(),
                source_ref="urn:senly:simulation:audit-retention",
                valid_from=now - timedelta(minutes=1),
                valid_until=now + timedelta(hours=1),
            ),
        )
    )
    exports = IdentityDirectoryExport(
        directory, runs, export_application_id, export_manifest_id, AuditStore(schemas), policies
    )
    application.state.identity_exports = exports
    install_identity_exports(application, exports, authorize, collection_authority, current_scope)
    organization_service = OrganizationService(directory, AuditStore(schemas), policies)
    application.state.organization_service = organization_service
    install_organizations(
        application, organization_service, collection_authority, current_scope, authorize
    )
    with client:
        callback = start_browser_login(environment, client)
        assert (
            client.get("/api/v1/auth/callback", params=callback, follow_redirects=False).status_code
            == 303
        )
        yield client
    export_engine.dispose()


def grant_directory(
    environment: IdentityEnvironment,
    client: TestClient,
    resources: list[UUID],
    *,
    select_scope: bool = True,
    permission_prefix: str = "organization",
    create_allowed: bool = False,
    update_allowed: bool = False,
    export_allowed: bool = False,
) -> None:
    original = environment.identity
    template = original.grants[0]
    grants = tuple(
        ResourceGrant.model_validate(
            {
                **template.model_dump(),
                "grant_id": uuid4(),
                "resource_id": resource,
                "action": permission_prefix + ".read",
            }
        )
        for resource in [original.memberships[0].organization_id, *resources]
    )
    if export_allowed:
        grants += (
            ResourceGrant.model_validate(
                {
                    **template.model_dump(),
                    "grant_id": uuid4(),
                    "resource_id": original.memberships[0].organization_id,
                    "action": permission_prefix + ".export",
                }
            ),
        )
    if create_allowed:
        grants += (
            ResourceGrant.model_validate(
                {
                    **template.model_dump(),
                    "grant_id": uuid4(),
                    "resource_id": original.memberships[0].organization_id,
                    "action": "organization.create",
                }
            ),
        )
    if update_allowed:
        grants += tuple(
            ResourceGrant.model_validate(
                {
                    **template.model_dump(),
                    "grant_id": uuid4(),
                    "resource_id": resource,
                    "action": "organization.update",
                }
            )
            for resource in resources
        )
    environment.store.put_identity(
        original.model_copy(update={"policy_version": "2", "grants": grants})
    )
    if select_scope:
        membership = original.memberships[0]
        selected = client.post(
            "/api/v1/session/scope",
            headers={
                "Origin": "https://localhost",
                "X-CSRF-Token": client.cookies["senly_csrf"],
                "Idempotency-Key": "SIMULATED-directory-selection",
            },
            json={
                "environment_id": str(original.environment_id),
                "organization_id": str(membership.organization_id),
                "membership_id": str(membership.membership_id),
                "position_id": str(membership.position_id),
                "purpose": template.purpose,
                "policy_version": "2",
                "expected_scope_version": None,
            },
        )
        assert selected.status_code == 200


def test_fr14_directory_export_accepts_current_authorized_selection(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    item = seed_organization(environment, "SIMULATED导出组织")
    new_resource_id = uuid4()
    grant_directory(
        environment,
        directory_client,
        [item.resource_id, new_resource_id],
        export_allowed=True,
        update_allowed=True,
    )
    template = environment.identity.grants[0]
    response = directory_client.post(
        "/api/v1/organizations/export",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-directory-export",
        },
        json={
            "filters": {},
            "selected_ids": [str(item.resource_id)],
            "purpose": template.purpose,
            "expected_scope_version": "1",
        },
    )
    assert response.status_code == 202, response.text
    export = response.json()
    application = cast(FastAPI, directory_client.app)
    exports = cast(IdentityDirectoryExport, application.state.identity_exports)
    assert exports.run_once(
        environment.identity.environment_id,
        environment.identity.memberships[0].organization_id,
        uuid4(),
    )
    status = directory_client.get(f"/api/v1/organizations/export/{export['export_id']}")
    assert status.status_code == 200, status.text
    assert status.json()["state"] == "Ready"
    with exports.runs.engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :environment, true), "
                "set_config('senly.organization_id', :organization, true)"
            ),
            {
                "environment": str(environment.identity.environment_id),
                "organization": str(environment.identity.memberships[0].organization_id),
            },
        )
        run_status = connection.execute(
            text(
                "SELECT status FROM runtime.run WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run"
            ),
            {
                "environment": environment.identity.environment_id,
                "organization": environment.identity.memberships[0].organization_id,
                "run": UUID(export["run_id"]),
            },
        ).scalar_one()
        audit_types = (
            connection.execute(
                text(
                    "SELECT event_type FROM governance.audit_event "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND object_ref=:object_ref"
                ),
                {
                    "environment": environment.identity.environment_id,
                    "organization": environment.identity.memberships[0].organization_id,
                    "object_ref": f"urn:senly:identity:directory-export:{export['export_id']}",
                },
            )
            .scalars()
            .all()
        )
    assert run_status == "Succeeded"
    assert "organization.export" in audit_types
    content = directory_client.get(f"/api/v1/organizations/export/{export['export_id']}/content")
    assert content.status_code == 200, content.text
    document = content.json()
    assert document["run_id"] == export["run_id"]
    assert document["job_id"] == export["job_id"]
    assert document["items"][0]["resource_id"] == str(item.resource_id)
    assert document["items"][0]["document"] == item.model_dump(mode="json")
    with exports.runs.engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :environment, true), "
                "set_config('senly.organization_id', :organization, true)"
            ),
            {
                "environment": str(environment.identity.environment_id),
                "organization": str(environment.identity.memberships[0].organization_id),
            },
        )
        download_audit = connection.execute(
            text(
                "SELECT event_type FROM governance.audit_event WHERE environment_id=:environment "
                "AND organization_id=:organization AND object_ref=:object_ref "
                "AND event_type='organization.export.download'"
            ),
            {
                "environment": environment.identity.environment_id,
                "organization": environment.identity.memberships[0].organization_id,
                "object_ref": f"urn:senly:identity:directory-export:{export['export_id']}",
            },
        ).scalar_one()
    assert download_audit == "organization.export.download"
    repeated = directory_client.post(
        "/api/v1/organizations/export",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-directory-export",
        },
        json={
            "filters": {},
            "selected_ids": [str(item.resource_id)],
            "purpose": template.purpose,
            "expected_scope_version": "1",
        },
    )
    assert repeated.status_code == 202, repeated.text
    assert repeated.json()["export_id"] == export["export_id"]
    all_items = directory_client.post(
        "/api/v1/organizations/export",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-directory-export-all",
        },
        json={
            "filters": {},
            "selected_ids": [],
            "purpose": template.purpose,
            "expected_scope_version": "1",
        },
    )
    assert all_items.status_code == 202, all_items.text
    assert exports.run_once(environment.identity.environment_id, item.organization_id, uuid4())
    seed_organization(environment, "SIMULATED新增目录对象", resource_id=new_resource_id)
    all_id = all_items.json()["export_id"]
    changed_collection = directory_client.get(f"/api/v1/organizations/export/{all_id}/content")
    assert changed_collection.status_code == 409, changed_collection.text
    changed = directory_client.patch(
        f"/api/v1/organizations/{item.resource_id}",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-export-object-change",
            "If-Match": '"1"',
        },
        json=item.definition.model_copy(update={"name": "SIMULATED导出组织已更新"}).model_dump(
            mode="json"
        ),
    )
    assert changed.status_code == 200, changed.text
    stale = directory_client.get(f"/api/v1/organizations/export/{export['export_id']}/content")
    assert stale.status_code == 409, stale.text
    record = environment.store.read_principal(
        environment.identity.environment_id, environment.identity.principal.principal_id
    )
    assert record is not None
    environment.store.put_identity(
        record.model_copy(
            update={
                "policy_version": str(int(record.policy_version) + 1),
                "grants": tuple(
                    grant for grant in record.grants if grant.action != "organization.export"
                ),
            }
        )
    )
    denied = directory_client.get(f"/api/v1/organizations/export/{export['export_id']}/content")
    assert denied.status_code == 403, denied.text


def test_fr14_export_rejects_another_database(directory_client: TestClient) -> None:
    app = cast(FastAPI, directory_client.app)
    exports = cast(IdentityDirectoryExport, app.state.identity_exports)
    other_engine = create_engine(exports.runs.engine.url.set(database="senly_other_database"))
    other_runs = RunService(
        StreamStore(other_engine, exports.runs.results, timedelta(hours=1)),
        exports.runs.manifests,
        mode="SIMULATED",
    )
    with pytest.raises(ValueError, match="必须使用同一数据库地址"):
        IdentityDirectoryExport(
            exports.directory,
            other_runs,
            exports.application_id,
            exports.manifest_id,
            exports.audit,
            exports.policies,
        )
    other_engine.dispose()


def test_fr14_export_hides_unreadable_objects(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    visible = seed_organization(environment, "SIMULATED已授权组织")
    hidden = seed_organization(environment, "SIMULATED未授权组织")
    grant_directory(environment, directory_client, [visible.resource_id], export_allowed=True)
    headers = {
        "Origin": "https://localhost",
        "X-CSRF-Token": directory_client.cookies["senly_csrf"],
    }
    for index, resource_id in enumerate((hidden.resource_id, uuid4())):
        denied = directory_client.post(
            "/api/v1/organizations/export",
            headers={**headers, "Idempotency-Key": f"SIMULATED-denied-export-{index}"},
            json={
                "filters": {},
                "selected_ids": [str(resource_id)],
                "purpose": environment.identity.grants[0].purpose,
                "expected_scope_version": "1",
            },
        )
        assert denied.status_code == 403, denied.text
    accepted = directory_client.post(
        "/api/v1/organizations/export",
        headers={**headers, "Idempotency-Key": "SIMULATED-visible-export"},
        json={
            "filters": {},
            "selected_ids": [],
            "purpose": environment.identity.grants[0].purpose,
            "expected_scope_version": "1",
        },
    )
    assert accepted.status_code == 202, accepted.text
    app = cast(FastAPI, directory_client.app)
    exports = cast(IdentityDirectoryExport, app.state.identity_exports)
    assert exports.run_once(visible.environment_id, visible.organization_id, uuid4())
    content = directory_client.get(
        f"/api/v1/organizations/export/{accepted.json()['export_id']}/content"
    )
    assert content.status_code == 200, content.text
    assert [item["resource_id"] for item in content.json()["items"]] == [str(visible.resource_id)]


def test_fr14_export_waits_for_committed_directory_update(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    item = seed_organization(environment, "SIMULATED并发组织")
    grant_directory(environment, directory_client, [item.resource_id], export_allowed=True)
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    started = Event()

    def create_export() -> httpx.Response:
        started.set()
        return directory_client.post(
            "/api/v1/organizations/export",
            headers={
                "Origin": "https://localhost",
                "X-CSRF-Token": directory_client.cookies["senly_csrf"],
                "Idempotency-Key": "SIMULATED-directory-export-concurrency",
            },
            json={
                "filters": {},
                "selected_ids": [str(item.resource_id)],
                "purpose": environment.identity.grants[0].purpose,
                "expected_scope_version": "1",
            },
        )

    metadata = MetaData(schema="identity")
    resource = Table("managed_resource", metadata, autoload_with=store.engine)
    revision = Table("managed_revision", metadata, autoload_with=store.engine)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            connection.execute(
                text("SELECT set_config('senly.organization_id',:organization,true)"),
                {"organization": str(item.organization_id)},
            )
            connection.execute(
                text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
                {
                    "environment": item.environment_id,
                    "organization": item.organization_id,
                    "kind": "organizations",
                },
            )
            future = executor.submit(create_export)
            assert started.wait(5)
            deadline = time.monotonic() + 10
            waiting = False
            while time.monotonic() < deadline:
                waiting = bool(
                    connection.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory' "
                            "AND NOT granted)"
                        )
                    )
                )
                if waiting:
                    break
                time.sleep(0.05)
            assert waiting and not future.done()
            now = datetime.now(UTC)
            current = item.model_copy(update={"version": "2", "updated_at": now})
            payload = current.model_dump(mode="json")
            connection.execute(
                update(resource)
                .where(resource.c.resource_id == item.resource_id)
                .values(version=2, payload=payload, updated_at=now)
            )
            connection.execute(
                insert(revision).values(
                    environment_id=item.environment_id,
                    organization_id=item.organization_id,
                    resource_id=item.resource_id,
                    version=2,
                    payload=payload,
                    actor_id=item.created_by,
                    operation_id="SIMULATED-concurrent-update",
                    request_hash="b" * 64,
                    created_at=now,
                )
            )
        response = future.result(timeout=30)
    assert response.status_code == 202, response.text
    app = cast(FastAPI, directory_client.app)
    exports = cast(IdentityDirectoryExport, app.state.identity_exports)
    assert exports.run_once(item.environment_id, item.organization_id, uuid4())
    content = directory_client.get(
        f"/api/v1/organizations/export/{response.json()['export_id']}/content"
    )
    assert content.status_code == 200, content.text
    assert content.json()["items"][0]["version"] == "2"


def test_fr14_management_write_waits_for_export_directory_lock(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    item = seed_organization(environment, "SIMULATED共享目录锁")
    grant_directory(environment, directory_client, [item.resource_id], update_allowed=True)
    app = cast(FastAPI, directory_client.app)
    exports = cast(IdentityDirectoryExport, app.state.identity_exports)
    started = Event()

    def update_organization() -> httpx.Response:
        started.set()
        definition = item.definition.model_copy(update={"name": "SIMULATED共享锁后的组织"})
        return directory_client.patch(
            f"/api/v1/organizations/{item.resource_id}",
            headers={
                "Origin": "https://localhost",
                "X-CSRF-Token": directory_client.cookies["senly_csrf"],
                "Idempotency-Key": "SIMULATED-directory-lock-update",
                "If-Match": '"1"',
            },
            json=definition.model_dump(mode="json"),
        )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with exports.runs.engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true), "
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(item.environment_id),
                    "organization": str(item.organization_id),
                },
            )
            connection.execute(
                text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                {
                    "environment": item.environment_id,
                    "organization": item.organization_id,
                    "kind": "organizations",
                },
            )
            future = executor.submit(update_organization)
            assert started.wait(5)
            deadline = time.monotonic() + 10
            waiting = False
            while time.monotonic() < deadline:
                waiting = bool(
                    connection.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory' "
                            "AND NOT granted)"
                        )
                    )
                )
                if waiting:
                    break
                time.sleep(0.05)
            assert waiting and not future.done()
        response = future.result(timeout=30)
    assert response.status_code == 200, response.text
    assert response.json()["version"] == "2"


@pytest.mark.parametrize(
    ("kind", "permission"),
    [
        ("identity-mappings", "identity_mapping"),
        ("workspaces", "workspace"),
        ("credential-references", "credential_reference"),
    ],
)
def test_fr14_other_directory_exports(
    directory_environment: IdentityEnvironment,
    directory_client: TestClient,
    kind: str,
    permission: str,
) -> None:
    environment = directory_environment
    now = datetime.now(UTC)
    principal = environment.identity.principal.principal_id
    metadata = {
        "environment_id": environment.identity.environment_id,
        "organization_id": environment.identity.memberships[0].organization_id,
        "resource_id": uuid4(),
        "version": "1",
        "created_by": principal,
        "created_at": now,
        "updated_at": now,
    }
    source = {
        "source_system_id": uuid4(),
        "external_id": "SIMULATED-export-source",
        "source_version": "1",
        "source_record_ref": "urn:senly:simulation:export-source",
    }
    if kind == "identity-mappings":
        view = IdentityMappingView.model_validate(
            {
                **metadata,
                "definition": {
                    "identity_provider_id": uuid4(),
                    "external_subject": "SIMULATED-subject",
                    "employee_id": "SIMULATED-employee",
                    "display_name": "SIMULATED员工",
                    "employment_state": "Active",
                    "memberships": [],
                    "allowed_client_ids": ["senly-web-simulation"],
                    "source": source,
                },
                "principal_id": principal,
                "status": "Pending",
                "authentication_version": "1",
                "policy_version": "1",
                "tokens_valid_after": now,
                "verification_ref": None,
                "superseded_by": None,
            }
        )
    elif kind == "workspaces":
        view = WorkspaceView.model_validate(
            {
                **metadata,
                "definition": {
                    "name": "SIMULATED工作空间",
                    "owner_id": principal,
                    "team_id": uuid4(),
                    "scope_ref": uuid4(),
                    "members": [],
                    "sharing_policy_ref": uuid4(),
                    "change_policy_ref": uuid4(),
                    "reason": "SIMULATED导出验证",
                },
                "status": "Pending",
                "member_count": "0",
                "verification_ref": None,
            }
        )
    else:
        view = CredentialReferenceView.model_validate(
            {
                **metadata,
                "definition": {
                    "credential_ref": uuid4(),
                    "name": "SIMULATED凭证引用",
                    "provider_ref": uuid4(),
                    "consumer_ids": [uuid4()],
                    "owner_id": principal,
                    "purpose": "SIMULATED用途",
                    "scope_ref": uuid4(),
                    "valid_from": now - timedelta(minutes=1),
                    "valid_until": now + timedelta(days=1),
                    "rotation_policy_ref": uuid4(),
                    "retention_policy_ref": uuid4(),
                },
                "state": "Pending",
                "current_version_id": None,
                "pending_version_id": None,
                "last_rotated_at": None,
                "next_rotation_at": None,
                "verification_ref": None,
                "recovery_condition_ref": None,
                "consumer_set_snapshot_ref": None,
                "effect_receipts": [],
                "versions": [],
            }
        )
    persist_view(environment, kind, view)
    grant_directory(
        environment,
        directory_client,
        [view.resource_id],
        permission_prefix=permission,
        export_allowed=True,
    )
    response = directory_client.post(
        f"/api/v1/{kind}/export",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": f"SIMULATED-{kind}-export",
        },
        json={
            "filters": {},
            "selected_ids": [str(view.resource_id)],
            "purpose": environment.identity.grants[0].purpose,
            "expected_scope_version": "1",
        },
    )
    assert response.status_code == 202, response.text
    export = response.json()
    app = cast(FastAPI, directory_client.app)
    exports = cast(IdentityDirectoryExport, app.state.identity_exports)
    assert exports.run_once(environment.identity.environment_id, view.organization_id, uuid4())
    content = directory_client.get(f"/api/v1/{kind}/export/{export['export_id']}/content")
    assert content.status_code == 200, content.text
    assert content.json()["resource_kind"] == kind
    assert content.json()["items"][0]["document"] == view.model_dump(mode="json")


def test_fr14_directory_reads_authorized_current_scope_and_filters(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    first = seed_organization(environment, "SIMULATED区域甲")
    second = seed_organization(environment, "SIMULATED区域乙")
    grant_directory(environment, directory_client, [first.resource_id, second.resource_id])
    headers: dict[str, str] = {}
    response = directory_client.get("/api/v1/organizations", headers=headers)
    assert response.status_code == 200
    assert {row["resource_id"] for row in response.json()["items"]} == {
        str(first.resource_id),
        str(second.resource_id),
    }
    assert response.json()["next_cursor"] is None
    filtered = directory_client.get(
        "/api/v1/organizations", params={"search": "区域甲", "status": "Pending"}, headers=headers
    )
    assert filtered.status_code == 200
    assert [row["resource_id"] for row in filtered.json()["items"]] == [str(first.resource_id)]
    current = directory_client.get(
        "/api/v1/organizations/" + str(first.resource_id), headers=headers
    )
    assert current.status_code == 200
    assert current.headers["etag"] == '"1"'
    assert OrganizationView.model_validate(current.json()) == first
    assert first.status == IdentityLifecycle.Pending
    spec = directory_client.get("/openapi.json").json()
    listing = spec["paths"]["/api/v1/organizations"]["get"]
    assert {"search", "status", "kind"} <= {item["name"] for item in listing["parameters"]}
    assert listing["security"] == [{"session": []}, {"delegatedToken": []}]


def test_fr14_directory_rechecks_record_permission_and_current_policy(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    first = seed_organization(environment, "SIMULATED获准区域")
    second = seed_organization(environment, "SIMULATED未获准区域")
    grant_directory(environment, directory_client, [first.resource_id])
    headers: dict[str, str] = {}
    denied = directory_client.get(
        "/api/v1/organizations/" + str(second.resource_id), headers=headers
    )
    assert denied.status_code == 403
    listed = directory_client.get("/api/v1/organizations", headers=headers)
    assert listed.status_code == 403
    current = environment.store.read_principal(
        environment.settings.environment_id, environment.identity.principal.principal_id
    )
    assert current is not None
    environment.store.put_identity(current.model_copy(update={"policy_version": "3", "grants": ()}))
    revoked = directory_client.get(
        "/api/v1/organizations/" + str(first.resource_id), headers=headers
    )
    assert revoked.status_code == 403


def test_fr14_directory_cursor_rejects_filter_changes_and_unknown_queries(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    views = [seed_organization(environment, "SIMULATED区域" + str(index)) for index in range(3)]
    grant_directory(environment, directory_client, [view.resource_id for view in views])
    headers: dict[str, str] = {}
    first = directory_client.get("/api/v1/organizations", params={"limit": 1}, headers=headers)
    assert first.status_code == 200
    cursor = first.json()["next_cursor"]
    assert cursor is not None
    second = directory_client.get(
        "/api/v1/organizations", params={"limit": 1, "cursor": cursor}, headers=headers
    )
    assert second.status_code == 200
    assert second.json()["items"][0]["resource_id"] != first.json()["items"][0]["resource_id"]
    changed = directory_client.get(
        "/api/v1/organizations",
        params={"limit": 1, "cursor": cursor, "search": "其他"},
        headers=headers,
    )
    assert changed.status_code == 403
    unknown = directory_client.get(
        "/api/v1/organizations", params={"effective": "true"}, headers=headers
    )
    assert unknown.status_code == 422
    scope = directory_client.get("/api/v1/session").json()["current_scope"]
    reselection = directory_client.post(
        "/api/v1/session/scope",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-directory-reselection",
        },
        json={
            key: scope[key]
            for key in (
                "environment_id",
                "organization_id",
                "membership_id",
                "position_id",
                "purpose",
                "policy_version",
            )
        }
        | {"expected_scope_version": scope["scope_version"]},
    )
    assert reselection.status_code == 200
    old_scope = directory_client.get(
        "/api/v1/organizations", params={"limit": 1, "cursor": cursor}, headers=headers
    )
    assert old_scope.status_code == 403


def test_fr14_directory_requires_current_session_selection(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    first = seed_organization(environment, "SIMULATED尚未选择范围")
    grant_directory(environment, directory_client, [first.resource_id], select_scope=False)
    response = directory_client.get("/api/v1/organizations")
    assert response.status_code == 403


def test_fr14_organization_update_preserves_history_and_current_authorization(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = seed_organization(environment, "SIMULATED待更新组织")
    grant_directory(environment, directory_client, [original.resource_id], update_allowed=True)
    definition = original.definition.model_copy(update={"name": "SIMULATED更新组织"})
    headers = {
        "Origin": "https://localhost",
        "X-CSRF-Token": directory_client.cookies["senly_csrf"],
        "Idempotency-Key": "SIMULATED-update-organization",
        "If-Match": '"1"',
    }
    path = "/api/v1/organizations/" + str(original.resource_id)
    barrier = Barrier(2, timeout=15)

    def update_organization() -> httpx.Response:
        barrier.wait()
        return directory_client.patch(
            path, headers=headers, json=definition.model_dump(mode="json")
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(update_organization) for _ in range(2)]
        responses = [future.result() for future in futures]
    assert [item.status_code for item in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    response = responses[0]
    assert response.status_code == 200
    updated = OrganizationView.model_validate(response.json())
    assert updated.version == "2"
    assert updated.status == IdentityLifecycle.Pending
    assert updated.verification_ref is None
    assert updated.definition == definition
    assert updated.created_by == original.created_by and updated.created_at == original.created_at
    assert response.headers["ETag"] == '"2"'
    repeated = directory_client.patch(
        path, headers=headers, json=definition.model_dump(mode="json")
    )
    assert repeated.status_code == 200 and repeated.json() == response.json()
    conflict = directory_client.patch(
        path,
        headers=headers,
        json=definition.model_copy(update={"name": "SIMULATED冲突组织"}).model_dump(mode="json"),
    )
    assert conflict.status_code == 409
    stale = directory_client.patch(
        path,
        headers={**headers, "Idempotency-Key": "SIMULATED-stale-update"},
        json=definition.model_dump(mode="json"),
    )
    assert stale.status_code == 409
    readback = directory_client.get(path)
    assert readback.status_code == 200 and readback.json() == response.json()
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    with store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id', :scope, true)"),
            {"scope": str(original.organization_id)},
        )
        revisions = (
            connection.execute(
                text(
                    "SELECT version,payload FROM identity.managed_revision "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND resource_id=:resource ORDER BY version"
                ),
                {
                    "environment": original.environment_id,
                    "organization": original.organization_id,
                    "resource": original.resource_id,
                },
            )
            .mappings()
            .all()
        )
        assert [row["version"] for row in revisions] == [1, 2]
        assert revisions[0]["payload"] == original.model_dump(mode="json")
        assert revisions[1]["payload"] == updated.model_dump(mode="json")
        audit_count = connection.execute(
            text(
                "SELECT count(*) FROM governance.audit_event "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND object_ref=:object_ref AND object_version=2"
            ),
            {
                "environment": original.environment_id,
                "organization": original.organization_id,
                "object_ref": "urn:senly:identity:organizations:" + str(original.resource_id),
            },
        ).scalar_one()
        assert audit_count == 1
    current = store.read_principal(original.environment_id, original.created_by)
    assert current is not None
    store.put_identity(current.model_copy(update={"policy_version": "3", "grants": ()}))
    denied = directory_client.patch(path, headers=headers, json=definition.model_dump(mode="json"))
    assert denied.status_code == 403


def test_fr14_organization_update_rejects_competing_versions(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = seed_organization(environment, "SIMULATED并发组织")
    grant_directory(environment, directory_client, [original.resource_id], update_allowed=True)
    path = "/api/v1/organizations/" + str(original.resource_id)
    headers = {
        "Origin": "https://localhost",
        "X-CSRF-Token": directory_client.cookies["senly_csrf"],
        "If-Match": '"1"',
    }
    invalid = directory_client.patch(
        path,
        headers={**headers, "Idempotency-Key": "SIMULATED-invalid-version", "If-Match": "1"},
        json=original.definition.model_dump(mode="json"),
    )
    assert invalid.status_code == 422
    barrier = Barrier(2, timeout=15)

    def change(name: str) -> httpx.Response:
        barrier.wait()
        return directory_client.patch(
            path,
            headers={**headers, "Idempotency-Key": name},
            json=original.definition.model_copy(update={"name": name}).model_dump(mode="json"),
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(change, name) for name in ("SIMULATED-A", "SIMULATED-B")]
        responses = [future.result() for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response for response in responses if response.status_code == 200)
    assert winner.json()["version"] == "2"
    readback = directory_client.get(path)
    assert readback.status_code == 200 and readback.json() == winner.json()


def test_fr14_organization_creation_persists_pending_view(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = seed_organization(environment, "SIMULATED来源组织")
    grant_directory(environment, directory_client, [], create_allowed=True)
    definition = original.definition.model_copy(update={"name": "SIMULATED新增组织"})
    headers = {
        "Origin": "https://localhost",
        "X-CSRF-Token": directory_client.cookies["senly_csrf"],
        "Idempotency-Key": "SIMULATED-create-organization",
    }
    barrier = Barrier(2, timeout=15)

    def create() -> httpx.Response:
        barrier.wait()
        return directory_client.post(
            "/api/v1/organizations", headers=headers, json=definition.model_dump(mode="json")
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(create) for _ in range(2)]
        responses = [future.result() for future in futures]
    assert [item.status_code for item in responses] == [201, 201]
    assert responses[0].json() == responses[1].json()
    response = responses[0]
    assert response.status_code == 201
    created = OrganizationView.model_validate(response.json())
    assert created.definition == definition
    assert created.status == IdentityLifecycle.Pending
    assert created.verification_ref is None
    assert created.created_by == environment.identity.principal.principal_id
    repeated = directory_client.post(
        "/api/v1/organizations", headers=headers, json=definition.model_dump(mode="json")
    )
    assert repeated.status_code == 201
    assert repeated.json() == response.json()
    conflict = directory_client.post(
        "/api/v1/organizations",
        headers=headers,
        json=definition.model_copy(update={"name": "SIMULATED其他组织"}).model_dump(mode="json"),
    )
    assert conflict.status_code == 409
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    with store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id', :scope, true)"),
            {"scope": str(created.organization_id)},
        )
        row = (
            connection.execute(
                text(
                    "SELECT r.payload, v.payload AS revision, c.result_version "
                    "FROM identity.managed_resource r JOIN identity.managed_revision v "
                    "USING (environment_id,organization_id,resource_id) "
                    "JOIN identity.management_command c USING "
                    "(environment_id,organization_id,resource_id) "
                    "WHERE r.resource_id=:resource"
                ),
                {"resource": created.resource_id},
            )
            .mappings()
            .one()
        )
        assert row["payload"] == created.model_dump(mode="json")
        assert row["revision"] == row["payload"]
        assert row["result_version"] == 1
        events = (
            connection.execute(
                text(
                    "SELECT actor_id,object_version,retention_policy_id,evidence_refs "
                    "FROM governance.audit_event "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND object_ref=:object_ref"
                ),
                {
                    "environment": created.environment_id,
                    "organization": created.organization_id,
                    "object_ref": "urn:senly:identity:organizations:" + str(created.resource_id),
                },
            )
            .mappings()
            .all()
        )
        assert len(events) == 1
        assert events[0]["actor_id"] == created.created_by
        assert events[0]["object_version"] == 1
        assert events[0]["retention_policy_id"] is not None
        assert events[0]["evidence_refs"] == ["urn:senly:simulation:audit-retention"]
    current = store.read_principal(created.environment_id, created.created_by)
    assert current is not None
    read_grant = ResourceGrant.model_validate(
        {
            **current.grants[0].model_dump(),
            "grant_id": uuid4(),
            "resource_id": created.resource_id,
            "action": "organization.read",
        }
    )
    store.put_identity(
        current.model_copy(update={"policy_version": "3", "grants": (*current.grants, read_grant)})
    )
    membership = current.memberships[0]
    selected = directory_client.post(
        "/api/v1/session/scope",
        headers={**headers, "Idempotency-Key": "SIMULATED-created-read-scope"},
        json={
            "environment_id": str(current.environment_id),
            "organization_id": str(membership.organization_id),
            "membership_id": str(membership.membership_id),
            "position_id": str(membership.position_id),
            "purpose": current.grants[0].purpose,
            "policy_version": "3",
            "expected_scope_version": None,
        },
    )
    assert selected.status_code == 200
    readback = directory_client.get("/api/v1/organizations/" + str(created.resource_id))
    assert readback.status_code == 200
    assert readback.json() == response.json()
    current = store.read_principal(created.environment_id, created.created_by)
    assert current is not None
    store.put_identity(current.model_copy(update={"policy_version": "4", "grants": ()}))
    revoked = directory_client.post(
        "/api/v1/organizations", headers=headers, json=definition.model_dump(mode="json")
    )
    assert revoked.status_code == 403


def test_fr14_organization_creation_accepts_trusted_bearer_scope(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    definition = seed_organization(environment, "SIMULATED服务范围来源").definition
    grant_directory(environment, directory_client, [], create_allowed=True, select_scope=False)
    directory_client.cookies.clear()
    token = environment.token()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": "SIMULATED-bearer-create"}
    first = directory_client.post(
        "/api/v1/organizations", headers=headers, json=definition.model_dump(mode="json")
    )
    assert first.status_code == 201
    assert first.json()["created_by"] == str(environment.identity.principal.principal_id)
    repeated = directory_client.post(
        "/api/v1/organizations", headers=headers, json=definition.model_dump(mode="json")
    )
    assert repeated.status_code == 201
    assert repeated.json() == first.json()


def test_fr14_organization_creation_rejects_stale_session_scope(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    definition = seed_organization(environment, "SIMULATED范围变化来源").definition
    grant_directory(environment, directory_client, [], create_allowed=True)
    application = cast(FastAPI, directory_client.app)
    writer = cast(OrganizationService, application.state.organization_service)
    request = Request(
        {
            "type": "http",
            "headers": [
                (b"cookie", ("senly_session=" + directory_client.cookies["senly_session"]).encode())
            ],
        }
    )
    identity = writer.directory.authority.authenticate(request, None)
    scope = writer.directory.authority.session_view(identity).current_scope
    assert scope is not None and identity.session_digest is not None
    context = writer.directory.authority.authorize(
        identity,
        AccessRequest(
            environment_id=scope.environment_id,
            organization_id=scope.organization_id,
            resource_id=scope.organization_id,
            action="organization.create",
            purpose=scope.purpose,
        ),
    )
    selection = scope.model_dump(
        mode="json",
        include={
            "environment_id",
            "organization_id",
            "membership_id",
            "position_id",
            "purpose",
            "policy_version",
        },
    )
    selection["expected_scope_version"] = scope.scope_version
    changed = directory_client.post(
        "/api/v1/session/scope",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-create-scope-change",
        },
        json=selection,
    )
    assert changed.status_code == 200
    with pytest.raises(IdentityFailure) as failure:
        writer.create(context, scope, definition, "SIMULATED-stale-organization", identity)
    assert failure.value.code == "SESSION_SCOPE_CHANGED"
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    with store.transaction() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM identity.management_command WHERE client_key=:key"),
            {"key": "SIMULATED-stale-organization"},
        ).scalar_one()
    assert count == 0


def test_fr14_organization_creation_requires_current_audit_policy(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    definition = seed_organization(environment, "SIMULATED政策失效来源").definition
    grant_directory(environment, directory_client, [], create_allowed=True)
    application = cast(FastAPI, directory_client.app)
    writer = cast(OrganizationService, application.state.organization_service)
    assert isinstance(writer.policies, SimulatedRetentionPolicySource)
    writer.policies.policies.clear()
    response = directory_client.post(
        "/api/v1/organizations",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": directory_client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-missing-audit-policy",
        },
        json=definition.model_dump(mode="json"),
    )
    assert response.status_code == 503
    assert response.json()["code"] == "AUDIT_POLICY_UNAVAILABLE"
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    with store.transaction() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM identity.management_command WHERE client_key=:key"),
            {"key": "SIMULATED-missing-audit-policy"},
        ).scalar_one()
    assert count == 0


def test_fr14_mapping_region_filter_keeps_original_directory_snapshot(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    region = uuid4()
    organization = seed_organization(environment, "SIMULATED员工任职组织", region)
    now = datetime.now(UTC)
    mappings: list[IdentityMappingView] = []
    for index in range(2):
        view = IdentityMappingView.model_validate(
            {
                **organization.model_dump(),
                "resource_id": uuid4(),
                "definition": {
                    "identity_provider_id": uuid4(),
                    "external_subject": "SIMULATED-region-subject-" + str(index),
                    "employee_id": "SIMULATED-region-employee-" + str(index),
                    "display_name": "SIMULATED区域目录员工" + str(index),
                    "employment_state": "PendingActivation",
                    "memberships": [
                        {
                            "membership_id": uuid4(),
                            "organization_id": organization.resource_id,
                            "position_id": uuid4(),
                            "legal_entity_id": None,
                            "store_id": None,
                            "cost_center_id": None,
                            "role_ids": [],
                            "valid_from": now,
                            "valid_until": None,
                            "source": organization.definition.source.model_dump(),
                            "decision_ref": uuid4(),
                        }
                    ],
                    "allowed_client_ids": [environment.settings.client_id],
                    "source": organization.definition.source.model_dump(),
                },
                "principal_id": environment.identity.principal.principal_id,
                "authentication_version": "1",
                "policy_version": "1",
                "tokens_valid_after": now,
                "superseded_by": None,
            }
        )
        persist_view(environment, "identity-mappings", view)
        mappings.append(view)
    grant_directory(
        environment,
        directory_client,
        [view.resource_id for view in mappings],
        permission_prefix="identity_mapping",
    )
    first = directory_client.get(
        "/api/v1/identity-mappings", params={"region_ref": str(region), "limit": 1}
    )
    assert first.status_code == 200
    assert len(first.json()["items"]) == 1
    cursor = first.json()["next_cursor"]
    assert cursor is not None
    replacement = organization.model_copy(
        update={
            "version": "2",
            "updated_at": datetime.now(UTC),
            "definition": organization.definition.model_copy(update={"region_ref": uuid4()}),
        }
    )
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    metadata = MetaData(schema="identity")
    resource = Table("managed_resource", metadata, autoload_with=store.engine)
    revision = Table("managed_revision", metadata, autoload_with=store.engine)
    with store.transaction() as connection:
        result = connection.execute(
            update(resource)
            .where(
                resource.c.environment_id == replacement.environment_id,
                resource.c.organization_id == replacement.organization_id,
                resource.c.resource_id == replacement.resource_id,
                resource.c.version == 1,
            )
            .values(
                version=2,
                payload=replacement.model_dump(mode="json"),
                updated_at=replacement.updated_at,
            )
        )
        assert result.rowcount == 1
        connection.execute(
            insert(revision).values(
                environment_id=replacement.environment_id,
                organization_id=replacement.organization_id,
                resource_id=replacement.resource_id,
                version=2,
                payload=replacement.model_dump(mode="json"),
                actor_id=replacement.created_by,
                operation_id="SIMULATED-directory-fixture-update",
                request_hash="b" * 64,
                created_at=replacement.updated_at,
            )
        )
    second = directory_client.get(
        "/api/v1/identity-mappings",
        params={"region_ref": str(region), "limit": 1, "cursor": cursor},
    )
    assert second.status_code == 200
    assert len(second.json()["items"]) == 1
    assert second.json()["items"][0]["resource_id"] != first.json()["items"][0]["resource_id"]
    current = directory_client.get("/api/v1/identity-mappings", params={"region_ref": str(region)})
    assert current.status_code == 200
    assert current.json()["items"] == []


def test_fr14_directory_rejects_session_revoked_between_authentication_and_read(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    view = seed_organization(environment, "SIMULATED会话撤权来源")
    grant_directory(environment, directory_client, [view.resource_id])

    def revoke(identity: AuthenticatedIdentity) -> None:
        assert identity.session_digest is not None
        environment.store.revoke_session(identity.session_digest)

    AFTER_AUTHENTICATE.append(revoke)
    try:
        response = directory_client.get(f"/api/v1/organizations/{view.resource_id}")
    finally:
        AFTER_AUTHENTICATE.clear()
    assert response.status_code == 401
    assert response.json()["code"] == "SESSION_REVOKED"


def test_fr14_directory_rejects_binding_disabled_between_authentication_and_read(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    view = seed_organization(environment, "SIMULATED关联停用来源")
    grant_directory(environment, directory_client, [view.resource_id])
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    metadata = MetaData(schema="identity")
    external = Table("external_identity", metadata, autoload_with=store.engine)

    def disable(identity: AuthenticatedIdentity) -> None:
        with store.transaction() as connection:
            changed = connection.execute(
                update(external)
                .where(
                    external.c.environment_id == environment.settings.environment_id,
                    external.c.issuer == identity.issuer,
                    external.c.external_subject == identity.subject,
                )
                .values(enabled=False)
            )
            assert changed.rowcount == 1

    AFTER_AUTHENTICATE.append(disable)
    try:
        response = directory_client.get(f"/api/v1/organizations/{view.resource_id}")
    finally:
        AFTER_AUTHENTICATE.clear()
    assert response.status_code == 403
    assert response.json()["code"] == "IDENTITY_DISABLED"


def test_fr14_organization_creation_rejects_token_revoked_between_authentication_and_write(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    definition = seed_organization(environment, "SIMULATED令牌撤权来源").definition
    grant_directory(environment, directory_client, [], create_allowed=True, select_scope=False)
    application = cast(FastAPI, directory_client.app)
    writer = cast(OrganizationService, application.state.organization_service)
    authority = writer.directory.authority
    token = environment.token()
    request = Request(
        {
            "type": "http",
            "headers": [(b"authorization", ("Bearer " + token).encode())],
        }
    )
    identity = authority.authenticate(
        request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )
    record = authority.read_current(identity)
    membership = record.memberships[0]
    assert membership.membership_id is not None and membership.position_id is not None
    scope = SessionScope(
        scope_id=uuid4(),
        scope_version="1",
        environment_id=record.environment_id,
        organization_id=membership.organization_id,
        membership_id=membership.membership_id,
        position_id=membership.position_id,
        purpose=environment.identity.grants[0].purpose,
        policy_version=record.policy_version,
        selected_at=datetime.now(UTC),
        expires_at=identity.expires_at,
    )
    context = authority.authorize(
        identity,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=membership.organization_id,
            resource_id=membership.organization_id,
            action="organization.create",
            purpose=environment.identity.grants[0].purpose,
        ),
    )
    assert identity.token_id is not None
    environment.store.revoke_token(environment.settings.issuer, identity.token_id)
    with pytest.raises(IdentityFailure) as failure:
        writer.create(context, scope, definition, "SIMULATED-revoked-token", identity)
    assert failure.value.code == "TOKEN_REVOKED"
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    with store.transaction() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM identity.management_command WHERE client_key=:key"),
            {"key": "SIMULATED-revoked-token"},
        ).scalar_one()
    assert count == 0


def test_fr14_scope_read_inside_authorized_transaction_tracks_current_selection(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    application = cast(FastAPI, directory_client.app)
    service = cast(IdentityService, application.state.identity_service)
    membership = environment.identity.memberships[0]
    assert membership.membership_id is not None and membership.position_id is not None
    body = {
        "environment_id": str(environment.settings.environment_id),
        "organization_id": str(membership.organization_id),
        "membership_id": str(membership.membership_id),
        "position_id": str(membership.position_id),
        "purpose": environment.identity.grants[0].purpose,
        "policy_version": environment.identity.policy_version,
        "expected_scope_version": None,
    }
    headers = {
        "Origin": "https://localhost",
        "X-CSRF-Token": directory_client.cookies["senly_csrf"],
        "Idempotency-Key": "SIMULATED-scope-read-1",
    }
    selected = directory_client.post("/api/v1/session/scope", json=body, headers=headers)
    assert selected.status_code == 200
    assert selected.json()["current_scope"]["scope_version"] == "1"
    request = Request(
        {
            "type": "http",
            "headers": [
                (b"cookie", ("senly_session=" + directory_client.cookies["senly_session"]).encode())
            ],
        }
    )
    identity = service.authenticate(request, None)
    assert identity.session_digest is not None
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    with store.transaction() as connection:
        stored = store.read_scope_in_transaction(connection, identity.session_digest)
        assert stored is not None
        assert stored.scope_version == "1"
        assert str(stored.organization_id) == body["organization_id"]
        assert str(stored.membership_id) == body["membership_id"]
        assert str(stored.position_id) == body["position_id"]
        assert stored.purpose == body["purpose"]
        verify_scope_version(
            stored,
            SessionScopeSelectionInput.model_validate({**body, "expected_scope_version": "1"}),
        )
        assert store.read_scope_in_transaction(connection, "0" * 64) is None
    changed = directory_client.post(
        "/api/v1/session/scope",
        json={**body, "expected_scope_version": "1"},
        headers={**headers, "Idempotency-Key": "SIMULATED-scope-read-2"},
    )
    assert changed.status_code == 200
    assert changed.json()["current_scope"]["scope_version"] == "2"
    with store.transaction() as connection:
        latest = store.read_scope_in_transaction(connection, identity.session_digest)
        assert latest is not None and latest.scope_version == "2"
        with pytest.raises(IdentityFailure) as conflict:
            verify_scope_version(
                latest,
                SessionScopeSelectionInput.model_validate({**body, "expected_scope_version": "1"}),
            )
        assert conflict.value.code == "SCOPE_VERSION_CONFLICT"
        assert store.read_scope_in_transaction(connection, "f" * 64) is None
