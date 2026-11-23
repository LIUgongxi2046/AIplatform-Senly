import json
import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from joserfc.jwk import RSAKey
from pydantic import HttpUrl, SecretStr
from senly.contracts.core_models import SessionScope
from senly.contracts.identity_models import (
    AllowedClientId,
    AuthorizationRoleDefinition,
    CredentialReferenceDefinition,
    IdentityLifecycle,
    IdentitySource,
    OrganizationDefinition,
    OrganizationKind,
    OrganizationView,
    ServiceIdentityDefinition,
    WorkspaceDefinition,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditStore
from senly.identity.access_consumers import ServiceConsumerSource
from senly.identity.access_requests import (
    AccessRequestService,
    SimulatedAccessVerificationSource,
    install_access_requests,
)
from senly.identity.directory import IdentityDirectory, install_identity_directory
from senly.identity.errors import IdentityFailure
from senly.identity.management import (
    VerificationProof,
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
from senly.identity.separation import SimulatedSeparationPolicySource
from senly.identity.service import IdentityService
from senly.identity.verification_sources import PostgresVerificationSource
from senly.runtime.cursors import CursorCodec
from sqlalchemy import MetaData, Table, create_engine, insert, text
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient

from tests.security.test_request_identity import (
    IdentityEnvironment,
    create_environment,
)


class LifecycleEnvironment:
    def __init__(self, environment: IdentityEnvironment, client: TestClient) -> None:
        self.environment = environment
        self.client = client
        store = environment.store
        assert isinstance(store, PostgresIdentityStore)
        self.store: PostgresIdentityStore = store
        self.token = environment.token()
        self.verification: PostgresVerificationSource

    def headers(self, key: str | None = None, version: str | None = None) -> dict[str, str]:
        values = {"Authorization": "Bearer " + self.token}
        if key is not None:
            values["Idempotency-Key"] = key
        if version is not None:
            values["If-Match"] = '"' + version + '"'
        return values

    def grant(self, actions: list[str], resource_id: UUID | None = None) -> None:
        record = self.store.read_principal(
            self.environment.settings.environment_id,
            self.environment.identity.principal.principal_id,
        )
        assert record is not None
        now = datetime.now(UTC)
        target = resource_id or record.memberships[0].organization_id
        grants = tuple(
            ResourceGrant(
                environment_id=record.environment_id,
                organization_id=record.memberships[0].organization_id,
                resource_id=target,
                action=action,
                purpose=record.grants[0].purpose,
                grant_id=uuid4(),
                valid_from=now - timedelta(minutes=1),
                valid_until=now + timedelta(hours=1),
                revoked_at=None,
                approval_ref=uuid4(),
            )
            for action in actions
        )
        self.store.put_identity(
            record.model_copy(
                update={
                    "grants": (*record.grants, *grants),
                    "policy_version": str(int(record.policy_version) + 1),
                }
            )
        )


@pytest.fixture
def lifecycle() -> Iterator[LifecycleEnvironment]:
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    web_origin = os.environ.get("SENLY_T14_BROWSER_ORIGIN", "https://localhost")
    environment_source = create_environment(
        key, use_postgres=True,
        web_origin=web_origin,
    )
    environment = next(environment_source)
    if os.environ.get("SENLY_T14_BROWSER_OUTPUT"):
        environment.settings = environment.settings.model_copy(update={
            "authorization_endpoint": HttpUrl(web_origin.rstrip("/") + "/__simulation/authorize"),
        })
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
    application = client.app
    assert isinstance(application, FastAPI)
    service = application.state.identity_service
    assert isinstance(service, IdentityService)
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    scope_id = uuid4()
    now = datetime.now(UTC)

    def authenticate(request: Request) -> AuthenticatedIdentity:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        return service.authenticate(request, credentials)

    def authorize(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
        identity = authenticate(request)
        record = service.read_current(identity)
        membership = record.memberships[0]
        return service.authorize(
            identity,
            AccessRequest(
                environment_id=record.environment_id,
                organization_id=membership.organization_id,
                resource_id=resource_id,
                action=action,
                purpose=record.grants[0].purpose,
            ),
        )

    def collection_authority(request: Request, action: str) -> TrustedExecutionContext:
        identity = authenticate(request)
        record = service.read_current(identity)
        membership = record.memberships[0]
        return service.authorize(
            identity,
            AccessRequest(
                environment_id=record.environment_id,
                organization_id=membership.organization_id,
                resource_id=membership.organization_id,
                action=action,
                purpose=record.grants[0].purpose,
            ),
        )

    def current_scope(request: Request) -> SessionScope:
        identity = authenticate(request)
        if identity.transport == "SESSION":
            result = service.session_view(identity).current_scope
            assert result is not None
            return result
        record = service.read_current(identity)
        membership = record.memberships[0]
        assert membership.membership_id is not None and membership.position_id is not None
        return SessionScope(
            scope_id=scope_id,
            scope_version="1",
            environment_id=record.environment_id,
            organization_id=membership.organization_id,
            membership_id=membership.membership_id,
            position_id=membership.position_id,
            purpose=record.grants[0].purpose,
            policy_version=record.policy_version,
            selected_at=now,
            expires_at=identity.expires_at,
        )

    directory = IdentityDirectory(store, service, schemas, catalog)
    application.state.identity_directory = directory
    install_identity_directory(
        application,
        directory,
        authorize,
        collection_authority,
        CursorCodec(SecretStr(str(uuid4())), 3600),
        current_scope,
    )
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
    audit = AuditStore(schemas)
    verification = PostgresVerificationSource(store.engine, "SIMULATED")
    install_organizations(
        application,
        OrganizationService(directory, audit, policies),
        collection_authority,
        current_scope,
        authorize,
        verification=verification,
    )
    access = AccessRequestService(
        directory,
        audit,
        policies,
        SimulatedAccessVerificationSource(()),
        SimulatedSeparationPolicySource(),
    )
    install_access_requests(application, access, collection_authority, current_scope, authorize)
    state = LifecycleEnvironment(environment, client)
    state.verification = verification
    yield state
    state.store.engine.dispose()


def source() -> IdentitySource:
    now = datetime.now(UTC)
    return IdentitySource(
        source_system_id=uuid4(),
        external_id="SIMULATED-FR14-" + str(uuid4()),
        source_version="SIMULATED-v1",
        source_record_ref="urn:senly:simulation:fr14:" + str(now.timestamp()),
    )


def role_definition() -> AuthorizationRoleDefinition:
    return AuthorizationRoleDefinition(
        name="SIMULATED门店运营角色",
        owner_id=uuid4(),
        permission_set_ref=uuid4(),
        separation_policy_ref=uuid4(),
        grantable_scope_ref=uuid4(),
        definition_revision="1",
        reason="SIMULATED角色职责范围确认",
    )


def service_definition() -> ServiceIdentityDefinition:
    now = datetime.now(UTC)
    return ServiceIdentityDefinition(
        name="SIMULATED日报计划执行身份",
        external_subject="svc-daily-report-" + str(uuid4()),
        identity_provider_id=uuid4(),
        department_id=uuid4(),
        responsible_employee_id=uuid4(),
        cost_center_id=uuid4(),
        budget_scope_id=uuid4(),
        purpose="SIMULATED已授权计划任务执行",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(days=30),
        allowed_client_ids=[AllowedClientId(root="senly-web-simulation")],
        scope_ref=uuid4(),
        source=source(),
        approval_ref=uuid4(),
    )


def credential_definition() -> CredentialReferenceDefinition:
    now = datetime.now(UTC)
    return CredentialReferenceDefinition(
        credential_ref=uuid4(),
        name="SIMULATED模型服务凭证",
        provider_ref=uuid4(),
        consumer_ids=[uuid4()],
        owner_id=uuid4(),
        purpose="SIMULATED模型调用",
        scope_ref=uuid4(),
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(days=30),
        rotation_policy_ref=uuid4(),
        retention_policy_ref=uuid4(),
    )


def state_input(version: str) -> dict[str, object]:
    return {
        "expected_version": version,
        "decision_ref": str(uuid4()),
        "reason": "SIMULATED管理动作",
        "evidence_refs": ["urn:senly:simulation:fr14:evidence"],
    }


def test_fr14_role_create_approve_disable_and_history(lifecycle: LifecycleEnvironment) -> None:
    session = lifecycle.client.get("/api/v1/session", headers=lifecycle.headers())
    assert session.status_code == 200, session.text
    lifecycle.grant(["authorization_role.create", "authorization_role.read"])
    created = lifecycle.client.post(
        "/api/v1/authorization-roles",
        json=role_definition().model_dump(mode="json"),
        headers=lifecycle.headers(key="role-create-1"),
    )
    assert created.status_code == 201, created.text
    role = created.json()
    assert role["status"] == "Pending"
    lifecycle.grant(
        [
            "authorization_role.read",
            "authorization_role.approve",
            "authorization_role.disable",
            "authorization_role.history",
        ],
        UUID(role["resource_id"]),
    )
    approved = lifecycle.client.post(
        f"/api/v1/authorization-roles/{role['resource_id']}/approve",
        json=state_input("1"),
        headers=lifecycle.headers(key="role-approve-1", version="1"),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "Active"
    disabled = lifecycle.client.post(
        f"/api/v1/authorization-roles/{role['resource_id']}/disable",
        json=state_input("2"),
        headers=lifecycle.headers(key="role-disable-1", version="2"),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "Disabled"
    history = lifecycle.client.get(
        f"/api/v1/authorization-roles/{role['resource_id']}/history",
        headers=lifecycle.headers(),
    )
    assert history.status_code == 200, history.text
    events = [item["event_type"] for item in history.json()["items"]]
    assert events[:3] == [
        "authorization_role.disable",
        "authorization_role.approve",
        "authorization_role.create",
    ]


def test_fr14_injected_verification_source(lifecycle: LifecycleEnvironment) -> None:
    lifecycle.grant(["service_identity.create"])
    definition = service_definition()
    created = lifecycle.client.post(
        "/api/v1/service-identities",
        json=definition.model_dump(mode="json"),
        headers=lifecycle.headers(key="injected-create"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    resource_id = UUID(view["resource_id"])
    lifecycle.grant(["service_identity.verify"], resource_id)
    profile = uuid4()
    now = datetime.now(UTC)
    proof = VerificationProof(
        kind="service-identities",
        environment_id=lifecycle.environment.settings.environment_id,
        organization_id=lifecycle.environment.identity.memberships[0].organization_id,
        resource_id=resource_id,
        expected_version="1",
        source_record_ref=definition.source.source_record_ref,
        verification_profile_ref=profile,
        definition_digest=parameter_digest(view["definition"]),
        verification_ref=uuid4(),
        verified_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=10),
    )
    with lifecycle.store.transaction() as connection:
        lifecycle.verification.append(connection, proof, expected_source_version=0, revoke=False)
    response = lifecycle.client.post(
        f"/api/v1/service-identities/{resource_id}/verify",
        json={
            "expected_version": "1",
            "source_record_ref": proof.source_record_ref,
            "verification_profile_ref": str(profile),
            "reason": "SIMULATED核查",
        },
        headers=lifecycle.headers(key="injected-verify", version="1"),
    )
    assert response.status_code == 202, response.text
    assert response.json()["verification_ref"] == str(proof.verification_ref)
    lifecycle.grant(
        ["service_identity.read", "service_identity.revoke", "service_identity.delegate"],
        resource_id,
    )
    application = lifecycle.client.app
    assert isinstance(application, FastAPI)
    authority = application.state.identity_service
    assert isinstance(authority, IdentityService)
    directory = application.state.identity_directory
    assert isinstance(directory, IdentityDirectory)
    authenticated = authority.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=lifecycle.token),
    )
    record = authority.read_current(authenticated)
    context = authority.authorize(
        authenticated,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=record.memberships[0].organization_id,
            resource_id=resource_id,
            action="service_identity.read",
            purpose=record.grants[0].purpose,
        ),
    )
    consumer = ServiceConsumerSource(directory)
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(context.organization_id)},
        )
        accepted = consumer.read(
            connection,
            context,
            authenticated,
            resource_id,
            definition.purpose,
            now,
            now + timedelta(minutes=5),
        )
        assert accepted.principal_id == UUID(view["principal_id"])
        with pytest.raises(IdentityFailure) as invalid_purpose:
            consumer.read(
                connection,
                context,
                authenticated,
                resource_id,
                "SIMULATED其他用途",
                now,
                now + timedelta(minutes=5),
            )
        assert invalid_purpose.value.code == "SERVICE_CONSUMER_DENIED"
        with pytest.raises(IdentityFailure) as invalid_period:
            consumer.read(
                connection,
                context,
                authenticated,
                resource_id,
                definition.purpose,
                now,
                definition.valid_until + timedelta(seconds=1),
            )
        assert invalid_period.value.code == "SERVICE_CONSUMER_DENIED"
    service_principal = lifecycle.store.read_principal(
        context.environment_id, UUID(view["principal_id"])
    )
    assert service_principal is not None
    tooling = create_engine(
        lifecycle.store.engine.url.set(username="senly_tooling"), hide_parameters=True
    )
    with tooling.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        )
        assert not connection.scalar(
            text("SELECT has_table_privilege(current_user,'identity.principal','UPDATE')")
        )
        assert (
            consumer.read(
                connection,
                context,
                authenticated,
                resource_id,
                definition.purpose,
                now,
                now + timedelta(minutes=5),
            ).principal_id
            == service_principal.principal.principal_id
        )
        with pytest.raises(DBAPIError) as waiting, lifecycle.store.transaction() as writer:
            writer.execute(text("SET LOCAL lock_timeout = '200ms'"))
            lifecycle.store.put_identity_in_transaction(
                writer,
                service_principal.model_copy(
                    update={
                        "enabled": False,
                        "policy_version": str(int(service_principal.policy_version) + 1),
                    }
                ),
            )
        assert getattr(waiting.value.orig, "sqlstate", None) == "55P03"
    tooling.dispose()
    current_record = authority.read_current(authenticated)
    lifecycle.store.put_identity(
        current_record.model_copy(
            update={
                "grants": tuple(
                    grant
                    for grant in current_record.grants
                    if not (
                        grant.resource_id == resource_id and grant.action == "service_identity.read"
                    )
                ),
                "policy_version": str(int(current_record.policy_version) + 1),
            }
        )
    )
    with pytest.raises(IdentityFailure), lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(context.organization_id)},
        )
        consumer.read(
            connection,
            context,
            authenticated,
            resource_id,
            definition.purpose,
            now,
            now + timedelta(minutes=5),
        )
    lifecycle.grant(["service_identity.read"], resource_id)
    context = authority.authorize(
        authenticated,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            resource_id=resource_id,
            action="service_identity.read",
            purpose=context.purpose,
        ),
    )
    target = uuid4()
    original = authority.read_current(authenticated)
    initiator_id = uuid4()
    membership = original.memberships[0].model_copy(update={"membership_id": uuid4()})
    initiator = original.model_copy(
        update={
            "subject": "SIMULATED-delegation-" + str(uuid4()),
            "principal": original.principal.model_copy(update={"principal_id": initiator_id}),
            "authentication_version": "1",
            "memberships": (membership,),
            "grants": (
                ResourceGrant(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=target,
                    action="knowledge.read",
                    purpose=definition.purpose,
                    grant_id=uuid4(),
                    valid_from=now - timedelta(minutes=1),
                    valid_until=now + timedelta(hours=1),
                    revoked_at=None,
                    approval_ref=uuid4(),
                ),
            ),
            "policy_version": "1",
        }
    )
    lifecycle.store.put_identity(initiator)
    initiator = initiator.model_copy(update={"authentication_version": "3", "policy_version": "2"})
    lifecycle.store.put_identity(initiator)
    delegation_input = {
        "expected_version": "2",
        "initiator_id": str(initiator_id),
        "resource_ids": [str(target)],
        "actions": ["knowledge.read"],
        "scope_ref": str(definition.scope_ref),
        "purpose": definition.purpose,
        "valid_from": now.isoformat(),
        "valid_until": (now + timedelta(minutes=5)).isoformat(),
        "approval_ref": str(uuid4()),
        "reason": "SIMULATED服务委托",
    }
    for key, change in (
        ("missing", {"initiator_id": str(uuid4())}),
        ("purpose", {"purpose": "SIMULATED其他用途"}),
        ("resource", {"resource_ids": [str(uuid4())]}),
        ("scope", {"scope_ref": str(uuid4())}),
    ):
        denied = lifecycle.client.post(
            f"/api/v1/service-identities/{resource_id}/delegate",
            json={**delegation_input, **change},
            headers=lifecycle.headers(key=f"consumer-delegate-{key}", version="2"),
        )
        assert denied.status_code in (403, 409), denied.text
    for key, change in (
        ("disabled", {"enabled": False}),
        (
            "membership",
            {"memberships": (membership.model_copy(update={"organization_id": uuid4()}),)},
        ),
        ("grant", {"grants": (initiator.grants[0].model_copy(update={"revoked_at": now}),)}),
    ):
        current_initiator = lifecycle.store.read_principal(context.environment_id, initiator_id)
        assert current_initiator is not None
        lifecycle.store.put_identity(
            current_initiator.model_copy(
                update={**change, "policy_version": str(int(current_initiator.policy_version) + 1)}
            )
        )
        denied = lifecycle.client.post(
            f"/api/v1/service-identities/{resource_id}/delegate",
            json=delegation_input,
            headers=lifecycle.headers(key=f"consumer-delegate-{key}", version="2"),
        )
        assert denied.status_code == 403, denied.text
        current_initiator = lifecycle.store.read_principal(context.environment_id, initiator_id)
        assert current_initiator is not None
        lifecycle.store.put_identity(
            initiator.model_copy(
                update={"policy_version": str(int(current_initiator.policy_version) + 1)}
            )
        )
    delegated = lifecycle.client.post(
        f"/api/v1/service-identities/{resource_id}/delegate",
        json=delegation_input,
        headers=lifecycle.headers(key="consumer-delegate-valid", version="2"),
    )
    assert delegated.status_code == 200, delegated.text
    assert delegated.json()["delegations"][-1]["initiator_authentication_version"] == "3"
    assert delegated.json()["delegations"][-1]["granted_by"] == str(context.executor_id)
    persisted = lifecycle.store.read_principal(context.environment_id, UUID(view["principal_id"]))
    assert persisted is not None
    actual = persisted.delegations[-1]
    assert (actual.initiator_id, actual.initiator_issuer, actual.initiator_subject) == (
        initiator_id,
        initiator.issuer,
        initiator.subject,
    )
    assert actual.initiator_authentication_version == "3"
    service_grant = initiator.grants[0].model_copy(update={"grant_id": uuid4()})
    lifecycle.store.put_identity(
        persisted.model_copy(
            update={
                "grants": (*persisted.grants, service_grant),
                "policy_version": str(int(persisted.policy_version) + 1),
            }
        )
    )
    service_identity = authority.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=lifecycle.environment.token(sub=definition.external_subject),
        ),
    )
    delegated_access = AccessRequest(
        environment_id=context.environment_id,
        organization_id=context.organization_id,
        resource_id=target,
        action="knowledge.read",
        purpose=definition.purpose,
        delegation_id=actual.delegation_id,
    )
    assert authority.authorize(service_identity, delegated_access).initiator_id == initiator_id
    current_initiator = lifecycle.store.read_principal(context.environment_id, initiator_id)
    assert current_initiator is not None
    lifecycle.store.put_identity(
        current_initiator.model_copy(
            update={
                "authentication_version": "4",
                "policy_version": str(int(current_initiator.policy_version) + 1),
            }
        )
    )
    with pytest.raises(IdentityFailure) as invalidated:
        authority.authorize(service_identity, delegated_access)
    assert invalidated.value.code == "INITIATOR_DENIED"
    revoked = lifecycle.client.post(
        f"/api/v1/service-identities/{resource_id}/revoke",
        json=state_input("3"),
        headers=lifecycle.headers(key="consumer-revoke", version="3"),
    )
    assert revoked.status_code == 200, revoked.text
    with pytest.raises(IdentityFailure), lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(context.organization_id)},
        )
        consumer.read(
            connection,
            context,
            authenticated,
            resource_id,
            definition.purpose,
            now,
            now + timedelta(minutes=5),
        )


