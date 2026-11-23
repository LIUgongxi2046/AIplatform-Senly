import hashlib

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from senly.contracts.core_models import SessionScope
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest
from senly.identity.service import IdentityService
from senly.tooling.access_grant_authority import SourceAccess, SourceAccessAuthority
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from test_management_lifecycle import LifecycleEnvironment, lifecycle
from test_session_scope import login, selection

__all__ = ["lifecycle"]


def test_source_access_rechecks_selected_session(lifecycle: LifecycleEnvironment) -> None:
    lifecycle.grant(["access_grant.read"])
    record = lifecycle.store.read_principal(
        lifecycle.environment.settings.environment_id,
        lifecycle.environment.identity.principal.principal_id,
    )
    assert record is not None
    lifecycle.environment.identity = record
    application = lifecycle.client.app
    assert isinstance(application, FastAPI)
    directory = application.state.identity_directory
    identity = application.state.identity_service
    assert isinstance(directory, IdentityDirectory) and isinstance(identity, IdentityService)
    headers = login(lifecycle.environment, lifecycle.client)
    body = selection(lifecycle.environment)
    selected = lifecycle.client.post(
        "/api/v1/session/scope",
        json=body,
        headers={**headers, "Idempotency-Key": "SIMULATED-access-scope"},
    )
    assert selected.status_code == 200, selected.text
    session_scope = SessionScope.model_validate(selected.json()["current_scope"])
    digest = hashlib.sha256(lifecycle.client.cookies["senly_session"].encode()).hexdigest()
    authenticated = identity.authenticate_session_reference(SecretStr(digest))
    context = identity.authorize(
        authenticated,
        AccessRequest(
            environment_id=session_scope.environment_id,
            organization_id=session_scope.organization_id,
            resource_id=session_scope.organization_id,
            action="access_grant.read",
            purpose=session_scope.purpose,
        ),
    )
    access = SourceAccess(context, authenticated, session_scope)
    source = SourceAccessAuthority(directory)
    tooling = create_engine(
        lifecycle.store.engine.url.set(username="senly_tooling"), hide_parameters=True
    )

    def set_scope(connection: Connection) -> None:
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

    with tooling.begin() as connection:
        set_scope(connection)
        assert not connection.scalar(
            text("SELECT has_table_privilege(current_user,'identity.session_scope','UPDATE')")
        )
        assert (
            source.require_current(connection, access, "read").principal.principal_id
            == context.executor_id
        )
    switched = lifecycle.client.post(
        "/api/v1/session/scope",
        json={**body, "expected_scope_version": "1"},
        headers={**headers, "Idempotency-Key": "SIMULATED-access-next"},
    )
    assert switched.status_code == 200, switched.text
    with tooling.begin() as connection:
        set_scope(connection)
        with pytest.raises(IdentityFailure) as changed:
            source.require_current(connection, access, "read")
        assert changed.value.code == "ACCESS_GRANT_SCOPE_DENIED"
    latest = SessionScope.model_validate(switched.json()["current_scope"])
    current_access = SourceAccess(context, authenticated, latest)
    record = lifecycle.store.read_principal(context.environment_id, context.executor_id)
    assert record is not None
    lifecycle.store.put_identity(
        record.model_copy(
            update={
                "grants": tuple(
                    grant for grant in record.grants if grant.action != "access_grant.read"
                ),
                "policy_version": str(int(record.policy_version) + 1),
            }
        )
    )
    with tooling.begin() as connection:
        set_scope(connection)
        with pytest.raises(IdentityFailure):
            source.require_current(connection, current_access, "read")
    tooling.dispose()
