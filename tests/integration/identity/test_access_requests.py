import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from joserfc import jwt
from joserfc.jwk import RSAKey
from pydantic import SecretStr
from senly.contracts.core_models import SessionScope
from senly.contracts.identity_models import (
    Action,
    AuthorizationBoundary,
    AuthorizationResourceKind,
    AuthorizationSubjectKind,
    DecisionDomain,
    IdentityEvidenceItem,
    ResourceAuthorizationInput,
    SeparationRule,
    State,
    Status,
    VerificationState,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditStore
from senly.identity.access_requests import (
    AccessProof,
    AccessRequestService,
    SimulatedAccessVerificationSource,
    install_access_requests,
)
from senly.identity.directory import IdentityDirectory, install_identity_directory
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    IdentityRecord,
    ResourceGrant,
    TrustedExecutionContext,
)
from senly.identity.organizations import (
    RetentionPolicy,
    SimulatedRetentionPolicySource,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.separation import (
    SeparationPolicyVersion,
    SimulatedSeparationPolicySource,
)
from senly.identity.service import IdentityService
from senly.runtime.cursors import CursorCodec
from sqlalchemy import text
from starlette.testclient import TestClient

from tests.security.test_request_identity import (
    IdentityEnvironment,
    create_environment,
    start_browser_login,
)


@pytest.fixture
def access_environment() -> Iterator[IdentityEnvironment]:
    key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
    yield from create_environment(key, use_postgres=True)


@pytest.fixture
def verification() -> SimulatedAccessVerificationSource:
    return SimulatedAccessVerificationSource(())


@pytest.fixture
def separation() -> SimulatedSeparationPolicySource:
    return SimulatedSeparationPolicySource(())


@pytest.fixture
def access_client(
    access_environment: IdentityEnvironment,
    verification: SimulatedAccessVerificationSource,
    separation: SimulatedSeparationPolicySource,
) -> Iterator[TestClient]:
    environment = access_environment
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
    organization_id = environment.identity.memberships[0].organization_id
    scopes: dict[tuple[UUID, str], SessionScope] = {}

    def authenticate(request: Request) -> AuthenticatedIdentity:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        credentials = (
            HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
        )
        return service.authenticate(request, credentials)

    def authorize(request: Request, resource: UUID, action: str) -> TrustedExecutionContext:
        identity = authenticate(request)
        now = datetime.now(UTC)
        grants = [
            grant
            for grant in identity_record(environment, identity.principal_id).grants
            if grant.organization_id == organization_id
            and grant.resource_id == resource
            and grant.action == action
            and grant.revoked_at is None
            and grant.valid_from <= now < grant.valid_until
        ]
        purpose = environment.identity.grants[0].purpose
        if grants:
            purpose = grants[0].purpose
        return service.authorize(
            identity,
            AccessRequest(
                environment_id=environment.settings.environment_id,
                organization_id=organization_id,
                resource_id=resource,
                action=action,
                purpose=purpose,
            ),
        )

    def collection_authority(request: Request, action: str) -> TrustedExecutionContext:
        return authorize(request, organization_id, action)

    def current_scope(request: Request) -> SessionScope:
        identity = authenticate(request)
        if identity.transport == "SESSION":
            selected = service.session_view(identity).current_scope
            if selected is None:
                raise IdentityFailure(403, "SESSION_SCOPE_REQUIRED", "当前会话尚未选择组织与岗位")
            return selected
        record = service.read_current(identity)
        key = (identity.principal_id, record.policy_version)
        if key in scopes:
            return scopes[key]
        membership = record.memberships[0]
        assert membership.membership_id is not None and membership.position_id is not None
        version = sum(principal == identity.principal_id for principal, _ in scopes) + 1
        selected = SessionScope(
            scope_id=uuid4(),
            scope_version=str(version),
            environment_id=record.environment_id,
            organization_id=membership.organization_id,
            membership_id=membership.membership_id,
            position_id=membership.position_id,
            purpose=environment.identity.grants[0].purpose,
            policy_version=record.policy_version,
            selected_at=datetime.now(UTC) - timedelta(seconds=1),
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        scopes[key] = selected
        return selected

    directory = IdentityDirectory(store, service, schemas, catalog)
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
                organization_id=organization_id,
                retention_policy_id=uuid4(),
                source_ref="urn:senly:simulation:audit-retention",
                valid_from=now - timedelta(minutes=1),
                valid_until=now + timedelta(hours=1),
            ),
        )
    )
    access = AccessRequestService(
        directory, AuditStore(schemas), policies, verification, separation
    )
    application.state.access_request_service = access
    install_access_requests(application, access, collection_authority, current_scope, authorize)
    with client:
        yield client