def test_fr14_verification_expires_while_waiting_for_directory_lock(
    lifecycle: LifecycleEnvironment,
) -> None:
    lifecycle.grant(["service_identity.create"])
    definition = service_definition()
    created = lifecycle.client.post(
        "/api/v1/service-identities",
        json=definition.model_dump(mode="json"),
        headers=lifecycle.headers(key="expiring-create"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    resource_id = UUID(view["resource_id"])
    lifecycle.grant(["service_identity.verify"], resource_id)
    now = datetime.now(UTC)
    proof = VerificationProof(
        kind="service-identities",
        environment_id=lifecycle.environment.settings.environment_id,
        organization_id=lifecycle.environment.identity.memberships[0].organization_id,
        resource_id=resource_id,
        expected_version="1",
        source_record_ref=definition.source.source_record_ref,
        verification_profile_ref=uuid4(),
        definition_digest=parameter_digest(view["definition"]),
        verification_ref=uuid4(),
        verified_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(seconds=10),
    )
    with lifecycle.store.transaction() as connection:
        lifecycle.verification.append(connection, proof, expected_source_version=0, revoke=False)
    engine = create_engine(lifecycle.store.engine.url.set(username="senly_identity_export"))
    started = Event()

    def verify() -> int:
        started.set()
        response = lifecycle.client.post(
            f"/api/v1/service-identities/{resource_id}/verify",
            json={
                "expected_version": "1",
                "source_record_ref": proof.source_record_ref,
                "verification_profile_ref": str(proof.verification_profile_ref),
                "reason": "SIMULATED核查过期",
            },
            headers=lifecycle.headers(key="expiring-verify", version="1"),
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=1) as executor:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true), "
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(proof.environment_id),
                    "organization": str(proof.organization_id),
                },
            )
            connection.execute(
                text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                {
                    "environment": proof.environment_id,
                    "organization": proof.organization_id,
                    "kind": proof.kind,
                },
            )
            future = executor.submit(verify)
            assert started.wait(5)
            deadline = time.monotonic() + 4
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
            remaining = (proof.expires_at - datetime.now(UTC)).total_seconds()
            if remaining > 0:
                time.sleep(remaining + 0.1)
        assert future.result(timeout=30) == 503
    engine.dispose()


