import time
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.core_models import SessionScope
from senly.identity.directory_export import IdentityDirectoryExport, install_identity_exports
from senly.identity.errors import IdentityFailure
from senly.identity.export_manifest import EXPORT_RESULT_SCHEMA_REF
from senly.identity.management import VerificationProof
from senly.identity.models import AccessRequest, ResourceGrant
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from senly.identity.verification_sources import PostgresVerificationSource
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine, text
from starlette.testclient import TestClient

from tests.integration.identity.test_management_directory import (
    directory_client as directory_client,
)
from tests.integration.identity.test_management_directory import (
    directory_environment as directory_environment,
)
from tests.integration.identity.test_management_directory import grant_directory, seed_organization
from tests.security.test_request_identity import IdentityEnvironment


def create_export(environment: IdentityEnvironment, client: TestClient) -> dict[str, str]:
    item = seed_organization(environment, "SIMULATED导出异常检查")
    grant_directory(environment, client, [item.resource_id], export_allowed=True)
    response = client.post(
        "/api/v1/organizations/export",
        headers={
            "Origin": "https://localhost",
            "X-CSRF-Token": client.cookies["senly_csrf"],
            "Idempotency-Key": "SIMULATED-export-failure",
        },
        json={
            "filters": {},
            "selected_ids": [str(item.resource_id)],
            "purpose": environment.identity.grants[0].purpose,
            "expected_scope_version": "1",
        },
    )
    assert response.status_code == 202, response.text
    return cast(dict[str, str], response.json())


def export_service(client: TestClient) -> IdentityDirectoryExport:
    application = cast(FastAPI, client.app)
    return cast(IdentityDirectoryExport, application.state.identity_exports)


def export_row(
    exports: IdentityDirectoryExport, environment: IdentityEnvironment, export_id: UUID
) -> dict[str, object]:
    organization = environment.identity.memberships[0].organization_id
    with exports.runs.engine.begin() as connection:
        set_scope(connection, RunScope(environment.identity.environment_id, organization, uuid4()))
        row = (
            connection.execute(
                text(
                    "SELECT state,run_id,step_id,job_id,result_ref,checksum "
                    "FROM identity.directory_export WHERE environment_id=:environment "
                    "AND organization_id=:organization AND export_id=:export"
                ),
                {
                    "environment": environment.identity.environment_id,
                    "organization": organization,
                    "export": export_id,
                },
            )
            .mappings()
            .one()
        )
        return dict(row)


def test_fr14_export_request_key_reads_original_without_new_run(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = create_export(environment, directory_client)
    response = directory_client.get(
        "/api/v1/organizations/export", params={"request_key": "SIMULATED-export-failure"}
    )
    assert response.status_code == 200, response.text
    assert response.json() == original
    missing = directory_client.get(
        "/api/v1/organizations/export", params={"request_key": "SIMULATED-not-registered"}
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["code"] == "IDENTITY_EXPORT_REQUEST_UNAVAILABLE"
    exports = export_service(directory_client)
    with exports.runs.engine.begin() as connection:
        organization = environment.identity.memberships[0].organization_id
        set_scope(connection, RunScope(environment.identity.environment_id, organization, uuid4()))
        count = connection.execute(
            text(
                "SELECT count(*) FROM identity.directory_export WHERE environment_id=:environment "
                "AND organization_id=:organization AND request_key=:key"
            ),
            {
                "environment": environment.identity.environment_id,
                "organization": organization,
                "key": "SIMULATED-export-failure",
            },
        ).scalar_one()
    assert count == 1


def test_fr14_export_cancelled_run_preserves_original_job(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = create_export(environment, directory_client)
    exports = export_service(directory_client)
    run_id = UUID(original["run_id"])
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    record = store.read_principal(
        environment.identity.environment_id, environment.identity.principal.principal_id
    )
    assert record is not None
    grant = ResourceGrant.model_validate(
        {
            **record.grants[0].model_dump(),
            "grant_id": uuid4(),
            "resource_id": run_id,
            "action": "run.cancel",
        }
    )
    store.put_identity(
        record.model_copy(
            update={
                "policy_version": str(int(record.policy_version) + 1),
                "grants": (*record.grants, grant),
            }
        )
    )
    application = cast(FastAPI, directory_client.app)
    identity = cast(IdentityService, application.state.identity_service)
    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 12345)})
    authenticated = identity.authenticate(
        request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=environment.token())
    )
    context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=environment.identity.environment_id,
            organization_id=environment.identity.memberships[0].organization_id,
            resource_id=run_id,
            action="run.cancel",
            purpose=record.grants[0].purpose,
        ),
    )
    runtime_engine = create_engine(store.engine.url.set(username="senly_c03_runtime"))
    runs = RunService(
        StreamStore(runtime_engine, exports.runs.results, timedelta(hours=1)),
        exports.runs.manifests,
        mode="SIMULATED",
    )
    with runtime_engine.begin() as connection:
        scope = RunScope(context.environment_id, context.organization_id, run_id)
        set_scope(connection, scope)
        version = connection.execute(
            text(
                "SELECT version FROM runtime.run WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id"
            ),
            scope.parameters(),
        ).scalar_one()
    cancelled, changed = runs.cancel(context, run_id, version, "SIMULATED取消", "cancel-export")
    assert changed and cancelled.execution_state.value == "Cancelled"
    assert exports.run_once(context.environment_id, context.organization_id, uuid4())
    result = export_row(exports, environment, UUID(original["export_id"]))
    assert result["state"] == "Unknown"
    assert result["run_id"] == run_id and str(result["job_id"]) == original["job_id"]
    assert result["result_ref"] is None and result["checksum"] is None
    runtime_engine.dispose()