def identity_record(environment: IdentityEnvironment, principal_id: UUID) -> IdentityRecord:
    record = environment.store.read_principal(environment.settings.environment_id, principal_id)
    assert record is not None
    return record


def sign_token(environment: IdentityEnvironment, subject: str) -> str:
    now = datetime.now(UTC).timestamp()
    claims = {
        "iss": environment.settings.issuer,
        "sub": subject,
        "aud": environment.settings.audience,
        "client_id": environment.settings.client_id,
        "iat": now - 1,
        "exp": now + 300,
        "jti": str(uuid4()),
    }
    return jwt.encode(
        {"alg": "RS256", "kid": environment.signing_key.kid, "typ": "at+jwt"},
        claims,
        environment.signing_key,
        algorithms=["RS256"],
    )


def grant(
    environment: IdentityEnvironment, principal: UUID, entries: list[tuple[UUID, str]]
) -> str:
    record = identity_record(environment, principal)
    template = record.grants[0] if record.grants else environment.identity.grants[0]
    policy_version = str(int(record.policy_version) + 1)
    grants = tuple(
        ResourceGrant.model_validate(
            {
                **template.model_dump(),
                "grant_id": uuid4(),
                "resource_id": resource,
                "action": action,
            }
        )
        for resource, action in entries
    )
    environment.store.put_identity(
        record.model_copy(update={"policy_version": policy_version, "grants": grants})
    )
    return policy_version


def add_approver(
    environment: IdentityEnvironment, grants: list[tuple[UUID, str]]
) -> tuple[UUID, str]:
    source = environment.identity
    template = source.grants[0]
    record = source.model_copy(
        update={
            "subject": "simulation-approver-002",
            "principal": source.principal.model_copy(
                update={"principal_id": uuid4(), "display_name": "模拟审批人"}
            ),
            "memberships": tuple(
                membership.model_copy(update={"membership_id": uuid4()})
                for membership in source.memberships
            ),
            "policy_version": "2",
            "grants": tuple(
                ResourceGrant.model_validate(
                    {
                        **template.model_dump(),
                        "grant_id": uuid4(),
                        "resource_id": resource,
                        "action": action,
                    }
                )
                for resource, action in grants
            ),
        }
    )
    environment.store.put_identity(record)
    return record.principal.principal_id, record.subject


def boundary(environment: IdentityEnvironment, subject: UUID) -> AuthorizationBoundary:
    now = datetime.now(UTC)
    return AuthorizationBoundary(
        subject_kind=AuthorizationSubjectKind.EMPLOYEE,
        subject_id=subject,
        resource_kind=AuthorizationResourceKind.BUSINESS_OBJECT,
        resource_id=uuid4(),
        resource_revision="1",
        actions=[Action(root="read")],
        scope_ref=uuid4(),
        purpose="模拟资源访问",
        valid_from=now - timedelta(minutes=1),
        expires_at=now + timedelta(hours=1),
        source_permission_ref=None,
    )


def definition(
    environment: IdentityEnvironment, subject: UUID, approver: UUID
) -> ResourceAuthorizationInput:
    return ResourceAuthorizationInput(
        boundary=boundary(environment, subject),
        approver_id=approver,
        policy_ref=uuid4(),
        separation_policy_ref=uuid4(),
        replaces_grant_id=None,
        reason="模拟资源访问申请",
    )


def headers(environment: IdentityEnvironment, token: str | None = None) -> dict[str, str]:
    return {"Authorization": "Bearer " + (token or environment.token())}


