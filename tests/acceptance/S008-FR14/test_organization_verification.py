from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from senly.contracts.core_models import SessionScope
from senly.contracts.identity_models import (
    IdentityLifecycle,
    IdentitySource,
    IdentityVerifyInput,
    OrganizationDefinition,
    OrganizationKind,
    OrganizationView,
)
from senly.identity import organization_sources
from senly.identity.errors import IdentityFailure
from senly.identity.organization_sources import (
    OrganizationObservation,
    SimulatedOrganizationSource,
)

from tests.security.test_request_identity import IdentityEnvironment


def organization_input(environment: IdentityEnvironment):
    now = datetime.now(UTC)
    membership = environment.identity.memberships[0]
    assert membership.membership_id is not None
    assert membership.position_id is not None
    scope = SessionScope(
        scope_id=uuid4(),
        scope_version="1",
        environment_id=environment.settings.environment_id,
        organization_id=membership.organization_id,
        membership_id=membership.membership_id,
        position_id=membership.position_id,
        purpose=environment.identity.grants[0].purpose,
        policy_version=environment.identity.policy_version,
        selected_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=10),
    )
    definition = OrganizationDefinition(
        name="SIMULATED组织",
        code="SIMULATED-ORG-1",
        kind=OrganizationKind.DEPARTMENT,
        parent_organization_id=None,
        legal_entity_id=None,
        region_ref=None,
        owner_id=environment.identity.principal.principal_id,
        source=IdentitySource(
            source_system_id=uuid4(),
            external_id="SIMULATED-ORG-1",
            source_version="SIMULATED-org-v1",
            source_record_ref="urn:senly:simulation:organization:1",
        ),
    )
    command = IdentityVerifyInput(
        expected_version="1",
        source_record_ref=definition.source.source_record_ref,
        verification_profile_ref=uuid4(),
        reason="SIMULATED当前HR组织核查",
    )
    observation = OrganizationObservation(
        environment_id=scope.environment_id,
        organization_id=scope.organization_id,
        verification_profile_ref=command.verification_profile_ref,
        definition=definition,
        observed_at=now - timedelta(minutes=5),
        expires_at=now + timedelta(minutes=5),
    )
    current = OrganizationView(
        environment_id=scope.environment_id,
        organization_id=scope.organization_id,
        resource_id=uuid4(),
        version="1",
        created_by=environment.identity.principal.principal_id,
        created_at=now - timedelta(minutes=1),
        updated_at=now - timedelta(minutes=1),
        definition=definition,
        status=IdentityLifecycle.Pending,
        verification_ref=None,
    )
    return scope, current, command, observation


def test_fr14_organization_verification_uses_current_source_and_owner(
    environment: IdentityEnvironment,
) -> None:
    scope, current, command, observation = organization_input(environment)
    provider = SimulatedOrganizationSource((observation,))
    verified = organization_sources.verify_organization(
        current, command, scope, environment.store, provider, "SIMULATED"
    )
    assert current.status == IdentityLifecycle.Pending
    assert current.verification_ref is None
    assert verified.view.status == IdentityLifecycle.Active
    assert verified.view.version == "2"
    assert verified.view.resource_id == current.resource_id
    assert verified.view.created_at == current.created_at
    assert verified.owner_policy_version == environment.identity.policy_version
    assert verified.view.verification_ref is not None
    proof = provider.read_verification(verified.view.verification_ref)
    assert proof.source_version == current.definition.source.source_version
    assert proof.definition_digest == verified.source_verification.definition_digest


@pytest.mark.parametrize("change", ["environment", "profile", "source_version", "name"])
def test_fr14_organization_source_rejects_mismatched_current_facts(
    environment: IdentityEnvironment, change: str
) -> None:
    scope, current, command, observation = organization_input(environment)
    if change == "environment":
        scope = scope.model_copy(update={"environment_id": uuid4()})
    elif change == "profile":
        command = command.model_copy(update={"verification_profile_ref": uuid4()})
    elif change == "source_version":
        current = current.model_copy(
            update={
                "definition": current.definition.model_copy(
                    update={
                        "source": current.definition.source.model_copy(
                            update={"source_version": "SIMULATED-org-v2"}
                        )
                    }
                )
            }
        )
    else:
        current = current.model_copy(
            update={
                "definition": current.definition.model_copy(update={"name": "SIMULATED其他名称"})
            }
        )
    provider = SimulatedOrganizationSource((observation,))
    with pytest.raises(IdentityFailure):
        provider.verify(scope, current.definition, command)


def test_fr14_organization_verification_expires_with_current_source(
    environment: IdentityEnvironment,
) -> None:
    scope, current, command, observation = organization_input(environment)
    provider = SimulatedOrganizationSource((observation,))
    proof = provider.verify(scope, current.definition, command)
    now = datetime.now(UTC)
    provider.publish(
        observation.model_copy(
            update={
                "observed_at": now - timedelta(minutes=1),
                "expires_at": now - timedelta(seconds=30),
            }
        )
    )
    with pytest.raises(IdentityFailure) as failure:
        provider.read_verification(proof.verification_ref)
    assert failure.value.code == "ORGANIZATION_VERIFICATION_STALE"


@pytest.mark.parametrize(
    "condition", ["disabled_owner", "unknown_owner", "version", "mode", "scope"]
)
def test_fr14_organization_activation_requires_current_owner_version_and_scope(
    environment: IdentityEnvironment, condition: str
) -> None:
    scope, current, command, observation = organization_input(environment)
    provider = SimulatedOrganizationSource((observation,))
    mode = "SIMULATED"
    if condition == "disabled_owner":
        environment.store.put_identity(
            environment.identity.model_copy(update={"enabled": False, "policy_version": "2"})
        )
    elif condition == "unknown_owner":
        current = current.model_copy(
            update={"definition": current.definition.model_copy(update={"owner_id": uuid4()})}
        )
    elif condition == "version":
        command = command.model_copy(update={"expected_version": "2"})
    elif condition == "mode":
        mode = "PRODUCTION"
    else:
        scope = scope.model_copy(update={"organization_id": uuid4()})
    with pytest.raises(IdentityFailure):
        organization_sources.verify_organization(
            current, command, scope, environment.store, provider, mode
        )
