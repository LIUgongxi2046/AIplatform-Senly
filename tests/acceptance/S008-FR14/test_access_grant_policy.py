import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr
from senly.assets.api import install_assets
from senly.assets.revisions import AssetService
from senly.contracts.capability_models import (
    AccessGrantRequestInput,
    AccessGrantView,
    ModelCreateInput,
)
from senly.contracts.core_models import SessionScopeSelectionInput
from senly.contracts.identity_models import AuthorizationResourceKind
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditStore
from senly.identity.access_grant_policy import AccessGrantPolicySource
from senly.identity.authorization import require_current_authorization
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.management import VerificationProof
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.identity.service import IdentityService
from senly.identity.simulated_role_grants import SimulatedRoleGrants
from senly.metering.approval import BudgetApprovalService
from senly.model_gateway.registry import ModelRegistry
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import ResultStore, RunScope, set_scope
from senly.runtime.service import RunService
from senly.runtime.stream import StreamStore
from senly.tooling import store as tooling_tables
from senly.tooling.access_grant_api import authorize_browser_access_grant, install_access_grants
from senly.tooling.access_grant_authority import AccessGrantAuthority, SourceAccess
from senly.tooling.access_grant_consumer import AccessGrantConsumer
from senly.tooling.access_grant_store import AccessGrantStore
from senly.tooling.access_grant_verification import (
    VERIFY_QUEUE,
    VERIFY_RESULT_SCHEMA,
    AccessGrantVerificationScheduler,
    SimulatedAccessGrantVerificationManifest,
)
from senly.tooling.access_grant_worker import AccessGrantVerificationWorker
from senly.tooling.access_grants import AccessGrantService
from senly.tooling.api import install_tooling
from senly.tooling.service import seed_reference_data
from sqlalchemy import create_engine, insert, select, text, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from t14_browser import exercise_t14
from test_management_lifecycle import (
    LifecycleEnvironment,
    lifecycle,
    role_definition,
    service_definition,
    state_input,
)

from tests.engineering.test_model_verification_assets import verification_contents

__all__ = ["lifecycle"]