def publish_policy(
    separation: SimulatedSeparationPolicySource, view: dict[str, object]
) -> SeparationPolicyVersion:
    definition_payload = cast(dict[str, Any], view["definition"])
    boundary_payload = cast(dict[str, Any], definition_payload["boundary"])
    policy = SeparationPolicyVersion(
        policy_ref=UUID(str(definition_payload["separation_policy_ref"])),
        policy_version="1",
        policy_digest="a" * 64,
        source_ref="urn:senly:simulation:separation-policy",
        rules=[
            SeparationRule(
                rule_id=uuid4(),
                decision_domain=DecisionDomain.GENERAL,
                initiator_action="resource_authorization.create",
                decision_action="resource_authorization.approve",
                role_ids=[],
                scope_ref=UUID(str(boundary_payload["scope_ref"])),
                require_distinct_principals=True,
                approved_compatibility_ref=None,
                evidence_refs=[IdentityEvidenceItem("urn:senly:simulation:separation-evidence")],
            )
        ],
    )
    separation.publish(policy)
    return policy


def boundary_scope(view: dict[str, object]) -> UUID:
    definition_payload = cast(dict[str, Any], view["definition"])
    boundary_payload = cast(dict[str, Any], definition_payload["boundary"])
    return UUID(str(boundary_payload["scope_ref"]))


def register_receipt(
    client: TestClient,
    environment: IdentityEnvironment,
    resource_id: UUID,
    *,
    consumer_ref: str,
    policy_version: str,
    state: State,
    enforced_at: datetime | str | None,
    verification_ref: UUID | None,
    version: str,
    key: str,
    error: dict[str, object] | None = None,
) -> Any:
    return client.post(
        f"/api/v1/resource-authorizations/{resource_id}/effect-receipts",
        headers={
            **headers(environment),
            "Idempotency-Key": key,
            "If-Match": '"' + version + '"',
        },
        json={
            "grant_id": str(resource_id),
            "consumer_ref": consumer_ref,
            "policy_version": policy_version,
            "state": state.value,
            "enforced_at": (
                None
                if enforced_at is None
                else enforced_at.isoformat()
                if isinstance(enforced_at, datetime)
                else enforced_at
            ),
            "verification_ref": None if verification_ref is None else str(verification_ref),
            "error": error,
        },
    )


def create_request(
    client: TestClient, environment: IdentityEnvironment, approver: UUID, key: str
) -> dict[str, object]:
    subject = environment.identity.principal.principal_id
    resource = definition(environment, subject, approver)
    response = client.post(
        "/api/v1/resource-authorizations",
        headers={**headers(environment), "Idempotency-Key": key},
        json=resource.model_dump(mode="json"),
    )
    assert response.status_code == 201, response.text
    return response.json()


def post_request(
    client: TestClient,
    environment: IdentityEnvironment,
    resource: ResourceAuthorizationInput,
    key: str,
) -> Any:
    return client.post(
        "/api/v1/resource-authorizations",
        headers={**headers(environment), "Idempotency-Key": key},
        json=resource.model_dump(mode="json"),
    )


def grant_id(view: dict[str, object]) -> UUID:
    return UUID(str(view["resource_id"]))


def approve(
    client: TestClient,
    environment: IdentityEnvironment,
    view: dict[str, object],
    subject: str,
    *,
    scope_ref: UUID,
    expires_at: datetime,
    decision: str = "APPROVE",
    key: str,
    version: str = "1",
) -> Any:
    return client.post(
        f"/api/v1/resource-authorizations/{grant_id(view)}/approve",
        headers={
            **headers(environment, sign_token(environment, subject)),
            "Idempotency-Key": key,
            "If-Match": '"' + version + '"',
        },
        json={
            "grant_id": str(grant_id(view)),
            "request_version": version,
            "resource_revision": version,
            "decision": decision,
            "scope_ref": str(scope_ref) if decision == "APPROVE" else None,
            "expires_at": expires_at.isoformat() if decision == "APPROVE" else None,
            "reason": "职责范围确认",
            "evidence_refs": ["urn:senly:simulation:access-approval"],
        },
    )