@pytest.mark.parametrize("change", ["update", "revoke"])
def test_fr14_verification_rechecks_source_after_wait(
    lifecycle: LifecycleEnvironment, change: str
) -> None:
    lifecycle.grant(["service_identity.create"])
    definition = service_definition()
    created = lifecycle.client.post(
        "/api/v1/service-identities",
        json=definition.model_dump(mode="json"),
        headers=lifecycle.headers(key="source-change-create"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    resource_id = UUID(view["resource_id"])
    lifecycle.grant(["service_identity.verify"], resource_id)
    now = datetime.now(UTC)
    proof = VerificationProof(
        kind="service-identities",
        environment_id=lifecycle.environment.settings.environment_id,
        organization_id=lifecycle.environment.identity.memberships[0].organization_id,
        resource_id=resource_id,
        expected_version="1",
        source_record_ref=definition.source.source_record_ref,
        verification_profile_ref=uuid4(),
        definition_digest=parameter_digest(view["definition"]),
        verification_ref=uuid4(),
        verified_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=10),
    )
    with lifecycle.store.transaction() as connection:
        lifecycle.verification.append(connection, proof, expected_source_version=0, revoke=False)
    started = Event()

    def verify() -> int:
        started.set()
        response = lifecycle.client.post(
            f"/api/v1/service-identities/{resource_id}/verify",
            json={
                "expected_version": "1",
                "source_record_ref": proof.source_record_ref,
                "verification_profile_ref": str(proof.verification_profile_ref),
                "reason": "SIMULATED来源变化核查",
            },
            headers=lifecycle.headers(key="source-change-verify", version="1"),
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=1) as executor:
        with lifecycle.store.transaction() as connection:
            connection.execute(
                text("SELECT set_config('senly.organization_id',:organization,true)"),
                {"organization": str(proof.organization_id)},
            )
            connection.execute(
                text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
                {
                    "environment": proof.environment_id,
                    "organization": proof.organization_id,
                    "kind": proof.kind,
                },
            )
            future = executor.submit(verify)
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
            replacement = (
                proof
                if change == "revoke"
                else proof.model_copy(update={"verification_ref": uuid4()})
            )
            lifecycle.verification.append(
                connection, replacement, expected_source_version=1, revoke=change == "revoke"
            )
        assert future.result(timeout=30) == 503


def test_fr14_service_identity_lifecycle(lifecycle: LifecycleEnvironment) -> None:
    lifecycle.grant(["service_identity.create", "service_identity.read"])
    definition = service_definition()
    created = lifecycle.client.post(
        "/api/v1/service-identities",
        json=definition.model_dump(mode="json"),
        headers=lifecycle.headers(key="service-create-1"),
    )
    assert created.status_code == 201, created.text
    service_view = created.json()
    resource_id = UUID(service_view["resource_id"])
    lifecycle.grant(
        [
            "service_identity.read",
            "service_identity.verify",
            "service_identity.delegate",
            "service_identity.revoke",
        ],
        resource_id,
    )
    verified = lifecycle.client.post(
        f"/api/v1/service-identities/{resource_id}/verify",
        json={
            "expected_version": "1",
            "source_record_ref": definition.source.source_record_ref,
            "verification_profile_ref": str(uuid4()),
            "reason": "SIMULATED服务身份核查",
        },
        headers=lifecycle.headers(key="service-verify-1", version="1"),
    )
    assert verified.status_code == 503, verified.text
    assert verified.json()["code"] == "IDENTITY_VERIFICATION_UNAVAILABLE"
    delegated = lifecycle.client.post(
        f"/api/v1/service-identities/{resource_id}/delegate",
        json={
            "expected_version": "1",
            "initiator_id": str(uuid4()),
            "resource_ids": [str(uuid4())],
            "actions": ["knowledge.read"],
            "scope_ref": str(uuid4()),
            "purpose": "SIMULATED委托执行",
            "valid_from": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
            "valid_until": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
            "approval_ref": str(uuid4()),
            "reason": "SIMULATED服务委托",
        },
        headers=lifecycle.headers(key="service-delegate-1", version="1"),
    )
    assert delegated.status_code == 409, delegated.text
    revoked = lifecycle.client.post(
        f"/api/v1/service-identities/{resource_id}/revoke",
        json=state_input("1"),
        headers=lifecycle.headers(key="service-revoke-1", version="1"),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "Revoked"


def test_fr14_credential_reference_rotation_and_revocation(
    lifecycle: LifecycleEnvironment,
) -> None:
    lifecycle.grant(["credential_reference.create", "credential_reference.read"])
    definition = credential_definition()
    created = lifecycle.client.post(
        "/api/v1/credential-references",
        json=definition.model_dump(mode="json"),
        headers=lifecycle.headers(key="credential-create-1"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    resource_id = UUID(view["resource_id"])
    lifecycle.grant(
        [
            "credential_reference.read",
            "credential_reference.rotate",
            "credential_reference.verify",
            "credential_reference.revoke",
            "credential_reference.history",
        ],
        resource_id,
    )
    target_version_id = uuid4()
    rotated = lifecycle.client.post(
        f"/api/v1/credential-references/{resource_id}/rotate",
        json={
            "expected_version": "1",
            "current_version_id": None,
            "target_version_id": str(target_version_id),
            "verification_task_ref": str(uuid4()),
            "recovery_condition_ref": str(uuid4()),
            "decision_ref": str(uuid4()),
            "reason": "SIMULATED凭据轮换",
        },
        headers=lifecycle.headers(key="credential-rotate-1", version="1"),
    )
    assert rotated.status_code == 202, rotated.text
    assert rotated.json()["state"] == "RotationPending"
    verified = lifecycle.client.post(
        f"/api/v1/credential-references/{resource_id}/verify",
        json={
            "expected_version": "2",
            "target_version_id": str(target_version_id),
            "verification_task_ref": str(uuid4()),
            "authentication_profile_ref": str(uuid4()),
            "organization_scope_ref": str(uuid4()),
            "routing_profile_ref": str(uuid4()),
            "consumer_set_snapshot_ref": str(uuid4()),
        },
        headers=lifecycle.headers(key="credential-verify-1", version="2"),
    )
    assert verified.status_code == 202, verified.text
    assert verified.json()["state"] == "Active"
    revoked = lifecycle.client.post(
        f"/api/v1/credential-references/{resource_id}/revoke",
        json=state_input("3"),
        headers=lifecycle.headers(key="credential-revoke-1", version="3"),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["state"] == "Revoked"
    history = lifecycle.client.get(
        f"/api/v1/credential-references/{resource_id}/history",
        headers=lifecycle.headers(),
    )
    assert history.status_code == 200, history.text
    assert history.json()["items"][0]["event_type"] == "credential_reference.revoke"


def test_fr14_workspace_create_update_disable(lifecycle: LifecycleEnvironment) -> None:
    lifecycle.grant(["workspace.create", "workspace.read"])
    definition = WorkspaceDefinition(
        name="SIMULATED运营工作空间",
        owner_id=uuid4(),
        team_id=uuid4(),
        scope_ref=uuid4(),
        members=[],
        sharing_policy_ref=uuid4(),
        change_policy_ref=uuid4(),
        reason="SIMULATED工作空间边界",
    )
    created = lifecycle.client.post(
        "/api/v1/workspaces",
        json=definition.model_dump(mode="json"),
        headers=lifecycle.headers(key="workspace-create-1"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    resource_id = UUID(view["resource_id"])
    lifecycle.grant(
        ["workspace.read", "workspace.update", "workspace.disable"],
        resource_id,
    )
    updated = lifecycle.client.patch(
        f"/api/v1/workspaces/{resource_id}",
        json=definition.model_copy(update={"name": "SIMULATED运营工作空间二"}).model_dump(
            mode="json"
        ),
        headers=lifecycle.headers(key="workspace-update-1", version="1"),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == "2"
    disabled = lifecycle.client.post(
        f"/api/v1/workspaces/{resource_id}/disable",
        json=state_input("2"),
        headers=lifecycle.headers(key="workspace-disable-1", version="2"),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "Disabled"


def test_fr14_resource_authorization_is_rereadable_from_change_records(
    lifecycle: LifecycleEnvironment,
) -> None:
    lifecycle.grant(["resource_authorization.create", "resource_authorization.read"])
    identity = lifecycle.environment.identity
    resource_id = uuid4()
    created = lifecycle.client.post(
        "/api/v1/resource-authorizations",
        json={
            "boundary": {
                "subject_kind": "EMPLOYEE",
                "subject_id": str(identity.principal.principal_id),
                "resource_kind": "API",
                "resource_id": str(resource_id),
                "resource_revision": "1",
                "actions": ["read"],
                "scope_ref": str(identity.memberships[0].organization_id),
                "purpose": "SIMULATED接口访问",
                "valid_from": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
                "expires_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                "source_permission_ref": None,
            },
            "approver_id": str(uuid4()),
            "policy_ref": str(uuid4()),
            "separation_policy_ref": str(uuid4()),
            "replaces_grant_id": None,
            "reason": "SIMULATED接口访问申请",
        },
        headers=lifecycle.headers(key="access-create-1"),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["resource_id"]
    lifecycle.grant(
        ["resource_authorization.read", "resource_authorization.history"],
        UUID(request_id),
    )
    listed = lifecycle.client.get(
        "/api/v1/resource-authorizations?limit=20",
        headers=lifecycle.headers(),
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert any(item["resource_id"] == request_id for item in items)
    assert any(
        item["definition"]["boundary"]["resource_kind"] == "API" and item["status"] == "Pending"
        for item in items
    )
    history = lifecycle.client.get(
        f"/api/v1/resource-authorizations/{request_id}/history",
        headers=lifecycle.headers(),
    )
    assert history.status_code == 200, history.text
    assert [item["event_type"] for item in history.json()["items"]] == [
        "resource_authorization.create"
    ]


def test_fr14_organization_disable_and_history(lifecycle: LifecycleEnvironment) -> None:
    environment = lifecycle.environment
    now = datetime.now(UTC)
    view = OrganizationView(
        environment_id=environment.settings.environment_id,
        organization_id=environment.identity.memberships[0].organization_id,
        resource_id=uuid4(),
        version="1",
        created_by=environment.identity.principal.principal_id,
        created_at=now,
        updated_at=now,
        definition=OrganizationDefinition(
            name="SIMULATED待停用组织",
            code="SIMULATED-ORG-DISABLE",
            kind=OrganizationKind.DEPARTMENT,
            parent_organization_id=None,
            legal_entity_id=None,
            region_ref=None,
            owner_id=environment.identity.principal.principal_id,
            source=source(),
        ),
        status=IdentityLifecycle.Pending,
        verification_ref=None,
    )
    metadata = MetaData(schema="identity")
    resource = Table("managed_resource", metadata, autoload_with=lifecycle.store.engine)
    revision = Table("managed_revision", metadata, autoload_with=lifecycle.store.engine)
    with lifecycle.store.transaction() as connection:
        connection.execute(
            insert(resource).values(
                environment_id=view.environment_id,
                organization_id=view.organization_id,
                resource_id=view.resource_id,
                resource_kind="organizations",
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
                operation_id="SIMULATED-seed",
                request_hash="a" * 64,
                created_at=view.created_at,
            )
        )
    lifecycle.grant(
        ["organization.read", "organization.disable", "organization.history"],
        view.resource_id,
    )
    disabled = lifecycle.client.post(
        f"/api/v1/organizations/{view.resource_id}/disable",
        json=state_input("1"),
        headers=lifecycle.headers(key="organization-disable-1", version="1"),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "Disabled"
    history = lifecycle.client.get(
        f"/api/v1/organizations/{view.resource_id}/history",
        headers=lifecycle.headers(),
    )
    assert history.status_code == 200, history.text
    assert history.json()["items"][0]["event_type"] == "organization.disable"