def test_current_role_and_published_policy(lifecycle: LifecycleEnvironment) -> None:
    application = lifecycle.client.app
    assert isinstance(application, FastAPI)
    directory = application.state.identity_directory
    assert isinstance(directory, IdentityDirectory)
    authority = application.state.identity_service
    assert isinstance(authority, IdentityService)
    organization = lifecycle.environment.identity.memberships[0].organization_id
    actor = lifecycle.environment.identity.principal.principal_id
    role_owner = uuid4()
    asset_engine = create_engine(
        lifecycle.store.engine.url.set(username="senly_fr31_assets"), hide_parameters=True
    )
    tooling = create_engine(
        lifecycle.store.engine.url.set(username="senly_tooling"), hide_parameters=True
    )
    now = datetime.now(UTC)
    seed_reference_data(
        tooling,
        lifecycle.environment.settings.environment_id,
        organization,
        actor_id=actor,
        audit=AuditStore(directory.schemas),
        policies=SimulatedRetentionPolicySource(
            (
                RetentionPolicy(
                    environment_id=lifecycle.environment.settings.environment_id,
                    organization_id=organization,
                    retention_policy_id=uuid4(),
                    source_ref="SIMULATED-role-target",
                    valid_from=now - timedelta(minutes=1),
                    valid_until=now + timedelta(hours=1),
                ),
            )
        ),
    )
    with tooling.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(lifecycle.environment.settings.environment_id),
                "organization": str(organization),
            },
        )
        target_row = connection.execute(
            select(
                tooling_tables.api_registry.c.resource_id, tooling_tables.api_registry.c.revision
            )
            .where(
                tooling_tables.api_registry.c.environment_id
                == str(lifecycle.environment.settings.environment_id),
                tooling_tables.api_registry.c.organization_id == str(organization),
                tooling_tables.api_registry.c.api_id == "API-TOOL-METRICS",
            )
        ).one()

    def authorize(request: Request, target: UUID, action: str) -> TrustedExecutionContext:
        credentials = None if request.headers.get("Cookie") else HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=lifecycle.token,
        )
        authenticated = authority.authenticate(
            request, credentials,
        )
        record = authority.read_current(authenticated)
        return authority.authorize(
            authenticated,
            AccessRequest(
                environment_id=record.environment_id,
                organization_id=organization,
                resource_id=target,
                action=action,
                purpose=record.grants[0].purpose,
            ),
        )

    def asset_authorize(
        connection: Connection, context: TrustedExecutionContext, target: UUID, action: str
    ) -> TrustedExecutionContext:
        authenticated = authority.authenticate(
            Request({"type": "http", "headers": []}),
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=lifecycle.token),
        )
        current = authority.validate_current(
            authenticated,
            lambda issuer, subject: lifecycle.store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: lifecycle.store.is_token_revoked_in_transaction(
                connection, issuer, token
            ),
            lambda digest: lifecycle.store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        result = authority.authorize_record(
            current,
            AccessRequest(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=target,
                action=action,
                purpose=context.purpose,
                delegation_id=context.delegation_id,
            ),
            lambda issuer, subject: lifecycle.store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
        )
        require_current_authorization(
            connection,
            lifecycle.store,
            authority,
            result,
            target,
            action,
            restricted_locks=True,
            authenticated_identity=authenticated,
        )
        return result

    assets = AssetService(
        asset_engine,
        directory.schemas,
        asset_authorize,
    )
    install_assets(
        application,
        assets,
        authorize,
        lambda request, action: authorize(request, organization, action),
        CursorCodec(SecretStr(str(uuid4())), 3600),
        authorize_in_transaction=lambda request, connection, context, target, action: (
            asset_authorize(connection, context, target, action)
        ),
    )
    lifecycle.grant(
        [
            "authorization_role.create",
            "asset_content.create",
            "asset_revision.create",
            "model.create",
            "service_identity.create",
        ]
    )
    actor_purpose = (
        authority.read_current(
            authority.authenticate(
                Request({"type": "http", "headers": []}),
                HTTPAuthorizationCredentials(scheme="Bearer", credentials=lifecycle.token),
            )
        )
        .grants[0]
        .purpose
    )
    profile, _ = verification_contents(
        lifecycle.environment.settings.environment_id, organization, actor, actor_purpose
    )
    gateway = create_engine(
        lifecycle.store.engine.url.set(username="senly_fr07_gateway"), hide_parameters=True
    )
    model = ModelRegistry(gateway).create(
        authorize(Request({"type": "http", "headers": []}), organization, "model.create"),
        ModelCreateInput.model_validate(
            {
                "name": "SIMULATED角色授权模型",
                "owner_id": actor,
                "definition": profile["configuration"],
            }
        ),
        "SIMULATED-role-model-" + str(uuid4()),
    )
    lifecycle.grant(["model.read"], model.model_id)
    role_input = role_definition().model_copy(
        update={"owner_id": role_owner, "grantable_scope_ref": organization}
    )
    created = lifecycle.client.post(
        "/api/v1/authorization-roles",
        json=role_input.model_dump(mode="json"),
        headers=lifecycle.headers(key="SIMULATED-policy-role"),
    )
    assert created.status_code == 201, created.text
    role_id = UUID(created.json()["resource_id"])
    lifecycle.grant(
        ["authorization_role.read", "authorization_role.update", "authorization_role.approve"],
        role_id,
    )
    target = UUID(str(target_row.resource_id))

    def publish(kind: str, content: dict[str, object]) -> UUID:
        result = lifecycle.client.post(
            "/api/v1/asset-contents",
            json={"kind": kind, "schema_version": "1.0.0", "content": content},
            headers=lifecycle.headers(key=str(uuid4())),
        )
        assert result.status_code == 201, result.text
        content_id = UUID(result.json()["content_id"])
        lifecycle.grant(["asset_content.read"], content_id)
        result = lifecycle.client.post(
            "/api/v1/asset-revisions",
            json={
                "asset_id": None,
                "revision": "1",
                "kind": kind,
                "schema_version": "1.0.0",
                "content_ref": str(content_id),
            },
            headers=lifecycle.headers(key=str(uuid4())),
        )
        assert result.status_code == 201, result.text
        revision_id = UUID(result.json()["asset_revision_id"])
        lifecycle.grant(
            [
                "asset_revision.read",
                "asset_revision.validate",
                "asset_revision.submit",
                "asset_revision.review",
                "asset_revision.publish",
            ],
            revision_id,
        )
        path = f"/api/v1/asset-revisions/{revision_id}"
        result = lifecycle.client.post(
            path + "/validate",
            json={"revision": "1", "dependency_versions": []},
            headers=lifecycle.headers(key=str(uuid4()), version="1"),
        )
        assert result.status_code == 200 and result.json()["passed"] is True, result.text
        evaluation = result.json()["validation_id"]
        result = lifecycle.client.post(
            path + "/submit",
            json={
                "revision": "1",
                "reason": "SIMULATED提交",
                "evaluation_ref": evaluation,
                "dependency_versions": [],
            },
            headers=lifecycle.headers(key=str(uuid4()), version="2"),
        )
        assert result.status_code == 202, result.text
        result = lifecycle.client.post(
            path + "/review",
            json={
                "revision": "1",
                "reason": "SIMULATED审核",
                "evaluation_ref": evaluation,
                "decision": "APPROVE",
                "evidence_refs": ["SIMULATED审核证据"],
            },
            headers=lifecycle.headers(key=str(uuid4()), version="3"),
        )
        assert result.status_code == 200, result.text
        result = lifecycle.client.post(
            path + "/publish",
            json={
                "revision": "1",
                "reason": "SIMULATED发布",
                "review_ref": result.json()["review_ref"],
                "evaluation_ref": evaluation,
                "dependency_versions": [],
            },
            headers=lifecycle.headers(key=str(uuid4()), version="4"),
        )
        assert result.status_code == 200, result.text
        return revision_id

    approval_rule_id = uuid4()
    separation = publish(
        "SEPARATION_POLICY",
        {
            "kind": "SEPARATION_POLICY",
            "name": "SIMULATED职责",
            "owner_id": str(actor),
            "scope_ref": str(organization),
            "source_policy_ref": str(uuid4()),
            "rules": [
                {
                    "rule_id": str(approval_rule_id),
                    "decision_domain": "GENERAL",
                    "initiator_action": "access_grant.request",
                    "decision_action": "access_grant.approve",
                    "role_ids": [str(role_id)],
                    "scope_ref": str(organization),
                    "require_distinct_principals": True,
                    "approved_compatibility_ref": None,
                    "evidence_refs": ["SIMULATED接口授权职责依据"],
                }
            ],
        },
    )
    permission = publish(
        "PERMISSION_SET",
        {
            "kind": "PERMISSION_SET",
            "name": "SIMULATED权限",
            "role_id": str(role_id),
            "owner_id": str(role_owner),
            "grantable_scope_ref": str(organization),
            "source_policy_ref": str(uuid4()),
            "entries": [
                {
                    "resource_kind": "API",
                    "resource_id": str(target),
                    "resource_revision": str(target_row.revision),
                    "actions": ["api.read"],
                    "scope_ref": str(organization),
                    "purpose": actor_purpose,
                    "valid_from": (now - timedelta(minutes=1)).isoformat(),
                    "expires_at": (now + timedelta(hours=1)).isoformat(),
                    "source_permission_ref": None,
                },
                {
                    "resource_kind": "MODEL",
                    "resource_id": str(model.model_id),
                    "resource_revision": model.revision,
                    "actions": ["model.verify"],
                    "scope_ref": str(organization),
                    "purpose": actor_purpose,
                    "valid_from": (now - timedelta(minutes=1)).isoformat(),
                    "expires_at": (now + timedelta(hours=1)).isoformat(),
                    "source_permission_ref": None,
                },
            ],
        },
    )
    role_input = role_input.model_copy(
        update={"permission_set_ref": permission, "separation_policy_ref": separation}
    )
    updated = lifecycle.client.patch(
        f"/api/v1/authorization-roles/{role_id}",
        json=role_input.model_dump(mode="json"),
        headers=lifecycle.headers(key="SIMULATED-policy-update", version="1"),
    )
    assert updated.status_code == 200, updated.text
    approved = lifecycle.client.post(
        f"/api/v1/authorization-roles/{role_id}/approve",
        json=state_input("2"),
        headers=lifecycle.headers(key="SIMULATED-policy-approve", version="2"),
    )
    assert approved.status_code == 200, approved.text
    record = lifecycle.store.read_principal(lifecycle.environment.settings.environment_id, actor)
    assert record is not None
    lifecycle.store.put_identity(
        record.model_copy(
            update={
                "memberships": (record.memberships[0].model_copy(update={"role_ids": [role_id]}),),
                "policy_version": str(int(record.policy_version) + 1),
            }
        )
    )
    service_input = service_definition().model_copy(
        update={
            "responsible_employee_id": actor,
            "purpose": actor_purpose,
            "scope_ref": organization,
        }
    )
    created_service = lifecycle.client.post(
        "/api/v1/service-identities",
        json=service_input.model_dump(mode="json"),
        headers=lifecycle.headers(key="SIMULATED-role-service"),
    )
    assert created_service.status_code == 201, created_service.text
    service_view = created_service.json()
    service_resource = UUID(service_view["resource_id"])
    service_principal = UUID(service_view["principal_id"])
    lifecycle.grant(["service_identity.verify", "service_identity.read"], service_resource)
    verification_profile = uuid4()
    proof = VerificationProof(
        kind="service-identities",
        environment_id=lifecycle.environment.settings.environment_id,
        organization_id=organization,
        resource_id=service_resource,
        expected_version="1",
        source_record_ref=service_input.source.source_record_ref,
        verification_profile_ref=verification_profile,
        definition_digest=parameter_digest(service_view["definition"]),
        verification_ref=uuid4(),
        verified_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=10),
    )
    with lifecycle.store.transaction() as connection:
        lifecycle.verification.append(connection, proof, expected_source_version=0, revoke=False)
    verified_service = lifecycle.client.post(
        f"/api/v1/service-identities/{service_resource}/verify",
        json={
            "expected_version": "1",
            "source_record_ref": proof.source_record_ref,
            "verification_profile_ref": str(verification_profile),
            "reason": "SIMULATED服务身份核查",
        },
        headers=lifecycle.headers(key="SIMULATED-role-service-verify", version="1"),
    )
    assert verified_service.status_code == 202, verified_service.text
    authenticated = authority.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=lifecycle.token),
    )
    record = authority.read_current(authenticated)
    context = authority.authorize(
        authenticated,
        AccessRequest(
            environment_id=record.environment_id,
            organization_id=organization,
            resource_id=role_id,
            action="authorization_role.read",
            purpose=record.grants[0].purpose,
        ),
    )
    definition = AccessGrantRequestInput.model_validate(
        {
            "resource_kind": "API",
            "resource_id": target,
            "resource_revision": str(target_row.revision),
            "consumer": {"kind": "SERVICE", "consumer_id": service_resource},
            "scope_ref": organization,
            "actions": ["api.read"],
            "purpose": actor_purpose,
            "budget_scope_id": None,
            "quota_policy_ref": uuid4(),
            "valid_from": now,
            "expires_at": now + timedelta(minutes=5),
            "policy_ref": role_id,
            "replaces_grant_id": None,
            "reason": "SIMULATED申请",
        }
    )
    source = AccessGrantPolicySource(directory, assets)
    with tooling.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        result = source.read(connection, context, authenticated, definition, actor)
        assert result.role.resource_id == role_id and result.permission_set_revision == permission
        with pytest.raises(IdentityFailure):
            source.read(
                connection,
                context,
                authenticated,
                definition.model_copy(update={"resource_id": uuid4()}),
                actor,
            )
    grant_store = AccessGrantStore(tooling)
    grant_id, decision_ref = uuid4(), uuid4()
    draft = AccessGrantView.model_validate(
        {
            "environment_id": context.environment_id,
            "organization_id": organization,
            "grant_id": grant_id,
            "version": "1",
            "created_at": now,
            "created_by": actor,
            "updated_at": now,
            "definition": definition.model_dump(mode="json"),
            "requested_by": actor,
            "requested_at": None,
            "request_ref": uuid4(),
            "status": "Draft",
            "enforcement_state": "DISABLED",
            "verification_state": "NOT_RUN",
            "verification_ref": None,
            "effective": False,
            "decision_ref": None,
            "decided_by": None,
            "decided_at": None,
            "approved_scope_ref": None,
            "approved_expires_at": None,
            "policy_version": None,
            "revocation_ref": None,
            "revoked_by": None,
            "revoked_at": None,
            "superseded_by": None,
        }
    )
    pending = AccessGrantView.model_validate(
        {**draft.model_dump(mode="json"), "version": "2", "status": "Pending", "requested_at": now}
    )
    decided = AccessGrantView.model_validate(
        {
            **pending.model_dump(mode="json"),
            "version": "3",
            "status": "Approved",
            "decision_ref": decision_ref,
            "decided_by": actor,
            "decided_at": now,
            "approved_scope_ref": organization,
            "approved_expires_at": now + timedelta(minutes=5),
            "policy_version": result.role.policy_version,
        }
    )
    assert result.role.policy_version is not None
    decision_values = {
        "environment_id": str(context.environment_id),
        "organization_id": str(organization),
        "decision_ref": decision_ref,
        "grant_id": grant_id,
        "result_version": 3,
        "decision": "APPROVE",
        "applicant_id": actor,
        "decider_id": actor,
        "scope_ref": organization,
        "approved_expires_at": now + timedelta(minutes=5),
        "role_id": role_id,
        "role_policy_version": int(result.role.policy_version),
        "permission_ref": permission,
        "permission_revision": int(result.permission_set_version),
        "permission_digest": result.permission_set_digest,
        "separation_ref": separation,
        "separation_version": int(result.separation.policy_version),
        "separation_digest": result.separation.policy_digest,
        "separation_rule_id": uuid4(),
        "reason": "SIMULATED数据库关联检查",
        "evidence_refs": ["SIMULATED数据库关联检查"],
        "decided_at": now,
    }
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        grant_store.append(connection, draft, actor, "create", str(uuid4()), "a" * 64, now, None)
        grant_store.append(connection, pending, actor, "request", str(uuid4()), "b" * 64, now, "1")
    with pytest.raises(DBAPIError) as wrong_asset, tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        grant_store.append(connection, decided, actor, "approve", str(uuid4()), "c" * 64, now, "2")
        connection.execute(
            insert(grant_store.decision).values(
                **{**decision_values, "permission_ref": uuid4()}
            )
        )
    assert isinstance(wrong_asset.value.orig, psycopg.Error)
    assert wrong_asset.value.orig.sqlstate == "23503"
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        grant_store.append(connection, decided, actor, "approve", str(uuid4()), "c" * 64, now, "2")
        connection.execute(insert(grant_store.decision).values(**decision_values))
        with pytest.raises(IdentityFailure):
            source.read(connection, context, authenticated, definition, uuid4())
        with pytest.raises(IdentityFailure):
            source.read(
                connection,
                context,
                authenticated,
                definition.model_copy(
                    update={
                        "valid_from": now - timedelta(seconds=40),
                        "expires_at": now - timedelta(seconds=20),
                    }
                ),
                actor,
            )

    with pytest.raises(DBAPIError) as changed_reason, tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        connection.execute(
            update(grant_store.decision)
            .where(grant_store.decision.c.decision_ref == decision_ref)
            .values(reason="SIMULATED其他依据")
        )
    assert isinstance(changed_reason.value.orig, psycopg.Error)
    assert changed_reason.value.orig.sqlstate == "42501"
    lifecycle.grant(["access_grant.read"])

    def browser_headers(principal_id: UUID) -> dict[str, str]:
        employee = lifecycle.store.read_principal(context.environment_id, principal_id)
        assert employee is not None
        membership = employee.memberships[0]
        assert membership.membership_id is not None and membership.position_id is not None
        browser_session = authority.create_browser_session(
            employee.issuer, employee.subject, datetime.now(UTC), None
        )
        session_identity = authority.authenticate_session_reference(
            SecretStr(browser_session.record.session_digest)
        )
        selection = SessionScopeSelectionInput(
            environment_id=context.environment_id,
            organization_id=organization,
            membership_id=membership.membership_id,
            position_id=membership.position_id,
            purpose=context.purpose,
            policy_version=employee.policy_version,
            expected_scope_version=None,
        )
        authority.select_session_scope(session_identity, selection, str(uuid4()))
        return {
            "Cookie": "senly_session=" + browser_session.session_cookie.get_secret_value(),
            "X-CSRF-Token": browser_session.csrf_cookie.get_secret_value(),
            "Origin": str(lifecycle.environment.settings.web_origin).rstrip("/"),
        }

    def grant_list_access() -> SourceAccess:
        cookie = browser_headers(actor)["Cookie"].encode()
        return authorize_browser_access_grant(
            Request({"type": "http", "method": "GET", "headers": [(b"cookie", cookie)]}),
            identity=authority,
            action="access_grant.read",
        )

    def authorize_budget(
        connection: Connection, caller: TrustedExecutionContext, budget_id: UUID, action: str
    ) -> None:
        asset_authorize(connection, caller, budget_id, action)

    budgets = BudgetApprovalService(tooling, authorize_budget)
    registry = AccessGrantService(
        tooling, AccessGrantAuthority(directory, assets, budgets.scope_in_transaction),
        AuditStore(directory.schemas), SimulatedRetentionPolicySource(()),
    )
    cursors = CursorCodec(SecretStr(str(uuid4())), 3600)
    assert registry.list(
        grant_list_access(), cursors, resource_id=target, consumer_id=None,
        status=None, cursor=None, limit=1,
    ).items == []
    lifecycle.grant(["api.read"], target)
    listed = registry.list(
        grant_list_access(), cursors, resource_id=target, consumer_id=None,
        status=None, cursor=None, limit=1,
    )
    assert listed.items == [decided]
    assert listed.next_cursor is None
    earlier = now - timedelta(seconds=1)
    other_grant = draft.model_copy(update={
        "grant_id": uuid4(), "request_ref": uuid4(), "created_at": earlier, "updated_at": earlier,
    })
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        grant_store.append(connection, other_grant, actor, "create", str(uuid4()), "d" * 64,
                           earlier, None)
    list_access = grant_list_access()
    first = registry.list(
        list_access, cursors, resource_id=target, consumer_id=None,
        status=None, cursor=None, limit=1,
    )
    assert first.items == [decided]
    assert first.next_cursor is not None
    second = registry.list(
        list_access, cursors, resource_id=target, consumer_id=None,
        status=None, cursor=first.next_cursor, limit=1,
    )
    assert second.items == [other_grant]
    assert second.as_of == first.as_of
    assert second.next_cursor is None
    with pytest.raises(PermissionError):
        registry.list(
            grant_list_access(), cursors, resource_id=target, consumer_id=None,
            status=None, cursor=first.next_cursor, limit=1,
        )

    quota_policy_id = publish(
        "ACCESS_QUOTA_POLICY",
        {
            **definition.model_dump(mode="json", include={
                "resource_kind", "resource_id", "resource_revision", "consumer", "scope_ref",
                "actions", "purpose", "valid_from", "expires_at",
            }),
            "kind": "ACCESS_QUOTA_POLICY",
            "name": "SIMULATED原接口查询额度",
            "owner_id": str(actor),
            "requests_per_minute": "12",
            "daily_budget": {
                "state": "NotApplicable", "limit_amount": None, "currency": None,
                "budget_scope_id": None, "timezone": None,
                "reason_ref": "SIMULATED只读接口额度规定",
                "evidence_refs": ["SIMULATED只读接口额度记录"],
            },
        },
    )
    lifecycle.grant([
        "access_grant.create", "access_grant.request", "access_grant.approve",
        "access_grant.enable", "access_grant.disable", "access_grant.revoke",
    ])
    browser_output = os.environ.get("SENLY_T14_BROWSER_OUTPUT")
    if browser_output:
        lifecycle.grant([
            "api.read", "authorization_role.read", "service_identity.read", "asset_revision.read",
        ])
    actor_record = lifecycle.store.read_principal(context.environment_id, actor)
    assert actor_record is not None
    approver_id = uuid4()
    approver_record = actor_record.model_copy(update={
        "subject": str(uuid4()),
        "principal": actor_record.principal.model_copy(update={"principal_id": approver_id}),
        "memberships": tuple(
            membership.model_copy(update={"membership_id": uuid4()})
            for membership in actor_record.memberships
        ),
        "grants": tuple(
            grant.model_copy(update={"grant_id": uuid4()})
            for grant in actor_record.grants
            if grant.action not in {
                "access_grant.create", "access_grant.request", "access_grant.enable",
                "access_grant.disable", "access_grant.revoke",
            }
        ),
    })
    lifecycle.store.put_identity(approver_record)

    application_id, manifest_id = uuid4(), uuid4()
    run_results = ResultStore(
        directory.schemas.for_resource("urn:senly:lld:shared:1.0.0"),
        {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0", VERIFY_RESULT_SCHEMA: "1.0.0"},
    )
    verify_runs = RunService(
        StreamStore(tooling, run_results, timedelta(hours=1)),
        SimulatedAccessGrantVerificationManifest(application_id, manifest_id),
        mode="SIMULATED",
    )
    service = AccessGrantService(
        tooling,
        AccessGrantAuthority(directory, assets, budgets.scope_in_transaction),
        AuditStore(directory.schemas),
        SimulatedRetentionPolicySource((RetentionPolicy(
            environment_id=context.environment_id,
            organization_id=organization,
            retention_policy_id=uuid4(),
            source_ref="SIMULATED接口授权审计保留政策",
            valid_from=now - timedelta(minutes=1),
            valid_until=now + timedelta(hours=1),
        ),)),
        AccessGrantVerificationScheduler(verify_runs, application_id, manifest_id),
    )
    install_access_grants(
        application, service,
        lambda request, action: authorize_browser_access_grant(
            request, identity=authority, action=action
        ),
        cursors,
    )
    requester_headers = browser_headers(actor)
    approver_headers = browser_headers(approver_id)
    endpoint = "/api/v1/access-grants"
    create_payload = definition.model_dump(mode="json") | {"quota_policy_ref": str(quota_policy_id)}
    create_headers = {**requester_headers, "Idempotency-Key": str(uuid4())}
    created_grant = lifecycle.client.post(
        endpoint, json=create_payload, headers=create_headers,
    )
    assert created_grant.status_code == 201, created_grant.text
    grant = created_grant.json()
    assert grant["status"] == "Draft"
    assert created_grant.headers["ETag"] == '"1"'
    grant_path = f"{endpoint}/{grant['grant_id']}"
    request_body = {
        "grant_id": grant["grant_id"], "request_version": "1",
        "scope_ref": str(organization), "policy_ref": str(role_id),
        "reason": "按已发布政策提交接口查询申请",
    }
    request_headers = {**requester_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'}
    requested_grant = lifecycle.client.post(
        grant_path + "/request", json=request_body, headers=request_headers,
    )
    assert requested_grant.status_code == 200, requested_grant.text
    assert requested_grant.json()["status"] == "Pending"
    assert requested_grant.headers["ETag"] == '"2"'
    decision_body = {
        "grant_id": grant["grant_id"], "request_version": "2",
        "resource_revision": str(target_row.revision), "decision": "APPROVE",
        "scope_ref": str(organization), "expires_at": definition.expires_at.isoformat(),
        "reason": "核验当前接口及消费方后批准", "evidence_refs": ["SIMULATED审批证据"],
    }
    decision_key = str(uuid4())
    missing_version = lifecycle.client.post(
        grant_path + "/approve", json=decision_body,
        headers={**approver_headers, "Idempotency-Key": decision_key},
    )
    assert missing_version.status_code == 428
    assert missing_version.json()["code"] == "ACCESS_GRANT_VERSION_REQUIRED"
    wrong_version = lifecycle.client.post(
        grant_path + "/approve", json=decision_body,
        headers={**approver_headers, "Idempotency-Key": decision_key, "If-Match": '"1"'},
    )
    assert wrong_version.status_code == 409
    assert wrong_version.json()["code"] == "ACCESS_GRANT_TARGET_CHANGED"
    rejected_self_approval = lifecycle.client.post(
        grant_path + "/approve", json=decision_body,
        headers={**requester_headers, "Idempotency-Key": decision_key, "If-Match": '"2"'},
    )
    assert rejected_self_approval.status_code == 403
    assert rejected_self_approval.json()["code"] == "ACCESS_GRANT_DECISION_DENIED"
    approval_headers = {**approver_headers, "Idempotency-Key": decision_key, "If-Match": '"2"'}
    approved_grant = lifecycle.client.post(
        grant_path + "/approve", json=decision_body, headers=approval_headers,
    )
    assert approved_grant.status_code == 200, approved_grant.text
    assert approved_grant.headers["ETag"] == '"3"'
    approved_body = approved_grant.json()
    assert approved_body["status"] == "Approved" and approved_body["effective"] is False
    assert approved_body["requested_by"] == str(actor)
    assert approved_body["decided_by"] == str(approver_id)
    enable_key = str(uuid4())
    enable_body = {
        "grant_id": grant["grant_id"], "request_version": "3",
        "verification_ref": str(uuid4()), "scope_ref": str(organization),
        "policy_ref": str(role_id), "reason": "启用已经独立核查的接口访问授权",
    }
    premature = lifecycle.client.post(
        grant_path + "/enable", json=enable_body,
        headers={**requester_headers, "Idempotency-Key": enable_key, "If-Match": '"3"'},
    )
    assert premature.status_code == 409, premature.text
    replay = lifecycle.client.post(
        grant_path + "/approve", json=decision_body, headers=approval_headers,
    )
    assert replay.status_code == 200 and replay.json() == approved_body
    changed_replay = lifecycle.client.post(
        grant_path + "/approve", json={**decision_body, "reason": "替换审批依据"},
        headers=approval_headers,
    )
    assert changed_replay.status_code == 409
    assert changed_replay.json()["code"] == "IDEMPOTENCY_CONFLICT"
    original_create = lifecycle.client.post(endpoint, json=create_payload, headers=create_headers)
    assert original_create.status_code == 201 and original_create.json() == approved_body
    original_request = lifecycle.client.post(
        grant_path + "/request", json=request_body, headers=request_headers,
    )
    assert original_request.status_code == 200 and original_request.json() == approved_body
    readback = lifecycle.client.get(grant_path, headers=requester_headers)
    assert readback.status_code == 200 and readback.json() == approved_body, readback.text
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        saved_decision, = connection.execute(
            select(grant_store.decision).where(
                grant_store.decision.c.grant_id == UUID(grant["grant_id"])
            )
        ).mappings().all()
    assert saved_decision["permission_ref"] == permission
    assert saved_decision["separation_ref"] == separation
    assert saved_decision["separation_rule_id"] == approval_rule_id

    lifecycle.grant(["access_grant.verify"])
    unregistered = uuid4()
    lifecycle.grant(["asset_revision.read"], unregistered)
    profile_ref = publish(
        "ACCESS_GRANT_VERIFY_PROFILE",
        {
            "kind": "ACCESS_GRANT_VERIFY_PROFILE",
            "name": "SIMULATED原接口访问核查配置",
            "owner_id": str(actor),
            "resource_kind": "API",
            "resource_id": str(target),
            "resource_revision": str(target_row.revision),
            "scope_ref": str(organization),
            "purpose": actor_purpose,
        },
    )
    verification_headers = {
        **browser_headers(actor), "Idempotency-Key": str(uuid4()), "If-Match": '"3"',
    }
    verify_body = {
        "grant_id": grant["grant_id"], "request_version": "3",
        "profile_ref": str(profile_ref), "scope_ref": str(organization),
    }
    unknown_profile = lifecycle.client.post(
        grant_path + "/verify",
        json={**verify_body, "profile_ref": str(unregistered)},
        headers=verification_headers,
    )
    assert unknown_profile.status_code == 404, unknown_profile.text
    assert unknown_profile.json()["code"] == "ASSET_REVISION_UNAVAILABLE"
    wrong_profile = lifecycle.client.post(
        grant_path + "/verify",
        json={**verify_body, "profile_ref": str(quota_policy_id)},
        headers=verification_headers,
    )
    assert wrong_profile.status_code == 409
    assert wrong_profile.json()["code"] == "ASSET_NOT_PUBLISHED"
    queued = lifecycle.client.post(
        grant_path + "/verify", json=verify_body, headers=verification_headers,
    )
    assert queued.status_code == 202, queued.text
    assert queued.headers["ETag"] == '"4"'
    pending = queued.json()
    assert pending["verification_state"] == "Pending"
    assert pending["effective"] is False and pending["verification_ref"] is None
    queued_replay = lifecycle.client.post(
        grant_path + "/verify", json=verify_body, headers=verification_headers,
    )
    assert queued_replay.status_code == 202 and queued_replay.json() == pending
    stale = lifecycle.client.post(
        grant_path + "/verify", json=verify_body,
        headers={**verification_headers, "Idempotency-Key": str(uuid4())},
    )
    assert stale.status_code == 409 and stale.json()["code"] == "ACCESS_GRANT_VERSION_CHANGED"
    assert lifecycle.client.get(grant_path, headers=verification_headers).json() == pending
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        execution, = connection.execute(text(
            "SELECT v.request_version,v.profile_ref,v.requested_by,r.run_id,r.status AS run_status,"
            "r.input,j.status AS job_status,j.queue,s.node_key,ar.checksum AS profile_checksum "
            "FROM tooling.access_grant_verification_request v "
            "JOIN runtime.run r ON (r.environment_id,r.organization_id,r.run_id)="
            "(v.runtime_environment_id,v.runtime_organization_id,v.run_id) "
            "JOIN runtime.job j ON "
            "(j.environment_id,j.organization_id,j.run_id,j.step_id,j.job_id)="
            "(v.runtime_environment_id,v.runtime_organization_id,v.run_id,v.step_id,v.job_id) "
            "JOIN runtime.step s ON (s.environment_id,s.organization_id,s.run_id,s.step_id)="
            "(j.environment_id,j.organization_id,j.run_id,j.step_id) "
            "JOIN assets.revision ar ON "
            "(ar.environment_id,ar.organization_id,ar.asset_revision_id)="
            "(v.runtime_environment_id,v.runtime_organization_id,v.profile_ref) "
            "WHERE v.grant_id=:grant_id"
        ), {"grant_id": UUID(grant["grant_id"])}).mappings().all()
    assert execution["request_version"] == 4
    assert execution["profile_ref"] == profile_ref and execution["requested_by"] == actor
    assert execution["run_status"] == "Running" and execution["job_status"] == "Ready"
    assert execution["queue"] == execution["node_key"] == VERIFY_QUEUE
    variables = execution["input"]["variables"]
    assert variables["grant_version"] == "4" and variables["profile_version"] == "1"
    assert variables["profile_digest"] == execution["profile_checksum"]
    assert variables["verification"] == verify_body
    assert variables["approval_ref"] == approved_body["decision_ref"]
    assert variables["definition_digest"] == parameter_digest(pending["definition"])

    worker = AccessGrantVerificationWorker(service)
    applicant_access = authorize_browser_access_grant(
        Request({"type": "http", "method": "GET",
                 "headers": [(b"cookie", verification_headers["Cookie"].encode())]}),
        identity=authority,
        action="access_grant.verify",
    )
    with pytest.raises(IdentityFailure) as worker_denial:
        worker.run_once(applicant_access, uuid4())
    assert worker_denial.value.code == "ACCESS_VERIFY_WORKER_REQUIRED"

    consumer = lifecycle.store.read_principal(context.environment_id, service_principal)
    actor_current = lifecycle.store.read_principal(context.environment_id, actor)
    assert consumer is not None and consumer.service_ownership is not None
    assert actor_current is not None
    worker_principal = uuid4()
    worker_record = consumer.model_copy(update={
        "subject": str(uuid4()),
        "principal": consumer.principal.model_copy(update={"principal_id": worker_principal}),
        "grants": tuple(
            item.model_copy(update={"grant_id": uuid4()})
            for item in actor_current.grants
            if item.action in {
                "access_grant.verify", "api.read", "authorization_role.read",
                "asset_revision.read", "asset_content.read", "service_identity.read",
            }
        ),
        "service_ownership": consumer.service_ownership.model_copy(
            update={"approval_ref": uuid4()}
        ),
    })
    lifecycle.store.put_identity(worker_record)
    worker_identity = authority.authenticate_service_token(SecretStr(
        lifecycle.environment.token(sub=worker_record.subject)
    ))
    worker_context = authority.authorize(worker_identity, AccessRequest(
        environment_id=context.environment_id, organization_id=organization,
        resource_id=organization, action="access_grant.verify", purpose=context.purpose,
    ))
    worker_access = SourceAccess(worker_context, worker_identity, None)
    run_scope = RunScope(context.environment_id, organization, execution["run_id"])
    previous_lease = verify_runs.claim_step(run_scope, VERIFY_QUEUE, uuid4(), 1)
    assert previous_lease is not None
    sleep(max(0, (previous_lease.lease_until - datetime.now(UTC)).total_seconds()) + 0.01)
    with pytest.raises(ValueError, match="作业执行资格已经失效"), tooling.begin() as connection:
        set_scope(connection, run_scope)
        worker.complete(connection, worker_access, run_scope, previous_lease)
    assert lifecycle.client.get(grant_path, headers=verification_headers).json() == pending
    owner = uuid4()
    assert worker.run_once(worker_access, owner) is True
    assert worker.run_once(worker_access, owner) is False
    verified = lifecycle.client.get(grant_path, headers=verification_headers)
    assert verified.status_code == 200 and verified.headers["ETag"] == '"5"', verified.text
    verified_body = verified.json()
    assert verified_body["verification_state"] == "Passed"
    assert verified_body["effective"] is False
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        proof, = connection.execute(text(
            "SELECT v.verification_ref,v.source_identity_id,v.profile_digest,a.event_type,"
            "r.status AS run_status,j.status AS job_status,j.fence,s.result_ref,o.content "
            "FROM tooling.access_grant_verification v "
            "JOIN tooling.access_grant_verification_request q USING "
            "(environment_id,organization_id,grant_id,request_version,profile_ref,scope_ref) "
            "JOIN runtime.run r ON (r.environment_id,r.organization_id,r.run_id)="
            "(q.runtime_environment_id,q.runtime_organization_id,q.run_id) "
            "JOIN runtime.job j ON (j.environment_id,j.organization_id,j.run_id,j.job_id)="
            "(r.environment_id,r.organization_id,r.run_id,q.job_id) "
            "JOIN runtime.step s ON (s.environment_id,s.organization_id,s.run_id,s.step_id)="
            "(r.environment_id,r.organization_id,r.run_id,q.step_id) "
            "JOIN runtime.result o ON (o.environment_id,o.organization_id,o.run_id,o.result_ref)="
            "(r.environment_id,r.organization_id,r.run_id,s.result_ref) "
            "JOIN governance.audit_event a ON (a.environment_id,a.organization_id,a.event_id)="
            "(r.environment_id,r.organization_id,v.source_check_ref) "
            "WHERE v.grant_id=:grant_id"
        ), {"grant_id": UUID(grant["grant_id"])}).mappings().all()
    assert proof["source_identity_id"] == worker_principal
    assert proof["profile_digest"] == execution["profile_checksum"]
    assert proof["run_status"] == "Succeeded" and proof["job_status"] == "Completed"
    assert proof["fence"] == previous_lease.fence + 1
    assert proof["event_type"] == "access_grant.verification_recorded"
    assert proof["verification_ref"] == proof["result_ref"]
    assert proof["verification_ref"] == UUID(verified_body["verification_ref"])
    assert proof["content"]["run_id"] == str(execution["run_id"])
    assert proof["content"]["status"] == "Passed"

    enable_body = {
        **enable_body,
        "request_version": "5",
        "verification_ref": verified_body["verification_ref"],
    }
    enable_headers = {**verification_headers, "Idempotency-Key": enable_key, "If-Match": '"5"'}
    denied = lifecycle.client.post(
        grant_path + "/enable", json=enable_body,
        headers={**approver_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"5"'},
    )
    assert denied.status_code == 403, denied.text
    wrong_proof = lifecycle.client.post(
        grant_path + "/enable", json={**enable_body, "verification_ref": str(uuid4())},
        headers=enable_headers,
    )
    assert wrong_proof.status_code == 409, wrong_proof.text
    enabled = lifecycle.client.post(
        grant_path + "/enable", json=enable_body, headers=enable_headers,
    )
    assert enabled.status_code == 200 and enabled.headers["ETag"] == '"6"', enabled.text
    enabled_body = enabled.json()
    assert enabled_body["enforcement_state"] == "ENABLED" and enabled_body["effective"] is False
    assert enabled_body["verification_ref"] == verified_body["verification_ref"]
    replay_enable = lifecycle.client.post(
        grant_path + "/enable", json=enable_body, headers=enable_headers,
    )
    assert replay_enable.status_code == 200 and replay_enable.json() == enabled_body
    changed_enable = lifecycle.client.post(
        grant_path + "/enable", json={**enable_body, "reason": "变更原启用依据"},
        headers=enable_headers,
    )
    assert changed_enable.status_code == 409, changed_enable.text
    read_enabled = lifecycle.client.get(grant_path, headers=enable_headers)
    assert read_enabled.status_code == 200 and read_enabled.json() == enabled_body

    call_grants = tuple(
        actor_current.grants[0].model_copy(update={
            "grant_id": uuid4(), "resource_id": organization, "action": action,
        })
        for action in ("tool.invoke", "tool.execute", "access_grant.consume")
    )
    source_actions = {
        "api.read", "authorization_role.read", "asset_revision.read",
        "asset_content.read", "service_identity.read",
    }
    source_grants = tuple(
        item.model_copy(update={"grant_id": uuid4()})
        for item in actor_current.grants if item.action in source_actions
    )
    consumer = consumer.model_copy(update={
        "grants": (*consumer.grants, *call_grants, *source_grants),
        "policy_version": str(int(consumer.policy_version) + 1),
    })
    lifecycle.store.put_identity(consumer)

    def authorize_tooling(
        request: Request, _resource: UUID, action: str,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
        authenticated_tooling = authority.authenticate(request, credentials)
        trusted = authority.authorize(authenticated_tooling, AccessRequest(
            environment_id=actor_current.environment_id, organization_id=organization,
            resource_id=organization, action=action, purpose=actor_purpose,
        ))
        return authenticated_tooling, trusted

    consumer_worker = AccessGrantConsumer(service)
    install_tooling(
        application, engine=tooling, audit=service.audit,
        policies=service.retention, authorize=authorize_tooling, grant_consumer=consumer_worker,
    )
    consumer_subject = consumer.subject
    consumer_headers = {
        "Authorization": "Bearer " + lifecycle.environment.token(sub=consumer_subject),
    }

    def current_consumer_access() -> SourceAccess:
        authenticated_consumer = authority.authenticate_service_token(SecretStr(
            lifecycle.environment.token(sub=consumer_subject)
        ))
        consumer_scope = authority.authorize(authenticated_consumer, AccessRequest(
            environment_id=actor_current.environment_id, organization_id=organization,
            resource_id=organization, action="access_grant.consume", purpose=actor_purpose,
        ))
        return SourceAccess(consumer_scope, authenticated_consumer, None)

    call_path = "/api/v1/tooling/tools/TOOL-METRICS/calls"
    query_arguments = {
        "store_id": "GZ-TH-0248", "report_date": "2026-11-07",
    }
    awaiting_receipt = lifecycle.client.post(
        call_path, headers=consumer_headers,
        json={"arguments": query_arguments, "idempotency_key": str(uuid4())},
    )
    assert awaiting_receipt.status_code == 403, awaiting_receipt.text
    assert awaiting_receipt.json()["code"] == "ACCESS_GRANT_NOT_EFFECTIVE"

    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        receipt, = connection.execute(text(
            "SELECT c.operation,c.state,c.consumer_id,c.policy_version,c.verification_ref,"
            "c.enforced_at,a.event_type,a.object_version "
            "FROM tooling.access_grant_consumer_receipt c "
            "JOIN governance.audit_event a ON (a.environment_id,a.organization_id,a.event_id)="
            "(c.environment_id::uuid,c.organization_id::uuid,c.audit_event_id) "
            "WHERE c.grant_id=:grant_id"
        ), {"grant_id": UUID(grant["grant_id"])}).mappings().all()
        enable_event_id = connection.scalar(text(
            "SELECT event_id FROM runtime.outbox WHERE aggregate_id=:grant_id "
            "AND event_type='access_grant.enable'"
        ), {"grant_id": UUID(grant["grant_id"])})
    assert receipt["operation"] == "ENABLE" and receipt["state"] == "Pending"
    assert receipt["consumer_id"] == definition.consumer.consumer_id
    assert str(receipt["policy_version"]) == enabled_body["policy_version"]
    assert receipt["verification_ref"] == proof["verification_ref"]
    assert receipt["enforced_at"] is None
    assert receipt["event_type"] == "access_grant.enable" and str(receipt["object_version"]) == "6"

    assert isinstance(enable_event_id, UUID)
    assert consumer_worker.run_once(current_consumer_access()) is True
    assert consumer_worker.reconcile_event(current_consumer_access(), enable_event_id) is False
    effective = lifecycle.client.get(grant_path, headers=enable_headers)
    assert effective.status_code == 200 and effective.headers["ETag"] == '"6"', effective.text
    assert effective.json()["effective"] is True
    call_input = {"arguments": query_arguments, "idempotency_key": str(uuid4())}
    metrics = lifecycle.client.post(call_path, headers=consumer_headers, json=call_input)
    assert metrics.status_code == 200, metrics.text
    source_result = metrics.json()
    assert source_result["decision"] == "Allow" and source_result["outcome"] == "Succeeded"
    assert source_result["response"]["source_version"] == "SIMULATED-ERP-SALES-20261107"
    assert source_result["response"]["store_id"] == "GZ-TH-0248"
    assert source_result["response"]["sales"] == 86420.0
    call_authority = source_result["request"]["access_grant"]
    assert call_authority["grant_id"] == grant["grant_id"]
    assert call_authority["grant_version"] == "6"
    denied_scope = lifecycle.client.post(
        call_path, headers=consumer_headers,
        json={"arguments": {**query_arguments, "store_id": "UNKNOWN-STORE"},
              "idempotency_key": str(uuid4())},
    )
    assert denied_scope.status_code == 200 and denied_scope.json()["decision"] == "Deny"

    disable_body = {
        "grant_id": grant["grant_id"], "request_version": "6",
        "scope_ref": str(organization), "policy_ref": str(role_id),
        "reason": "暂停接口授权以复核源配置",
    }
    disable_headers = {
        **verification_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"6"',
    }
    unauthorized_disable = lifecycle.client.post(
        grant_path + "/disable", json=disable_body,
        headers={**approver_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"6"'},
    )
    assert unauthorized_disable.status_code == 403, unauthorized_disable.text
    wrong_scope = lifecycle.client.post(
        grant_path + "/disable", json={**disable_body, "scope_ref": str(uuid4())},
        headers=disable_headers,
    )
    assert wrong_scope.status_code == 409, wrong_scope.text
    lifecycle.store.put_identity(consumer.model_copy(update={
        "enabled": False, "policy_version": str(int(consumer.policy_version) + 1),
    }))
    unavailable_consumer = lifecycle.client.get(grant_path, headers=disable_headers)
    assert unavailable_consumer.status_code == 403
    assert unavailable_consumer.json()["code"] == "SERVICE_CONSUMER_DENIED"
    disabled = lifecycle.client.post(
        grant_path + "/disable", json=disable_body, headers=disable_headers,
    )
    assert disabled.status_code == 200 and disabled.headers["ETag"] == '"7"', disabled.text
    assert disabled.json()["status"] == "Approved"
    assert disabled.json()["enforcement_state"] == "DISABLED"
    assert disabled.json()["effective"] is False
    saved_disabled = lifecycle.client.get(grant_path, headers=disable_headers)
    assert saved_disabled.status_code == 200 and saved_disabled.json() == disabled.json()
    consumer = consumer.model_copy(update={"policy_version": str(int(consumer.policy_version) + 2)})
    lifecycle.store.put_identity(consumer)
    stopped_call = lifecycle.client.post(call_path, headers=consumer_headers, json=call_input)
    assert stopped_call.status_code == 403
    assert stopped_call.json()["code"] == "ACCESS_GRANT_NOT_EFFECTIVE"
    assert consumer_worker.reconcile_event(current_consumer_access(), enable_event_id) is True
    assert consumer_worker.reconcile_event(current_consumer_access(), enable_event_id) is False
    after_late_event = lifecycle.client.post(call_path, headers=consumer_headers, json=call_input)
    assert after_late_event.status_code == 403
    assert after_late_event.json()["code"] == "ACCESS_GRANT_NOT_EFFECTIVE"

    revoke_body = {**disable_body, "request_version": "7", "reason": "结束原接口消费授权"}
    revoke_headers = {
        **verification_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"7"',
    }
    stale_revoke = lifecycle.client.post(
        grant_path + "/revoke", json={**revoke_body, "request_version": "6"},
        headers={**revoke_headers, "If-Match": '"6"'},
    )
    assert stale_revoke.status_code == 409, stale_revoke.text
    revoked = lifecycle.client.post(
        grant_path + "/revoke", json=revoke_body, headers=revoke_headers,
    )
    assert revoked.status_code == 200 and revoked.headers["ETag"] == '"8"', revoked.text
    revoked_body = revoked.json()
    assert revoked_body["status"] == "Revoked" and revoked_body["effective"] is False
    assert revoked_body["enforcement_state"] == "DISABLED"
    assert revoked_body["revoked_by"] == str(actor) and revoked_body["revoked_at"] is not None
    assert revoked_body["decision_ref"] == approved_body["decision_ref"]
    assert revoked_body["verification_ref"] == verified_body["verification_ref"]
    retrieve_revoked = lifecycle.client.get(grant_path, headers=revoke_headers)
    assert retrieve_revoked.status_code == 200 and retrieve_revoked.json() == revoked_body
    for action, body, headers in (
        ("disable", disable_body, disable_headers), ("revoke", revoke_body, revoke_headers),
    ):
        same_request = lifecycle.client.post(grant_path + "/" + action, json=body, headers=headers)
        assert same_request.status_code == 200 and same_request.json() == revoked_body
    changed_revoke = lifecycle.client.post(
        grant_path + "/revoke", json={**revoke_body, "reason": "替换原撤销原因"},
        headers=revoke_headers,
    )
    assert changed_revoke.status_code == 409, changed_revoke.text
    restart_revoked = lifecycle.client.post(
        grant_path + "/enable", json={**enable_body, "request_version": "8"},
        headers={**enable_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"8"'},
    )
    assert restart_revoked.status_code == 409, restart_revoked.text
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        changes = connection.execute(text(
            "SELECT c.operation,c.state,c.verification_ref,c.receipt_id,c.supersedes_receipt_id,"
            "c.audit_event_id,a.object_version,c.enforced_at,o.event_type,k.reason "
            "FROM tooling.access_grant_consumer_receipt c "
            "JOIN governance.audit_event a ON (a.environment_id,a.organization_id,a.event_id)="
            "(c.environment_id::uuid,c.organization_id::uuid,c.audit_event_id) "
            "JOIN runtime.outbox o ON (o.environment_id,o.organization_id,o.aggregate_id,"
            "o.aggregate_version)=(a.environment_id,a.organization_id,c.grant_id,a.object_version) "
            "JOIN tooling.access_grant_command k ON (k.environment_id,k.organization_id,"
            "k.grant_id,k.result_version)=(c.environment_id,c.organization_id,"
            "c.grant_id,o.aggregate_version) "
            "WHERE c.grant_id=:grant_id AND c.state='Pending' ORDER BY c.receipt_version"
        ), {"grant_id": UUID(grant["grant_id"])}).mappings().all()
    assert [row["operation"] for row in changes] == ["ENABLE", "DISABLE", "REVOKE"]
    assert [row["event_type"] for row in changes] == [
        "access_grant.enable", "access_grant.disable", "access_grant.revoke",
    ]
    assert [str(row["object_version"]) for row in changes] == ["6", "7", "8"]
    assert changes[0]["supersedes_receipt_id"] is None
    assert [row["reason"] for row in changes] == [
        enable_body["reason"], disable_body["reason"], revoke_body["reason"],
    ]
    assert all(
        row["state"] == "Pending"
        and row["verification_ref"] == proof["verification_ref"]
        and row["enforced_at"] is None for row in changes
    )
    assert str(changes[-1]["audit_event_id"]) == revoked_body["revocation_ref"]
    assert consumer_worker.run_once(current_consumer_access()) is True
    assert consumer_worker.reconcile_event(current_consumer_access(), enable_event_id) is False
    denied_after_revoke = lifecycle.client.post(
        call_path, headers=consumer_headers,
        json={**call_input, "idempotency_key": str(uuid4())},
    )
    assert denied_after_revoke.status_code == 403
    assert denied_after_revoke.json()["code"] == "ACCESS_GRANT_NOT_EFFECTIVE"
    direct_source = lifecycle.client.get(
        "/api/v1/tooling/business/stores/GZ-TH-0248/metrics",
        headers=consumer_headers, params={"report_date": query_arguments["report_date"]},
    )
    assert direct_source.status_code == 403
    assert direct_source.json()["code"] == "ACCESS_GRANT_NOT_EFFECTIVE"
    with tooling.begin() as connection:
        service.set_scope(connection, current_consumer_access())
        applied = connection.execute(text(
            "SELECT c.operation,c.receipt_id,c.supersedes_receipt_id,a.object_version,a.actor_id "
            "FROM tooling.access_grant_consumer_receipt c "
            "JOIN governance.audit_event a ON (a.environment_id,a.organization_id,a.event_id)="
            "(c.environment_id::uuid,c.organization_id::uuid,c.audit_event_id) "
            "WHERE c.grant_id=:grant_id AND c.state='Applied' ORDER BY c.receipt_version"
        ), {"grant_id": UUID(grant["grant_id"])}).mappings().all()
    assert [item["operation"] for item in applied] == ["ENABLE", "DISABLE", "REVOKE"]
    assert [str(item["object_version"]) for item in applied] == ["6", "7", "8"]
    assert all(item["actor_id"] == service_principal for item in applied)
    assert [item["supersedes_receipt_id"] for item in applied] == [
        item["receipt_id"] for item in changes
    ]
    assert str(applied[0]["receipt_id"]) == call_authority["receipt_id"]

    unapproved = lifecycle.client.post(
        endpoint, json=create_payload,
        headers={**verification_headers, "Idempotency-Key": str(uuid4())},
    )
    assert unapproved.status_code == 201, unapproved.text
    draft_id = unapproved.json()["grant_id"]
    revoked_draft = lifecycle.client.post(
        f"{endpoint}/{draft_id}/revoke",
        json={**revoke_body, "grant_id": draft_id, "request_version": "1"},
        headers={**verification_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"1"'},
    )
    assert revoked_draft.status_code == 200, revoked_draft.text
    assert revoked_draft.json()["status"] == "Revoked"
    assert revoked_draft.json()["decision_ref"] is None
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        assert connection.scalar(text(
            "SELECT count(*) FROM tooling.access_grant_consumer_receipt WHERE grant_id=:grant_id"
        ), {"grant_id": UUID(draft_id)}) == 0

    next_grant = lifecycle.client.post(
        endpoint, json=create_payload,
        headers={**verification_headers, "Idempotency-Key": str(uuid4())},
    )
    assert next_grant.status_code == 201, next_grant.text
    next_id = next_grant.json()["grant_id"]
    next_path = f"{endpoint}/{next_id}"
    for action, body, headers, version, status in (
        ("request", request_body, verification_headers, "1", 200),
        ("approve", decision_body, approver_headers, "2", 200),
        ("verify", verify_body, verification_headers, "3", 202),
    ):
        action_result = lifecycle.client.post(
            next_path + "/" + action, json={**body, "grant_id": next_id},
            headers={**headers, "Idempotency-Key": str(uuid4()), "If-Match": f'"{version}"'},
        )
        assert action_result.status_code == status, action_result.text
    with tooling.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id',:environment,true),"
                 "set_config('senly.organization_id',:organization,true)"),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        next_run = connection.scalar(text(
            "SELECT run_id FROM tooling.access_grant_verification_request WHERE grant_id=:grant_id"
        ), {"grant_id": UUID(next_id)})
    assert isinstance(next_run, UUID)
    next_scope = RunScope(context.environment_id, organization, next_run)
    active_lease = verify_runs.claim_step(next_scope, VERIFY_QUEUE, owner, 60)
    assert active_lease is not None
    revoked_pending = lifecycle.client.post(
        next_path + "/revoke", json={**revoke_body, "grant_id": next_id, "request_version": "4"},
        headers={**verification_headers, "Idempotency-Key": str(uuid4()), "If-Match": '"4"'},
    )
    assert revoked_pending.status_code == 200, revoked_pending.text
    with tooling.begin() as connection:
        service.set_scope(connection, worker_access)
        worker.complete(connection, worker_access, next_scope, active_lease)
    with tooling.begin() as connection:
        service.set_scope(connection, worker_access)
        stopped = connection.execute(text(
            "SELECT r.status AS run_status,s.status AS step_status,j.status AS job_status,"
            "s.result_ref,j.lease_owner, a.status AS attempt_status "
            "FROM runtime.run r JOIN runtime.step s USING (environment_id,organization_id,run_id) "
            "JOIN runtime.job j USING (environment_id,organization_id,run_id,step_id) "
            "JOIN runtime.step_attempt a ON (j.environment_id,j.organization_id,j.job_id,j.fence)="
            "(a.environment_id,a.organization_id,a.job_id,a.fence) "
            "WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id "
            "AND r.run_id=:run_id"
        ), next_scope.parameters()).mappings().one()
    assert stopped["run_status"] == "Rejected"
    assert stopped["step_status"] == "Cancelled" and stopped["job_status"] == "Cancelled"
    assert stopped["attempt_status"] == "Cancelled"
    assert stopped["result_ref"] is None and stopped["lease_owner"] is None
    assert worker.run_once(worker_access, owner) is False
    revoked_readback = lifecycle.client.get(next_path, headers=verification_headers)
    assert revoked_readback.status_code == 200
    assert revoked_readback.json()["verification_state"] == "NOT_RUN"
    assert revoked_readback.json()["verification_ref"] is None
    assert revoked_readback.json()["effective"] is False

    if browser_output:
        def process_browser_work() -> bool:
            signed_worker = authority.authenticate_service_token(SecretStr(
                lifecycle.environment.token(sub=worker_record.subject)
            ))
            verify_access = SourceAccess(worker_context, signed_worker, None)
            verified = worker.run_once(verify_access, owner)
            applied = consumer_worker.run_once(current_consumer_access())
            return verified or applied

        exercise_t14(
            application,
            lifecycle.environment,
            Path(browser_output),
            actor_record.subject,
            approver_record.subject,
            consumer_subject,
            {
                "api": "API-TOOL-METRICS", "consumer": str(service_resource),
                "quota": str(quota_policy_id), "role": str(role_id),
                "valid_from": definition.model_dump(mode="json")["valid_from"],
                "profile": str(profile_ref),
                "tool_call_path": call_path,
                "store_id": query_arguments["store_id"],
                "report_date": query_arguments["report_date"],
            },
            process_browser_work,
        )

    context = authority.authorize(authenticated, AccessRequest(
        environment_id=context.environment_id, organization_id=organization, resource_id=role_id,
        action="authorization_role.read", purpose=context.purpose,
    ))

    def read_model_revision(
        connection: Connection,
        current: TrustedExecutionContext,
        kind: AuthorizationResourceKind,
        resource_id: UUID,
    ) -> str:
        assert kind == AuthorizationResourceKind.MODEL
        asset_authorize(connection, current, resource_id, "model.read")
        revision = connection.scalar(
            text(
                "SELECT revision FROM model_gateway.model_resource "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND model_id=:model FOR SHARE"
            ),
            {
                "environment": current.environment_id,
                "organization": current.organization_id,
                "model": resource_id,
            },
        )
        if revision is None:
            raise IdentityFailure(404, "MODEL_UNAVAILABLE", "当前范围没有该模型")
        return str(revision)

    simulated_grants = SimulatedRoleGrants(
        directory,
        assets,
        read_model_revision,
        AuditStore(directory.schemas),
        SimulatedRetentionPolicySource(
            (
                RetentionPolicy(
                    environment_id=context.environment_id,
                    organization_id=organization,
                    retention_policy_id=uuid4(),
                    source_ref="SIMULATED-role-audit",
                    valid_from=now - timedelta(minutes=1),
                    valid_until=now + timedelta(hours=1),
                ),
            )
        ),
    )
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        granted = simulated_grants.grant(
            connection, context, authenticated, role_id, service_principal,
            AuthorizationResourceKind.MODEL, model.model_id, model.revision,
            ("model.verify",), organization, now, now + timedelta(minutes=5),
        )
        repeated = simulated_grants.grant(
            connection, context, authenticated, role_id, service_principal,
            AuthorizationResourceKind.MODEL, model.model_id, model.revision,
            ("model.verify",), organization, now, now + timedelta(minutes=5),
        )
        assert repeated == granted
        assert granted[0].approval_ref == UUID(approved.json()["decision_ref"])
        with pytest.raises(DBAPIError) as waiting, gateway.begin() as writer:
            writer.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {"environment": str(context.environment_id), "organization": str(organization)},
            )
            writer.execute(text("SET LOCAL lock_timeout = '200ms'"))
            writer.execute(
                text(
                    "UPDATE model_gateway.model_resource SET version=version+1, "
                    "document=jsonb_set(document,'{version}',to_jsonb((version+1)::text)) "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND model_id=:model"
                ),
                {
                    "environment": context.environment_id,
                    "organization": organization,
                    "model": model.model_id,
                },
            )
        assert isinstance(waiting.value.orig, psycopg.Error)
        assert waiting.value.orig.sqlstate == "55P03"
        with pytest.raises(IdentityFailure):
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, model.revision,
                ("model.enable",), organization, now, now + timedelta(minutes=5),
            )
        with pytest.raises(IdentityFailure):
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, "999",
                ("model.verify",), organization, now, now + timedelta(minutes=5),
            )
    saved_service = lifecycle.store.read_principal(context.environment_id, service_principal)
    assert saved_service is not None and granted[0] in saved_service.grants
    with pytest.raises(DBAPIError) as immutable_model, lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        connection.execute(
            text(
                "UPDATE model_gateway.model_resource SET model_id=:replacement "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND model_id=:model"
            ),
            {
                "replacement": uuid4(),
                "environment": context.environment_id,
                "organization": organization,
                "model": model.model_id,
            },
        )
    assert isinstance(immutable_model.value.orig, psycopg.Error)
    assert immutable_model.value.orig.sqlstate == "23514"
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        employee_grants = simulated_grants.grant(
            connection, context, authenticated, role_id, actor,
            AuthorizationResourceKind.MODEL, model.model_id, model.revision,
            ("model.verify",), organization, now, now + timedelta(minutes=5),
        )
        assert employee_grants[0].approval_ref == UUID(approved.json()["decision_ref"])
    actor_record = lifecycle.store.read_principal(context.environment_id, actor)
    assert actor_record is not None
    lifecycle.store.put_identity(
        actor_record.model_copy(
            update={
                "memberships": (actor_record.memberships[0].model_copy(update={"role_ids": []}),),
                "policy_version": str(int(actor_record.policy_version) + 1),
            }
        )
    )
    context = authority.authorize(authenticated, AccessRequest(
        environment_id=context.environment_id, organization_id=organization, resource_id=role_id,
        action="authorization_role.read", purpose=context.purpose,
    ))
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        with pytest.raises(IdentityFailure) as missing_role:
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, model.revision,
                ("model.verify",), organization, now, now + timedelta(minutes=5),
            )
        assert missing_role.value.code == "SIMULATED_ROLE_DENIED"
    changed_actor = lifecycle.store.read_principal(context.environment_id, actor)
    assert changed_actor is not None
    lifecycle.store.put_identity(
        changed_actor.model_copy(
            update={
                "memberships": (actor_record.memberships[0],),
                "policy_version": str(int(changed_actor.policy_version) + 1),
            }
        )
    )
    context = authority.authorize(authenticated, AccessRequest(
        environment_id=context.environment_id, organization_id=organization, resource_id=role_id,
        action="authorization_role.read", purpose=context.purpose,
    ))
    assert saved_service.service_ownership is not None
    lifecycle.store.put_identity(
        saved_service.model_copy(
            update={
                "service_ownership": saved_service.service_ownership.model_copy(
                    update={"responsible_employee_id": uuid4()}
                ),
                "policy_version": str(int(saved_service.policy_version) + 1),
            }
        )
    )
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        with pytest.raises(IdentityFailure) as changed_owner:
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, model.revision,
                ("model.verify",), organization, now, now + timedelta(minutes=5),
            )
        assert changed_owner.value.code == "SIMULATED_RECIPIENT_DENIED"
    changed_service = lifecycle.store.read_principal(context.environment_id, service_principal)
    assert changed_service is not None
    lifecycle.store.put_identity(
        saved_service.model_copy(
            update={"policy_version": str(int(changed_service.policy_version) + 1)}
        )
    )
    with pytest.raises(DBAPIError) as immutable, tooling.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        connection.execute(
            text(
                "UPDATE assets.revision SET asset_revision_id=:replacement WHERE "
                "environment_id=:environment AND organization_id=:organization "
                "AND asset_revision_id=:revision"
            ),
            {
                "replacement": uuid4(),
                "environment": context.environment_id,
                "organization": organization,
                "revision": permission,
            },
        )
    assert isinstance(immutable.value.orig, psycopg.Error)
    assert immutable.value.orig.sqlstate == "P0001"
    current = lifecycle.store.read_principal(context.environment_id, actor)
    assert current is not None
    lifecycle.store.put_identity(
        current.model_copy(
            update={
                "grants": tuple(
                    grant
                    for grant in current.grants
                    if not (
                        grant.resource_id == permission and grant.action == "asset_revision.read"
                    )
                ),
                "policy_version": str(int(current.policy_version) + 1),
            }
        )
    )
    with tooling.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(context.environment_id), "organization": str(organization)},
        )
        with pytest.raises(IdentityFailure) as denied:
            source.read(connection, context, authenticated, definition, actor)
        assert denied.value.code == "RESOURCE_ACCESS_DENIED"
    context = authority.authorize(authenticated, AccessRequest(
        environment_id=context.environment_id, organization_id=organization, resource_id=role_id,
        action="authorization_role.read", purpose=context.purpose,
    ))
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        with pytest.raises(IdentityFailure) as denied_grant:
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, model.revision,
                ("model.verify",), organization, now, now + timedelta(minutes=5),
            )
        assert denied_grant.value.code == "RESOURCE_ACCESS_DENIED"
    lifecycle.grant(["asset_revision.read"], permission)
    lifecycle.grant(["service_identity.revoke"], service_resource)
    revoked_service = lifecycle.client.post(
        f"/api/v1/service-identities/{service_resource}/revoke",
        json=state_input("2"),
        headers=lifecycle.headers(key="SIMULATED-role-service-revoke", version="2"),
    )
    assert revoked_service.status_code == 200, revoked_service.text
    context = authority.authorize(authenticated, AccessRequest(
        environment_id=context.environment_id, organization_id=organization, resource_id=role_id,
        action="authorization_role.read", purpose=context.purpose,
    ))
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        with pytest.raises(IdentityFailure):
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, model.revision,
                ("model.verify",), organization, now, now + timedelta(minutes=5),
            )
    lifecycle.grant(["authorization_role.disable"], role_id)
    disabled = lifecycle.client.post(
        f"/api/v1/authorization-roles/{role_id}/disable",
        json=state_input("3"),
        headers=lifecycle.headers(key="SIMULATED-role-disabled", version="3"),
    )
    assert disabled.status_code == 200, disabled.text
    context = authority.authorize(authenticated, AccessRequest(
        environment_id=context.environment_id, organization_id=organization, resource_id=role_id,
        action="authorization_role.read", purpose=context.purpose,
    ))
    with lifecycle.store.transaction() as connection:
        connection.execute(
            text("SELECT set_config('senly.organization_id',:organization,true)"),
            {"organization": str(organization)},
        )
        with pytest.raises(IdentityFailure) as disabled_role:
            simulated_grants.grant(
                connection, context, authenticated, role_id, service_principal,
                AuthorizationResourceKind.MODEL, model.model_id, model.revision,
                ("model.verify",), organization, now, now + timedelta(minutes=5),
            )
        assert disabled_role.value.code == "SIMULATED_ROLE_DENIED"
    tooling.dispose()
    asset_engine.dispose()
    gateway.dispose()
