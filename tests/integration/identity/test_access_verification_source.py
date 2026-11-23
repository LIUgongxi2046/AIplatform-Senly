from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from senly.contracts.signing import parameter_digest
from senly.identity.access_requests import AccessProof, AccessVerificationCommand
from senly.identity.errors import IdentityFailure
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.separation import SimulatedSeparationPolicySource
from senly.identity.verification_sources import PostgresAccessVerificationSource
from senly.runtime.results import RunScope, set_scope
from sqlalchemy import text
from test_access_requests import access_client as access_client
from test_access_requests import access_environment as access_environment
from test_access_requests import (
    add_approver,
    approve,
    boundary_scope,
    create_request,
    grant,
    grant_id,
    headers,
    publish_policy,
)
from test_access_requests import separation as separation

from tests.security.test_request_identity import IdentityEnvironment


@pytest.fixture
def verification(access_environment: IdentityEnvironment) -> PostgresAccessVerificationSource:
    assert isinstance(access_environment.store, PostgresIdentityStore)
    return PostgresAccessVerificationSource(access_environment.store.engine)


def test_persisted_access_proof_is_consumed_by_formal_verification(
    access_environment: IdentityEnvironment,
    access_client: TestClient,
    separation: SimulatedSeparationPolicySource,
) -> None:
    environment = access_environment
    assert isinstance(environment.store, PostgresIdentityStore)
    principal = environment.identity.principal.principal_id
    approver, subject = add_approver(environment, [])
    organization = environment.identity.memberships[0].organization_id
    grant(environment, principal, [(organization, "resource_authorization.create")])
    created = create_request(access_client, environment, approver, "SIMULATED-access-source")
    resource = grant_id(created)
    publish_policy(separation, created)
    grant(
        environment,
        principal,
        [
            (resource, "resource_authorization.verify"),
            (resource, "resource_authorization.read"),
        ],
    )
    grant(environment, approver, [(resource, "resource_authorization.approve")])
    now = datetime.now(UTC)
    pending_command = AccessVerificationCommand(
        environment_id=environment.settings.environment_id,
        organization_id=organization,
        resource_id=resource,
        resource_version=str(created["version"]),
        source_record_ref=str(uuid4()),
        definition_digest=parameter_digest(cast(dict[str, Any], created["definition"])),
        approved_scope_ref=boundary_scope(created),
        approved_expires_at=now + timedelta(minutes=30),
        policy_version="1",
        requested_at=now,
    )
    pending_proof = AccessProof(
        environment_id=pending_command.environment_id,
        organization_id=organization,
        resource_id=resource,
        definition_digest=pending_command.definition_digest,
        verification_ref=uuid4(),
        source_check_ref=uuid4(),
        verified_at=now - timedelta(seconds=1),
        expires_at=now + timedelta(minutes=10),
    )
    source = PostgresAccessVerificationSource(environment.store.engine)
    with pytest.raises(IdentityFailure, match="批准内容已经变化"):
        with environment.store.transaction() as connection:
            source.append(
                connection, pending_command, pending_proof, expected_source_version=0, revoke=False
            )
    approved = approve(
        access_client,
        environment,
        created,
        subject,
        scope_ref=boundary_scope(created),
        expires_at=now + timedelta(minutes=30),
        key="SIMULATED-source-approved",
    )
    assert approved.status_code == 200, approved.text
    current = approved.json()
    profile, verification_ref, source_check = uuid4(), uuid4(), uuid4()
    command = AccessVerificationCommand(
        environment_id=environment.settings.environment_id,
        organization_id=organization,
        resource_id=resource,
        resource_version=current["version"],
        source_record_ref=str(profile),
        definition_digest=parameter_digest(current["definition"]),
        approved_scope_ref=UUID(current["approved_scope_ref"]),
        approved_expires_at=datetime.fromisoformat(current["approved_expires_at"]),
        policy_version=current["policy_version"],
        requested_at=now,
    )
    proof = AccessProof(
        environment_id=command.environment_id,
        organization_id=organization,
        resource_id=resource,
        definition_digest=command.definition_digest,
        verification_ref=verification_ref,
        source_check_ref=source_check,
        verified_at=now - timedelta(seconds=1),
        expires_at=now + timedelta(minutes=10),
    )
    with pytest.raises(IdentityFailure, match="不可用"):
        source.verify(command)
    with pytest.raises(IdentityFailure, match="变化或失效"):
        with environment.store.transaction() as connection:
            source.append(
                connection,
                command,
                proof.model_copy(update={"expires_at": now - timedelta(seconds=1)}),
                expected_source_version=0,
                revoke=False,
            )
    with pytest.raises(IdentityFailure, match="批准内容已经变化"):
        with environment.store.transaction() as connection:
            source.append(
                connection,
                command.model_copy(update={"approved_scope_ref": uuid4()}),
                proof,
                expected_source_version=0,
                revoke=False,
            )
    with environment.store.transaction() as connection:
        source.append(connection, command, proof, expected_source_version=0, revoke=False)
    verified = source.verify(command)
    with pytest.raises(IdentityFailure, match="版本已经变化"):
        with environment.store.transaction() as connection:
            source.append(connection, command, proof, expected_source_version=0, revoke=False)
    for changed in (
        {"definition_digest": "changed"},
        {"approved_scope_ref": uuid4()},
        {"policy_version": "999"},
        {"resource_version": "999"},
        {"approved_expires_at": now + timedelta(minutes=20)},
    ):
        with pytest.raises(IdentityFailure, match="变化或失效"):
            source.verify(command.model_copy(update=changed))
    with environment.store.transaction() as connection:
        source.append(connection, command, proof, expected_source_version=1, revoke=True)
    with pytest.raises(IdentityFailure, match="不可用"):
        source.verify(command)
    with environment.store.transaction() as connection:
        source.append(connection, command, proof, expected_source_version=2, revoke=False)
    with pytest.raises(IdentityFailure, match="版本已经变化"):
        with environment.store.transaction() as connection:
            source.revalidate(connection, command, verified)
    verify_headers = {
        **headers(environment),
        "If-Match": f'"{current["version"]}"',
        "Idempotency-Key": "SIMULATED-source-lock-revoke",
    }
    verify_json = {
        "grant_id": str(resource),
        "request_version": current["version"],
        "profile_ref": str(profile),
        "scope_ref": current["approved_scope_ref"],
    }
    with ThreadPoolExecutor(max_workers=1) as executor:
        with environment.store.transaction() as connection:
            set_scope(connection, RunScope(command.environment_id, organization, resource))
            connection.execute(
                text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
                {
                    "environment": command.environment_id,
                    "organization": organization,
                    "kind": "resource-authorizations",
                },
            )
            waiting = executor.submit(
                access_client.post,
                f"/api/v1/resource-authorizations/{resource}/verify",
                headers=verify_headers,
                json=verify_json,
            )
            deadline = monotonic() + 10
            blocked = 0
            while monotonic() < deadline:
                blocked = connection.execute(
                    text("SELECT count(*) FROM pg_locks WHERE NOT granted AND locktype='advisory'")
                ).scalar_one()
                if blocked:
                    break
                sleep(0.02)
            assert blocked
            source.append(connection, command, proof, expected_source_version=3, revoke=True)
        rejected = waiting.result(timeout=10)
    assert rejected.status_code == 503, rejected.text
    with environment.store.transaction() as connection:
        source.append(connection, command, proof, expected_source_version=4, revoke=False)
    expiring = proof.model_copy(update={"expires_at": datetime.now(UTC) + timedelta(seconds=5)})
    with environment.store.transaction() as connection:
        source.append(connection, command, expiring, expected_source_version=5, revoke=False)
    verify_headers["Idempotency-Key"] = "SIMULATED-source-lock-expiry"
    with ThreadPoolExecutor(max_workers=1) as executor:
        with environment.store.transaction() as connection:
            set_scope(connection, RunScope(command.environment_id, organization, resource))
            connection.execute(
                text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
                {
                    "environment": command.environment_id,
                    "organization": organization,
                    "kind": "resource-authorizations",
                },
            )
            waiting = executor.submit(
                access_client.post,
                f"/api/v1/resource-authorizations/{resource}/verify",
                headers=verify_headers,
                json=verify_json,
            )
            deadline = monotonic() + 4
            blocked = 0
            while monotonic() < deadline:
                blocked = connection.execute(
                    text("SELECT count(*) FROM pg_locks WHERE NOT granted AND locktype='advisory'")
                ).scalar_one()
                if blocked:
                    break
                sleep(0.02)
            assert blocked
            while datetime.now(UTC) < expiring.expires_at:
                sleep(0.02)
        expired = waiting.result(timeout=10)
    assert expired.status_code == 503, expired.text
    with environment.store.transaction() as connection:
        source.append(connection, command, proof, expected_source_version=6, revoke=False)
    response = access_client.post(
        f"/api/v1/resource-authorizations/{resource}/verify",
        headers={
            **headers(environment),
            "If-Match": f'"{current["version"]}"',
            "Idempotency-Key": "SIMULATED-source-verify",
        },
        json={
            "grant_id": str(resource),
            "request_version": current["version"],
            "profile_ref": str(profile),
            "scope_ref": current["approved_scope_ref"],
        },
    )
    assert response.status_code == 202, response.text
    assert response.json()["verification_ref"] == str(verification_ref)
    assert response.json()["source_check_ref"] == str(source_check)
    reread = access_client.get(
        f"/api/v1/resource-authorizations/{resource}",
        headers=headers(environment),
    )
    assert reread.status_code == 200, reread.text
    assert reread.json()["verification_ref"] == str(verification_ref)
    assert reread.json()["verification_state"] == "Passed"
