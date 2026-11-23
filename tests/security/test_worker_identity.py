import secrets
from datetime import UTC, datetime, timedelta

import pytest
from joserfc.errors import ExpiredTokenError
from pydantic import SecretStr
from senly.identity.errors import IdentityFailure
from senly.identity.models import IdentityRecord, SessionRecord
from senly.identity.service import IdentityService

from tests.security.test_request_identity import (
    IdentityEnvironment,
    authorized_resource,
)
from tests.security.test_request_identity import (
    environment as environment,
)
from tests.security.test_request_identity import (
    service_identity as service_identity,
)
from tests.security.test_request_identity import (
    signing_key as signing_key,
)


def test_worker_authenticates_current_service_without_browser_context(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    service = IdentityService(environment.settings, environment.store, environment.http_client)
    token = SecretStr(environment.token(sub=service_identity.subject))
    authenticated = service.authenticate_service_token(token)
    assert authenticated.principal_id == service_identity.principal.principal_id
    assert authenticated.transport == "BEARER" and authenticated.session_digest is None
    context = service.authorize(authenticated, authorized_resource(environment))
    assert context.executor_id == service_identity.principal.principal_id
    assert context.responsible_employee_id == environment.identity.principal.principal_id
    environment.store.put_identity(
        service_identity.model_copy(
            update={
                "enabled": False,
                "policy_version": str(int(service_identity.policy_version) + 1),
            }
        )
    )
    with pytest.raises(IdentityFailure) as failure:
        service.read_current(authenticated)
    assert failure.value.code == "IDENTITY_DISABLED"


def test_worker_refuses_employee_token(environment: IdentityEnvironment) -> None:
    service = IdentityService(environment.settings, environment.store, environment.http_client)
    with pytest.raises(IdentityFailure) as failure:
        service.authenticate_service_token(SecretStr(environment.token()))
    assert failure.value.code == "SERVICE_IDENTITY_REQUIRED"


def test_worker_refuses_expired_service_token(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    service = IdentityService(environment.settings, environment.store, environment.http_client)
    expired = environment.token(
        sub=service_identity.subject,
        exp=datetime.now(UTC).timestamp() - 60,
    )
    with pytest.raises(ExpiredTokenError):
        service.authenticate_service_token(SecretStr(expired))


@pytest.mark.parametrize("change", [None, "missing", "revoked", "expired", "disabled", "version"])
def test_persisted_session_reference_revalidates_current_identity(
    environment: IdentityEnvironment, change: str | None
) -> None:
    service = IdentityService(environment.settings, environment.store, environment.http_client)
    reference = secrets.token_hex(32)
    now = datetime.now(UTC)
    session = SessionRecord(
        environment_id=environment.settings.environment_id,
        session_digest=reference,
        csrf_digest=secrets.token_hex(32),
        principal_id=environment.identity.principal.principal_id,
        issuer=environment.identity.issuer,
        subject=environment.identity.subject,
        client_id=environment.settings.client_id,
        authentication_version=environment.identity.authentication_version,
        created_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=5),
        revoked_at=None,
    )
    if change == "expired":
        session = session.model_copy(update={"expires_at": now - timedelta(seconds=1)})
    if change != "missing":
        environment.store.create_session(session)
    if change == "revoked":
        environment.store.revoke_session(reference)
    if change in {"disabled", "version"}:
        current = environment.identity.model_copy(
            update={
                "enabled": change != "disabled",
                "authentication_version": "2" if change == "version" else "1",
                "policy_version": str(int(environment.identity.policy_version) + 1),
            }
        )
        environment.store.put_identity(current)
    if change is not None:
        with pytest.raises(IdentityFailure):
            service.authenticate_session_reference(SecretStr(reference))
        return
    authenticated = service.authenticate_session_reference(SecretStr(reference))
    assert authenticated.principal_id == environment.identity.principal.principal_id
    assert authenticated.transport == "SESSION"
    assert authenticated.session_digest == reference
    assert authenticated.token_id is None
    assert service.session_view(authenticated).current_scope is None