def test_fr14_access_request_pending_idempotency_and_subject_rules(
    access_environment: IdentityEnvironment, access_client: TestClient
) -> None:
    environment = access_environment
    principal = environment.identity.principal.principal_id
    approver, _subject = add_approver(environment, [])
    grant(
        environment,
        principal,
        [(environment.identity.memberships[0].organization_id, "resource_authorization.create")],
    )
    request = definition(environment, principal, approver)
    created = post_request(access_client, environment, request, "SIMULATED-access-request-1")
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["status"] == Status.Pending.value
    assert view["effective"] is False
    assert view["requested_by"] == str(principal)
    assert view["verification_state"] == VerificationState.NOT_RUN.value
    assert view["decision_ref"] is None
    repeat = post_request(access_client, environment, request, "SIMULATED-access-request-1")
    assert repeat.status_code == 201, repeat.text
    assert repeat.json()["resource_id"] == view["resource_id"]
    assert repeat.json()["version"] == view["version"]
    subject = uuid4()
    denied = access_client.post(
        "/api/v1/resource-authorizations",
        headers={**headers(environment), "Idempotency-Key": "SIMULATED-access-request-2"},
        json=definition(environment, subject, approver).model_dump(mode="json"),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "ACCESS_SUBJECT_DENIED"
    self_approval = access_client.post(
        "/api/v1/resource-authorizations",
        headers={**headers(environment), "Idempotency-Key": "SIMULATED-access-request-3"},
        json=definition(environment, principal, principal).model_dump(mode="json"),
    )
    assert self_approval.status_code == 403
    assert self_approval.json()["code"] == "ACCESS_SEPARATION_DENIED"


def test_fr14_scope_change_cannot_reuse_original_access_request(
    access_environment: IdentityEnvironment,
    access_client: TestClient,
) -> None:
    environment = access_environment
    principal = environment.identity.principal.principal_id
    approver, _subject = add_approver(environment, [])
    member = environment.identity.memberships[0]
    grant(environment, principal, [(member.organization_id, "resource_authorization.create")])
    callback = start_browser_login(environment, access_client)
    authenticated = access_client.get(
        "/api/v1/auth/callback", params=callback, follow_redirects=False
    )
    assert authenticated.status_code == 303
    session = access_client.get("/api/v1/session").json()
    cookie_headers = {
        "Origin": str(environment.settings.web_origin).rstrip("/"),
        "X-CSRF-Token": access_client.cookies["senly_csrf"],
    }
    body = {
        "environment_id": str(environment.settings.environment_id),
        "organization_id": str(member.organization_id),
        "membership_id": str(member.membership_id),
        "position_id": str(member.position_id),
        "purpose": identity_record(environment, principal).grants[0].purpose,
        "policy_version": session["policy_version"],
        "expected_scope_version": None,
    }
    selected = access_client.post(
        "/api/v1/session/scope",
        headers={**cookie_headers, "Idempotency-Key": "SIMULATED-access-scope-initial"},
        json=body,
    )
    assert selected.status_code == 200, selected.text
    request_headers = {**cookie_headers, "Idempotency-Key": "SIMULATED-access-scope-request"}
    request = definition(environment, principal, approver).model_dump(mode="json")
    created = access_client.post(
        "/api/v1/resource-authorizations", headers=request_headers, json=request
    )
    assert created.status_code == 201, created.text
    repeated = access_client.post(
        "/api/v1/resource-authorizations", headers=request_headers, json=request
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["resource_id"] == created.json()["resource_id"]
    changed = access_client.post(
        "/api/v1/session/scope",
        headers={**cookie_headers, "Idempotency-Key": "SIMULATED-access-scope-next"},
        json={**body, "expected_scope_version": selected.json()["current_scope"]["scope_version"]},
    )
    assert changed.status_code == 200, changed.text
    original_scope = selected.json()["current_scope"]
    current_scope = changed.json()["current_scope"]
    assert current_scope["scope_id"] != original_scope["scope_id"]
    denied = access_client.post(
        "/api/v1/resource-authorizations", headers=request_headers, json=request
    )
    assert denied.status_code == 409, denied.text
    assert denied.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_fr14_access_approval_requires_separation_and_current_version(
    access_environment: IdentityEnvironment,
    access_client: TestClient,
    separation: SimulatedSeparationPolicySource,
) -> None:
    environment = access_environment
    assert isinstance(environment.store, PostgresIdentityStore)
    principal = environment.identity.principal.principal_id
    approver, approver_subject = add_approver(environment, [])
    organization_id = environment.identity.memberships[0].organization_id
    grant(environment, principal, [(organization_id, "resource_authorization.create")])
    view = create_request(access_client, environment, approver, "SIMULATED-access-approve-1")
    publish_policy(separation, view)
    resource_id = grant_id(view)
    grant(
        environment,
        principal,
        [(resource_id, "resource_authorization.approve")],
    )
    grant(environment, approver, [(resource_id, "resource_authorization.approve")])
    scope_ref = boundary_scope(view)
    expires_at = datetime.now(UTC) + timedelta(minutes=30)
    own = approve(
        access_client,
        environment,
        view,
        environment.identity.subject,
        scope_ref=scope_ref,
        expires_at=expires_at,
        key="SIMULATED-access-approve-own",
    )
    assert own.status_code == 403
    assert own.json()["code"] == "ACCESS_SEPARATION_DENIED"
    stale = approve(
        access_client,
        environment,
        view,
        approver_subject,
        scope_ref=scope_ref,
        expires_at=expires_at,
        key="SIMULATED-access-approve-stale",
        version="2",
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "ACCESS_VERSION_CONFLICT"
    approved = approve(
        access_client,
        environment,
        view,
        approver_subject,
        scope_ref=scope_ref,
        expires_at=expires_at,
        key="SIMULATED-access-approve-current",
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == Status.Approved.value
    assert body["effective"] is False
    assert body["decided_by"] == str(approver)
    assert body["approved_scope_ref"] == str(scope_ref)
    assert body["policy_version"] == "3"
    assert body["separation_check_ref"] is not None
    assert body["separation_check_ref"] != body["decision_ref"]
    with environment.store.transaction() as connection:
        check = (
            connection.execute(
                text(
                    "SELECT applicant_id, decider_id, outcome, evidence_ref"
                    " FROM identity.separation_check WHERE check_id = :check_id"
                ),
                {"check_id": body["separation_check_ref"]},
            )
            .mappings()
            .one()
        )
    assert check["applicant_id"] == principal
    assert check["decider_id"] == approver
    assert check["outcome"] == "Compatible"
    assert check["evidence_ref"] == "urn:senly:simulation:separation-policy"
    assert approved.headers["etag"] == '"2"'


def test_fr14_approved_access_verifies_enables_disables_and_revokes(
    access_environment: IdentityEnvironment,
    access_client: TestClient,
    verification: SimulatedAccessVerificationSource,
    separation: SimulatedSeparationPolicySource,
) -> None:
    environment = access_environment
    assert isinstance(environment.store, PostgresIdentityStore)
    principal = environment.identity.principal.principal_id
    approver, approver_subject = add_approver(environment, [])
    organization_id = environment.identity.memberships[0].organization_id
    grant(environment, principal, [(organization_id, "resource_authorization.create")])
    view = create_request(access_client, environment, approver, "SIMULATED-access-lifecycle-1")
    definition_view = ResourceAuthorizationInput.model_validate(view["definition"])
    target_resource_id = definition_view.boundary.resource_id
    publish_policy(separation, view)
    resource_id = grant_id(view)
    grant(
        environment,
        principal,
        [
            (resource_id, "resource_authorization.verify"),
            (resource_id, "resource_authorization.enable"),
            (resource_id, "resource_authorization.disable"),
            (resource_id, "resource_authorization.revoke"),
            (resource_id, "resource_authorization.effect"),
        ],
    )
    grant(environment, approver, [(resource_id, "resource_authorization.approve")])
    record = identity_record(environment, principal)
    assert resource_id.int < 2**128 - len(record.grants)
    environment.store.put_identity(
        record.model_copy(
            update={
                "policy_version": str(int(record.policy_version) + 1),
                "grants": tuple(
                    item.model_copy(update={"grant_id": UUID(int=(2**128 - 1 - index))})
                    for index, item in enumerate(record.grants)
                ),
            }
        )
    )
    scope_ref = boundary_scope(view)
    expires_at = datetime.now(UTC) + timedelta(minutes=30)
    approved = approve(
        access_client,
        environment,
        view,
        approver_subject,
        scope_ref=scope_ref,
        expires_at=expires_at,
        key="SIMULATED-access-lifecycle-approve",
    )
    assert approved.status_code == 200, approved.text
    blocked = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/verify",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-verify-blocked",
            "If-Match": '"2"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "2",
            "profile_ref": str(uuid4()),
            "scope_ref": str(scope_ref),
        },
    )
    assert blocked.status_code == 503, blocked.text
    assert blocked.json()["code"] == "ACCESS_VERIFICATION_UNAVAILABLE"
    digest = parameter_digest(
        ResourceAuthorizationInput.model_validate(approved.json()["definition"]).model_dump(
            mode="json"
        )
    )
    now = datetime.now(UTC)
    verification.publish(
        AccessProof(
            environment_id=environment.settings.environment_id,
            organization_id=organization_id,
            resource_id=resource_id,
            definition_digest=digest,
            source_check_ref=uuid4(),
            verification_ref=uuid4(),
            verified_at=now - timedelta(seconds=1),
            expires_at=now + timedelta(minutes=20),
        )
    )
    verified_response = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/verify",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-verify-current",
            "If-Match": '"2"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "2",
            "profile_ref": str(uuid4()),
            "scope_ref": str(scope_ref),
        },
    )
    assert verified_response.status_code == 202, verified_response.text
    verified = verified_response.json()
    assert verified["verification_state"] == VerificationState.Passed.value
    assert verified["effective"] is False
    assert verified["verification_ref"] is not None
    assert verified["source_check_ref"] is not None
    consumer_ref = f"urn:senly:identity:principal:{principal}"
    untrusted = register_receipt(
        access_client,
        environment,
        resource_id,
        consumer_ref="urn:senly:simulation:consumer-a",
        policy_version="3",
        state=State.Unknown,
        enforced_at=None,
        verification_ref=None,
        version="3",
        key="SIMULATED-access-receipt-untrusted",
    )
    assert untrusted.status_code == 403
    assert untrusted.json()["code"] == "ACCESS_CONSUMER_DENIED"
    enabled = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/enable",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-enable-1",
            "If-Match": '"3"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "3",
            "verification_ref": verified["verification_ref"],
            "scope_ref": str(scope_ref),
            "policy_ref": str(uuid4()),
            "reason": "核查通过后启用",
        },
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["effective"] is True
    enabled_receipts = enabled.json()["effect_receipts"]
    assert enabled_receipts[0]["consumer_ref"] == consumer_ref
    assert enabled_receipts[0]["state"] == State.Applied.value
    grant_event = UUID(str(enabled_receipts[0]["verification_ref"]))
    assert enabled_receipts[0]["audit_event_id"] == str(grant_event)
    with environment.store.transaction() as connection:
        granted = connection.execute(
            text(
                "SELECT count(*) FROM identity.resource_grant"
                " WHERE environment_id = :environment_id"
                " AND principal_id = :principal_id AND resource_id = :resource_id"
            ),
            {
                "environment_id": environment.settings.environment_id,
                "principal_id": principal,
                "resource_id": target_resource_id,
            },
        ).scalar_one()
    assert granted == 1
    duplicate = register_receipt(
        access_client,
        environment,
        resource_id,
        consumer_ref=consumer_ref,
        policy_version="3",
        state=State.Applied,
        enforced_at=enabled_receipts[0]["enforced_at"],
        verification_ref=grant_event,
        version=str(enabled.json()["version"]),
        key="SIMULATED-access-receipt-duplicate",
    )
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["code"] == "ACCESS_RECEIPT_STATE_CONFLICT"
    disabled = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/disable",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-disable-1",
            "If-Match": '"4"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "4",
            "scope_ref": str(scope_ref),
            "policy_ref": str(uuid4()),
            "reason": "临时停用",
        },
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["effective"] is False
    assert disabled.json()["status"] == Status.Approved.value
    with environment.store.transaction() as connection:
        remaining = connection.execute(
            text(
                "SELECT count(*) FROM identity.resource_grant"
                " WHERE environment_id = :environment_id"
                " AND principal_id = :principal_id AND resource_id = :resource_id"
            ),
            {
                "environment_id": environment.settings.environment_id,
                "principal_id": principal,
                "resource_id": target_resource_id,
            },
        ).scalar_one()
    assert remaining == 0
    restored = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/enable",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-enable-restored",
            "If-Match": '"5"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "5",
            "verification_ref": verified["verification_ref"],
            "scope_ref": str(scope_ref),
            "policy_ref": str(uuid4()),
            "reason": "恢复启用",
        },
    )
    assert restored.status_code == 200, restored.text
    revoked = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/revoke",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-revoke-1",
            "If-Match": '"6"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "6",
            "scope_ref": str(scope_ref),
            "policy_ref": str(uuid4()),
            "reason": "岗位调整撤权",
        },
    )
    assert revoked.status_code == 200, revoked.text
    body = revoked.json()
    assert body["status"] == Status.Revoked.value
    assert body["effective"] is False
    assert body["revoked_at"] is not None
    assert body["revocation_ref"] is not None
    assert body["consumer_set_snapshot_ref"] is not None
    assert body["consumer_set_snapshot_ref"] != body["revocation_ref"]
    with environment.store.transaction() as connection:
        snapshot = (
            connection.execute(
                text(
                    "SELECT consumers, consumer_count, policy_version"
                    " FROM identity.consumer_snapshot WHERE snapshot_id = :snapshot_id"
                ),
                {"snapshot_id": body["consumer_set_snapshot_ref"]},
            )
            .mappings()
            .one()
        )
        revoked_rows = connection.execute(
            text(
                "SELECT count(*) FROM identity.resource_grant"
                " WHERE environment_id = :environment_id"
                " AND principal_id = :principal_id AND resource_id = :resource_id"
            ),
            {
                "environment_id": environment.settings.environment_id,
                "principal_id": principal,
                "resource_id": target_resource_id,
            },
        ).scalar_one()
    assert revoked_rows == 0
    assert snapshot["consumer_count"] == 1
    assert snapshot["policy_version"] == int(str(revoked.json()["policy_version"]))
    consumers = cast(list[dict[str, Any]], snapshot["consumers"])
    assert consumers[0]["consumer_ref"] == consumer_ref
    assert consumers[0]["state"] == "Applied"
    repeated = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/enable",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-enable-repeat",
            "If-Match": '"6"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "6",
            "verification_ref": verified["verification_ref"],
            "scope_ref": str(scope_ref),
            "policy_ref": str(uuid4()),
            "reason": "重复启用",
        },
    )
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "ACCESS_VERSION_CONFLICT"
    current_repeated = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/enable",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-enable-revoked-current",
            "If-Match": f'"{body["version"]}"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": body["version"],
            "verification_ref": verified["verification_ref"],
            "scope_ref": str(scope_ref),
            "policy_ref": str(uuid4()),
            "reason": "核查已撤销申请的当前版本",
        },
    )
    assert current_repeated.status_code == 409, current_repeated.text
    assert current_repeated.json()["code"] == "ACCESS_STATE_CONFLICT"


