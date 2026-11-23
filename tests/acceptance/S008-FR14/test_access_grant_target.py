from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.contracts.capability_models import AccessGrantRequestInput
from senly.governance.audit import AuditStore
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest
from senly.identity.organizations import RetentionPolicy, SimulatedRetentionPolicySource
from senly.identity.service import IdentityService
from senly.tooling import store
from senly.tooling.access_grant_targets import AccessGrantTargetSource
from senly.tooling.service import seed_reference_data
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_management_lifecycle import LifecycleEnvironment, lifecycle

__all__ = ["lifecycle"]


def test_current_target_authority_and_locked_revision(lifecycle: LifecycleEnvironment) -> None:
    application = lifecycle.client.app
    assert isinstance(application, FastAPI)
    directory = application.state.identity_directory
    authority = application.state.identity_service
    assert isinstance(directory, IdentityDirectory) and isinstance(authority, IdentityService)
    actor = lifecycle.environment.identity.principal.principal_id
    environment = lifecycle.environment.settings.environment_id
    organization = lifecycle.environment.identity.memberships[0].organization_id
    now = datetime.now(UTC)
    tooling = create_engine(
        lifecycle.store.engine.url.set(username="senly_tooling"), hide_parameters=True
    )
    policy = RetentionPolicy(
        environment_id=environment,
        organization_id=organization,
        retention_policy_id=uuid4(),
        source_ref="SIMULATED-target-retention",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
    )
    seed_reference_data(
        tooling,
        environment,
        organization,
        actor_id=actor,
        audit=AuditStore(directory.schemas),
        policies=SimulatedRetentionPolicySource((policy,)),
    )

    def scope(connection: Connection) -> None:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(environment), "organization": str(organization)},
        )

    with tooling.begin() as connection:
        scope(connection)
        target = connection.execute(
            select(store.api_registry.c.resource_id, store.api_registry.c.revision).where(
                store.api_registry.c.environment_id == str(environment),
                store.api_registry.c.organization_id == str(organization),
                store.api_registry.c.api_id == "API-TOOL-METRICS",
            )
        ).one()
    target_id = UUID(str(target.resource_id))
    lifecycle.grant(["api.read"], target_id)
    authenticated = authority.authenticate(
        Request({"type": "http", "headers": []}),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=lifecycle.token),
    )
    current = authority.read_current(authenticated)
    context = authority.authorize(
        authenticated,
        AccessRequest(
            environment_id=environment,
            organization_id=organization,
            resource_id=target_id,
            action="api.read",
            purpose=current.grants[0].purpose,
        ),
    )
    definition = AccessGrantRequestInput.model_validate(
        {
            "resource_kind": "API",
            "resource_id": target_id,
            "resource_revision": str(target.revision),
            "consumer": {"kind": "SERVICE", "consumer_id": uuid4()},
            "scope_ref": organization,
            "actions": ["api.read"],
            "purpose": context.purpose,
            "budget_scope_id": None,
            "quota_policy_ref": uuid4(),
            "valid_from": now,
            "expires_at": now + timedelta(minutes=5),
            "policy_ref": uuid4(),
            "replaces_grant_id": None,
            "reason": "SIMULATED目标读取",
        }
    )
    source = AccessGrantTargetSource(directory)
    with tooling.begin() as connection:
        scope(connection)
        assert source.read(connection, context, authenticated, definition).resource_id == target_id
        with pytest.raises(IdentityFailure) as stale:
            source.read(
                connection,
                context,
                authenticated,
                definition.model_copy(update={"resource_revision": "999"}),
            )
        assert stale.value.code == "ACCESS_TARGET_CHANGED"
        with pytest.raises(DBAPIError) as waiting, tooling.begin() as writer:
            scope(writer)
            writer.execute(text("SET LOCAL lock_timeout = '200ms'"))
            writer.execute(
                update(store.api_registry)
                .where(store.api_registry.c.resource_id == target_id)
                .values(revision=target.revision + 1)
            )
        assert getattr(waiting.value.orig, "sqlstate", None) == "55P03"
    lifecycle.store.put_identity(
        current.model_copy(
            update={
                "grants": tuple(
                    grant for grant in current.grants if grant.resource_id != target_id
                ),
                "policy_version": str(int(current.policy_version) + 1),
            }
        )
    )
    with tooling.begin() as connection:
        scope(connection)
        with pytest.raises(IdentityFailure) as denied:
            source.read(connection, context, authenticated, definition)
        assert denied.value.code == "RESOURCE_ACCESS_DENIED"
    tooling.dispose()
