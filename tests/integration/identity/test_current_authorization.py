from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import UTC, datetime
from threading import Event
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.security import HTTPAuthorizationCredentials
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import IdentityRecord, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from tests.integration.identity.test_external_identity import install_external_identity
from tests.security.test_request_identity import (
    IdentityEnvironment,
    authorized_resource,
    environment,
    service_identity,
    signing_key,
)

__all__ = ["environment", "service_identity", "signing_key"]


def current_context(
    environment: IdentityEnvironment, subject: str, delegation_id: UUID | None = None
) -> tuple[IdentityService, TrustedExecutionContext]:
    client = environment.client()
    application = cast(FastAPI, client.app)
    service = cast(IdentityService, application.state.identity_service)
    request = Request({"type": "http", "headers": []})
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=environment.token(sub=subject)
    )
    access = authorized_resource(environment).model_copy(update={"delegation_id": delegation_id})
    context = service.authorize(service.authenticate(request, credentials), access)
    client.close()
    return service, context


def test_transaction_authorization_checks_employee_scope_and_revocation(
    environment: IdentityEnvironment,
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    service, context = current_context(environment, environment.identity.subject)
    with store.transaction() as connection:
        require_current_authorization(
            connection, store, service, context, context.resource_id, context.action
        )
        with pytest.raises(IdentityFailure):
            require_current_authorization(
                connection, store, service, context, uuid4(), context.action
            )
        with pytest.raises(IdentityFailure):
            require_current_authorization(
                connection,
                store,
                service,
                context.model_copy(update={"purpose": "SIMULATED其他用途"}),
                context.resource_id,
                context.action,
            )
        for changed in (
            {"environment_id": uuid4()},
            {"organization_id": uuid4()},
            {"policy_version": "999"},
            {"action": "SIMULATED-other-action"},
        ):
            with pytest.raises(IdentityFailure):
                require_current_authorization(
                    connection,
                    store,
                    service,
                    context.model_copy(update=changed),
                    context.resource_id,
                    context.action,
                )
    store.put_identity(
        environment.identity.model_copy(update={"policy_version": "2", "grants": ()})
    )
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        require_current_authorization(
            connection, store, service, context, context.resource_id, context.action
        )


def test_transaction_authorization_checks_service_delegation_and_initiator(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    delegation = service_identity.delegations[0]
    service, context = current_context(
        environment, service_identity.subject, delegation.delegation_id
    )
    assert context.executor_id == service_identity.principal.principal_id
    assert context.initiator_id == environment.identity.principal.principal_id
    with store.transaction() as connection:
        require_current_authorization(
            connection, store, service, context, context.resource_id, context.action
        )
    store.put_identity(
        environment.identity.model_copy(update={"policy_version": "2", "grants": ()})
    )
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        require_current_authorization(
            connection, store, service, context, context.resource_id, context.action
        )


def test_transaction_authorization_checks_direct_service_and_delegation_revocation(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    service, direct = current_context(environment, service_identity.subject)
    _, delegated = current_context(
        environment, service_identity.subject, service_identity.delegations[0].delegation_id
    )
    assert direct.initiator_id == service_identity.principal.principal_id
    with store.transaction() as connection:
        require_current_authorization(
            connection, store, service, direct, direct.resource_id, direct.action
        )
        require_current_authorization(
            connection, store, service, delegated, delegated.resource_id, delegated.action
        )
    revoked = service_identity.delegations[0].model_copy(update={"revoked_at": datetime.now(UTC)})
    store.put_identity(
        service_identity.model_copy(update={"policy_version": "2", "delegations": (revoked,)})
    )
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        require_current_authorization(
            connection, store, service, delegated, delegated.resource_id, delegated.action
        )


def test_transaction_authorization_holds_identity_until_commit(
    environment: IdentityEnvironment,
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    service, context = current_context(environment, environment.identity.subject)
    started = Event()

    def revoke() -> None:
        started.set()
        store.put_identity(
            environment.identity.model_copy(update={"policy_version": "2", "grants": ()})
        )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            require_current_authorization(
                connection, store, service, context, context.resource_id, context.action
            )
            future = executor.submit(revoke)
            assert started.wait(timeout=5)
            with pytest.raises(TimeoutError):
                future.result(timeout=1)
        future.result(timeout=10)
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        require_current_authorization(
            connection, store, service, context, context.resource_id, context.action
        )


def test_restricted_authorization_preserves_delegation_and_external_lock(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    service, employee = current_context(environment, environment.identity.subject)
    _, direct_service = current_context(environment, service_identity.subject)
    _, delegated = current_context(
        environment, service_identity.subject, service_identity.delegations[0].delegation_id
    )
    request = Request({"type": "http", "headers": []})
    employee_identity = service.authenticate(
        request,
        HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=environment.token(sub=environment.identity.subject)
        ),
    )
    service_login = service.authenticate(
        request,
        HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=environment.token(sub=service_identity.subject)
        ),
    )
    started = Event()

    def disable_external() -> None:
        started.set()
        with store.transaction() as connection:
            connection.execute(
                store.external_identity.update()
                .where(
                    store.external_identity.c.environment_id == store.environment_id,
                    store.external_identity.c.issuer == environment.identity.issuer,
                    store.external_identity.c.external_subject == environment.identity.subject,
                )
                .values(enabled=False)
            )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            with pytest.raises(IdentityFailure):
                require_current_authorization(
                    connection,
                    store,
                    service,
                    employee,
                    employee.resource_id,
                    employee.action,
                    restricted_locks=True,
                    authenticated_identity=service_login,
                )
            for context, login in (
                (employee, employee_identity),
                (direct_service, service_login),
                (delegated, service_login),
            ):
                require_current_authorization(
                    connection,
                    store,
                    service,
                    context,
                    context.resource_id,
                    context.action,
                    restricted_locks=True,
                    authenticated_identity=login,
                )
            future = executor.submit(disable_external)
            assert started.wait(timeout=5)
            with pytest.raises(TimeoutError):
                future.result(timeout=1)
        future.result(timeout=10)
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        require_current_authorization(
            connection,
            store,
            service,
            delegated,
            delegated.resource_id,
            delegated.action,
            restricted_locks=True,
            authenticated_identity=service_login,
        )
    with store.transaction() as connection:
        connection.execute(
            store.external_identity.update()
            .where(
                store.external_identity.c.environment_id == store.environment_id,
                store.external_identity.c.issuer == environment.identity.issuer,
                store.external_identity.c.external_subject == environment.identity.subject,
            )
            .values(enabled=True)
        )
    started.clear()

    def revoke_principal() -> None:
        started.set()
        store.put_identity(
            environment.identity.model_copy(update={"policy_version": "2", "grants": ()})
        )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            require_current_authorization(
                connection,
                store,
                service,
                employee,
                employee.resource_id,
                employee.action,
                restricted_locks=True,
                authenticated_identity=employee_identity,
            )
            future = executor.submit(revoke_principal)
            assert started.wait(timeout=5)
            with pytest.raises(TimeoutError):
                future.result(timeout=1)
        future.result(timeout=10)
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        require_current_authorization(
            connection,
            store,
            service,
            employee,
            employee.resource_id,
            employee.action,
            restricted_locks=True,
            authenticated_identity=employee_identity,
        )
    with pytest.raises(DBAPIError), store.transaction() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            store.external_identity.update()
            .where(store.external_identity.c.environment_id == store.environment_id)
            .values(enabled=True)
        )
    with pytest.raises(DBAPIError), store.transaction() as connection:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        connection.execute(
            store.principal.update()
            .where(store.principal.c.environment_id == store.environment_id)
            .values(enabled=True)
        )


def test_restricted_authenticated_alias_blocks_concurrent_disable(
    environment: IdentityEnvironment,
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    subject = install_external_identity(environment)
    service, context = current_context(environment, subject)
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=environment.token(sub=subject)
    )
    identity = service.authenticate(Request({"type": "http", "headers": []}), credentials)
    started = Event()

    def disable_alias() -> None:
        started.set()
        with store.transaction() as connection:
            connection.execute(
                store.external_identity.update()
                .where(
                    store.external_identity.c.environment_id == store.environment_id,
                    store.external_identity.c.issuer == identity.issuer,
                    store.external_identity.c.external_subject == identity.subject,
                )
                .values(enabled=False)
            )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            require_current_authorization(
                connection,
                store,
                service,
                context,
                context.resource_id,
                context.action,
                restricted_locks=True,
                authenticated_identity=identity,
            )
            future = executor.submit(disable_alias)
            assert started.wait(timeout=5)
            with pytest.raises(TimeoutError):
                future.result(timeout=1)
        future.result(timeout=10)
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        require_current_authorization(
            connection,
            store,
            service,
            context,
            context.resource_id,
            context.action,
            restricted_locks=True,
            authenticated_identity=identity,
        )


def test_restricted_authorization_requires_trusted_login(
    environment: IdentityEnvironment,
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    service, context = current_context(environment, environment.identity.subject)
    with store.transaction() as connection, pytest.raises(IdentityFailure) as denied:
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        require_current_authorization(
            connection,
            store,
            service,
            context,
            context.resource_id,
            context.action,
            restricted_locks=True,
        )
    assert denied.value.code == "AUTHENTICATION_REQUIRED"


def test_restricted_credential_role_rejects_unrelated_reads_and_writes(
    environment: IdentityEnvironment,
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    for statement in (
        select(store.session.c.csrf_digest),
        store.session.update().values(revoked_at=datetime.now(UTC)),
        store.revoked_token.update().values(revoked_at=datetime.now(UTC)),
    ):
        with pytest.raises(DBAPIError), store.transaction() as connection:
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            connection.execute(statement)


@pytest.mark.parametrize("transport", ["BEARER", "SESSION"])
def test_restricted_authenticated_credential_revocation_waits_for_commit(
    environment: IdentityEnvironment, transport: str
) -> None:
    store = environment.store
    assert isinstance(store, PostgresIdentityStore)
    service, _ = current_context(environment, environment.identity.subject)
    if transport == "BEARER":
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=environment.token(sub=environment.identity.subject)
        )
        identity = service.authenticate(Request({"type": "http", "headers": []}), credentials)
    else:
        browser = service.create_browser_session(
            environment.identity.issuer, environment.identity.subject, datetime.now(UTC), None
        )
        cookie = f"senly_session={browser.session_cookie.get_secret_value()}".encode()
        identity = service.authenticate(
            Request({"type": "http", "headers": [(b"cookie", cookie)]}), None
        )
    context = service.authorize(identity, authorized_resource(environment))
    started = Event()

    def revoke_credential() -> None:
        started.set()
        if identity.transport == "BEARER":
            assert identity.token_id is not None
            store.revoke_token(identity.issuer, identity.token_id)
        else:
            assert identity.session_digest is not None
            store.revoke_session(identity.session_digest)

    with ThreadPoolExecutor(max_workers=1) as executor:
        with store.transaction() as connection:
            connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
            require_current_authorization(
                connection,
                store,
                service,
                context,
                context.resource_id,
                context.action,
                restricted_locks=True,
                authenticated_identity=identity,
            )
            future = executor.submit(revoke_credential)
            assert started.wait(timeout=5)
            with pytest.raises(TimeoutError):
                future.result(timeout=1)
        future.result(timeout=10)
    with store.transaction() as connection, pytest.raises(IdentityFailure):
        connection.execute(text("SET LOCAL ROLE senly_fr30_cases"))
        require_current_authorization(
            connection,
            store,
            service,
            context,
            context.resource_id,
            context.action,
            restricted_locks=True,
            authenticated_identity=identity,
        )