def test_fr14_export_expired_lease_does_not_run_again(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = create_export(environment, directory_client)
    exports = export_service(directory_client)
    scope = RunScope(
        environment.identity.environment_id,
        environment.identity.memberships[0].organization_id,
        UUID(original["run_id"]),
    )
    lease = exports.runs.claim_step(scope, "SIMULATED-identity-export", uuid4(), 1)
    assert lease is not None
    time.sleep(1.2)
    assert exports.run_once(scope.environment_id, scope.organization_id, uuid4())
    result = export_row(exports, environment, UUID(original["export_id"]))
    assert result["state"] == "Unknown" and result["result_ref"] is None
    assert not exports.run_once(scope.environment_id, scope.organization_id, uuid4())


def test_fr14_export_worker_rejects_revoked_authorization(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = create_export(environment, directory_client)
    exports = export_service(directory_client)
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    record = store.read_principal(
        environment.identity.environment_id, environment.identity.principal.principal_id
    )
    assert record is not None
    store.put_identity(
        record.model_copy(
            update={
                "policy_version": str(int(record.policy_version) + 1),
                "grants": tuple(
                    item for item in record.grants if item.action != "organization.export"
                ),
            }
        )
    )
    with pytest.raises(IdentityFailure):
        exports.run_once(
            environment.identity.environment_id,
            environment.identity.memberships[0].organization_id,
            uuid4(),
        )
    result = export_row(exports, environment, UUID(original["export_id"]))
    assert result["state"] == "Pending" and result["result_ref"] is None


def test_fr14_export_download_denies_another_organization(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = create_export(environment, directory_client)
    exports = export_service(directory_client)
    organization = uuid4()
    assert isinstance(exports.policies, SimulatedRetentionPolicySource)
    now = datetime.now(UTC)
    policy = RetentionPolicy(
        environment_id=environment.identity.environment_id,
        organization_id=organization,
        retention_policy_id=uuid4(),
        source_ref="urn:senly:simulation:cross-organization-audit",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
    )
    exports.policies.policies[(policy.environment_id, policy.organization_id)] = policy
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    record = store.read_principal(
        environment.identity.environment_id, environment.identity.principal.principal_id
    )
    assert record is not None
    membership = record.memberships[0].model_copy(
        update={"organization_id": organization, "membership_id": uuid4(), "position_id": uuid4()}
    )
    grants = tuple(
        ResourceGrant.model_validate(
            {
                **record.grants[0].model_dump(),
                "grant_id": uuid4(),
                "organization_id": organization,
                "resource_id": organization,
                "action": action,
            }
        )
        for action in ("organization.read", "organization.export")
    )
    store.put_identity(
        record.model_copy(
            update={
                "memberships": (*record.memberships, membership),
                "grants": (*record.grants, *grants),
                "policy_version": str(int(record.policy_version) + 1),
            }
        )
    )
    client = environment.client()
    app = cast(FastAPI, client.app)
    authority = cast(IdentityService, app.state.identity_service)
    token = environment.token()

    def authorize(request: Request, resource: UUID, action: str):
        identity = authority.authenticate(
            request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        )
        return authority.authorize(
            identity,
            AccessRequest(
                environment_id=record.environment_id,
                organization_id=organization,
                resource_id=resource,
                action=action,
                purpose=record.grants[0].purpose,
            ),
        )

    def collection(request: Request, action: str):
        return authorize(request, organization, action)

    def current_scope(request: Request) -> SessionScope:
        identity = authority.authenticate(
            request, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        )
        assert membership.membership_id is not None and membership.position_id is not None
        return SessionScope(
            scope_id=uuid4(),
            scope_version="1",
            environment_id=record.environment_id,
            organization_id=organization,
            membership_id=membership.membership_id,
            position_id=membership.position_id,
            purpose=record.grants[0].purpose,
            policy_version=str(int(record.policy_version) + 1),
            selected_at=datetime.now(UTC),
            expires_at=identity.expires_at,
        )

    install_identity_exports(app, exports, authorize, collection, current_scope)
    response = client.get(
        f"/api/v1/organizations/export/{original['export_id']}/content",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404, response.text


def test_fr14_export_download_rejects_mismatched_checksum(
    directory_environment: IdentityEnvironment, directory_client: TestClient
) -> None:
    environment = directory_environment
    original = create_export(environment, directory_client)
    exports = export_service(directory_client)
    scope = RunScope(
        environment.identity.environment_id,
        environment.identity.memberships[0].organization_id,
        UUID(original["run_id"]),
    )
    with exports.runs.engine.begin() as connection:
        set_scope(connection, scope)
        row = (
            connection.execute(
                text(
                    "SELECT * FROM identity.directory_export WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            )
            .mappings()
            .one()
        )
        content = {
            "schema_version": "1.0.0",
            "environment_id": str(scope.environment_id),
            "organization_id": str(scope.organization_id),
            "export_id": str(row["export_id"]),
            "snapshot_id": str(row["snapshot_id"]),
            "run_id": str(row["run_id"]),
            "step_id": str(row["step_id"]),
            "job_id": str(row["job_id"]),
            "scope_version": str(row["scope_version"]),
            "policy_version": str(row["policy_version"]),
            "resource_kind": row["resource_kind"],
            "filters": row["filters"],
            "selected_ids": row["selected_ids"],
            "purpose": row["purpose"],
            "as_of": row["created_at"].isoformat(),
            "generated_at": datetime.now(UTC).isoformat(),
            "items": row["items"],
        }
        result_ref = uuid4()
        exports.runs.results.save(
            connection,
            scope,
            result_ref=result_ref,
            resource_type="step_output",
            object_id=row["step_id"],
            version=1,
            schema_id=EXPORT_RESULT_SCHEMA_REF,
            schema_version="1.0.0",
            content=content,
        )
        connection.execute(
            text(
                "UPDATE identity.directory_export SET state='Ready',result_ref=:result,"
                "checksum=:checksum WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id"
            ),
            {**scope.parameters(), "result": str(result_ref), "checksum": "0" * 64},
        )
    with pytest.raises(ValueError, match="身份导出文件完整性不符"):
        directory_client.get(f"/api/v1/organizations/export/{original['export_id']}/content")


def test_fr14_verification_source_rejects_another_database(
    directory_environment: IdentityEnvironment,
) -> None:
    store = directory_environment.store
    assert isinstance(store, PostgresIdentityStore)
    other_engine = create_engine(store.engine.url.set(database="senly_other_database"))
    source = PostgresVerificationSource(other_engine, "SIMULATED")
    now = datetime.now(UTC)
    proof = VerificationProof(
        kind="organizations",
        environment_id=directory_environment.identity.environment_id,
        organization_id=directory_environment.identity.memberships[0].organization_id,
        resource_id=uuid4(),
        expected_version="1",
        source_record_ref="urn:senly:simulation:source",
        verification_profile_ref=uuid4(),
        definition_digest="a" * 64,
        verification_ref=uuid4(),
        verified_at=now,
        expires_at=now + timedelta(minutes=1),
    )
    with store.transaction() as connection:
        with pytest.raises(ValueError, match="必须使用同一数据库地址"):
            source.append(connection, proof, expected_source_version=0, revoke=False)
    other_engine.dispose()