def test_fr14_rejected_request_cannot_be_verified_or_enabled(
    access_environment: IdentityEnvironment, access_client: TestClient
) -> None:
    environment = access_environment
    principal = environment.identity.principal.principal_id
    approver, approver_subject = add_approver(environment, [])
    grant(
        environment,
        principal,
        [(environment.identity.memberships[0].organization_id, "resource_authorization.create")],
    )
    view = create_request(access_client, environment, approver, "SIMULATED-access-reject-1")
    resource_id = grant_id(view)
    grant(environment, approver, [(resource_id, "resource_authorization.approve")])
    grant(
        environment,
        principal,
        [
            (resource_id, "resource_authorization.verify"),
            (resource_id, "resource_authorization.enable"),
        ],
    )
    rejected = approve(
        access_client,
        environment,
        view,
        approver_subject,
        scope_ref=uuid4(),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
        decision="REJECT",
        key="SIMULATED-access-reject-decision",
    )
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["status"] == Status.Rejected.value
    assert body["decided_by"] == str(approver)
    assert body["approved_scope_ref"] is None
    denied_verify = access_client.post(
        f"/api/v1/resource-authorizations/{resource_id}/verify",
        headers={
            **headers(environment),
            "Idempotency-Key": "SIMULATED-access-reject-verify",
            "If-Match": '"2"',
        },
        json={
            "grant_id": str(resource_id),
            "request_version": "2",
            "profile_ref": str(uuid4()),
            "scope_ref": str(uuid4()),
        },
    )
    assert denied_verify.status_code == 409, denied_verify.text
    assert denied_verify.json()["code"] == "ACCESS_STATE_CONFLICT"
