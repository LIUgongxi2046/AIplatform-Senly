from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from senly.identity.models import IdentityRecord

from tests.security.test_request_identity import (
    IdentityEnvironment,
    authorized_resource,
    resource_client,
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


@pytest.mark.parametrize("delegated", (False, True))
def test_service_ownership_and_resource_grant_authorize_without_employee_membership(
    environment: IdentityEnvironment, service_identity: IdentityRecord, delegated: bool
) -> None:
    service = service_identity.model_copy(
        update={"memberships": (), "policy_version": str(int(service_identity.policy_version) + 1)}
    )
    environment.store.put_identity(service)
    access = authorized_resource(environment)
    if delegated:
        access = access.model_copy(update={"delegation_id": service.delegations[0].delegation_id})
    with resource_client(environment, access) as client:
        response = client.get(
            "/test/resource",
            headers={"Authorization": "Bearer " + environment.token(sub=service.subject)},
        )
    assert response.status_code == 200, response.text
    assert response.json()["executor_id"] == str(service.principal.principal_id)
    expected_initiator = (
        environment.identity.principal.principal_id if delegated else service.principal.principal_id
    )
    assert response.json()["initiator_id"] == str(expected_initiator)


@pytest.mark.parametrize("change", ("missing", "organization", "purpose", "expired", "grant"))
def test_service_without_membership_requires_current_ownership_and_explicit_grant(
    environment: IdentityEnvironment, service_identity: IdentityRecord, change: str
) -> None:
    ownership = service_identity.service_ownership
    assert ownership is not None
    if change == "organization":
        ownership = ownership.model_copy(update={"organization_id": uuid4()})
    elif change == "purpose":
        ownership = ownership.model_copy(update={"purpose": "SIMULATED-other-purpose"})
    elif change == "expired":
        ownership = ownership.model_copy(
            update={"valid_until": datetime.now(UTC) - timedelta(seconds=1)}
        )
    service = service_identity.model_copy(
        update={
            "memberships": (),
            "service_ownership": None if change == "missing" else ownership,
            "grants": () if change == "grant" else service_identity.grants,
            "policy_version": str(int(service_identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(service)
    with resource_client(environment, authorized_resource(environment)) as client:
        response = client.get(
            "/test/resource",
            headers={"Authorization": "Bearer " + environment.token(sub=service.subject)},
        )
    assert response.status_code == 403
    expected = "RESOURCE_ACCESS_DENIED" if change == "grant" else "SERVICE_OWNERSHIP_DENIED"
    assert response.json()["code"] == expected


def test_delegated_service_rechecks_original_employee_membership(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    service = service_identity.model_copy(
        update={"memberships": (), "policy_version": str(int(service_identity.policy_version) + 1)}
    )
    environment.store.put_identity(service)
    environment.identity = environment.identity.model_copy(
        update={
            "memberships": (),
            "policy_version": str(int(environment.identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(environment.identity)
    access = authorized_resource(environment).model_copy(
        update={"delegation_id": service.delegations[0].delegation_id}
    )
    with resource_client(environment, access) as client:
        response = client.get(
            "/test/resource",
            headers={"Authorization": "Bearer " + environment.token(sub=service.subject)},
        )
    assert response.status_code == 403
    assert response.json()["code"] == "MEMBERSHIP_DENIED"


def test_delegation_rechecks_original_service_ownership(
    environment: IdentityEnvironment, service_identity: IdentityRecord
) -> None:
    original = service_identity.model_copy(
        update={
            "subject": "SIMULATED-original-service-" + str(uuid4()),
            "principal": service_identity.principal.model_copy(update={"principal_id": uuid4()}),
            "memberships": (),
            "service_ownership": None,
            "delegations": (),
            "grants": tuple(
                grant.model_copy(update={"grant_id": uuid4()}) for grant in service_identity.grants
            ),
        }
    )
    environment.store.put_identity(original)
    delegation = service_identity.delegations[0].model_copy(
        update={
            "initiator_id": original.principal.principal_id,
            "initiator_issuer": original.issuer,
            "initiator_subject": original.subject,
        }
    )
    service = service_identity.model_copy(
        update={
            "memberships": (),
            "delegations": (delegation,),
            "policy_version": str(int(service_identity.policy_version) + 1),
        }
    )
    environment.store.put_identity(service)
    access = authorized_resource(environment).model_copy(
        update={"delegation_id": delegation.delegation_id}
    )
    with resource_client(environment, access) as client:
        response = client.get(
            "/test/resource",
            headers={"Authorization": "Bearer " + environment.token(sub=service.subject)},
        )
    assert response.status_code == 403
    assert response.json()["code"] == "SERVICE_OWNERSHIP_DENIED"
