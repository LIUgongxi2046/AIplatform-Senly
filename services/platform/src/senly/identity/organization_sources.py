from datetime import UTC, datetime
from threading import RLock
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict

from senly.contracts.core_models import SessionScope
from senly.contracts.identity_models import (
    IdentityLifecycle,
    IdentityVerifyInput,
    OrganizationDefinition,
    OrganizationView,
)
from senly.contracts.models import RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.identity.errors import IdentityFailure
from senly.identity.store import IdentityStore


class OrganizationObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    organization_id: UUID
    verification_profile_ref: UUID
    definition: OrganizationDefinition
    observed_at: AwareDatetime
    expires_at: AwareDatetime


class OrganizationVerification(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    verification_ref: UUID
    environment_id: UUID
    organization_id: UUID
    source_record_ref: str
    source_version: str
    verification_profile_ref: UUID
    definition_digest: str
    verified_at: AwareDatetime
    expires_at: AwareDatetime


class OrganizationSourceProvider(Protocol):
    @property
    def mode(self) -> Literal["SIMULATED", "PRODUCTION"]: ...

    def verify(
        self,
        scope: SessionScope,
        definition: OrganizationDefinition,
        command: IdentityVerifyInput,
    ) -> OrganizationVerification: ...

    def read_verification(self, reference: UUID) -> OrganizationVerification: ...


class VerifiedOrganization(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    view: OrganizationView
    owner_policy_version: str
    source_verification: OrganizationVerification


def verify_organization(
    current: OrganizationView,
    command: IdentityVerifyInput,
    scope: SessionScope,
    identities: IdentityStore,
    provider: OrganizationSourceProvider,
    mode: str,
) -> VerifiedOrganization:
    now = datetime.now(UTC)
    if provider.mode != mode:
        raise IdentityFailure(
            503,
            "ORGANIZATION_SOURCE_MODE_MISMATCH",
            "组织来源的环境模式与当前服务不一致",
            RecoveryAction.CONTACT_OWNER,
        )
    if (
        current.environment_id != scope.environment_id
        or current.organization_id != scope.organization_id
        or not scope.selected_at <= now < scope.expires_at
    ):
        raise IdentityFailure(403, "ORGANIZATION_SCOPE_DENIED", "组织核查超出当前有效范围")
    if command.expected_version != current.version:
        raise IdentityFailure(
            409,
            "ORGANIZATION_VERSION_CONFLICT",
            "当前组织版本已经变化",
            RecoveryAction.READ_CURRENT,
        )
    if current.status in {IdentityLifecycle.Revoked, IdentityLifecycle.Superseded}:
        raise IdentityFailure(
            409,
            "ORGANIZATION_STATE_CONFLICT",
            "当前组织状态不允许启用",
            RecoveryAction.READ_CURRENT,
        )
    owner = identities.read_principal(scope.environment_id, current.definition.owner_id)
    if owner is None or not owner.enabled:
        raise IdentityFailure(403, "ORGANIZATION_OWNER_UNAVAILABLE", "组织负责人当前身份无效")
    proof = provider.verify(scope, current.definition, command)
    checked_at = datetime.now(UTC)
    if (
        proof.environment_id != scope.environment_id
        or proof.organization_id != scope.organization_id
        or proof.verification_profile_ref != command.verification_profile_ref
        or proof.source_record_ref != current.definition.source.source_record_ref
        or proof.source_version != current.definition.source.source_version
        or proof.definition_digest != parameter_digest(current.definition.model_dump(mode="json"))
        or not proof.verified_at <= checked_at < proof.expires_at
    ):
        raise IdentityFailure(
            409,
            "ORGANIZATION_VERIFICATION_MISMATCH",
            "组织核查依据与当前版本或范围不一致",
            RecoveryAction.READ_CURRENT,
        )
    view = current.model_copy(
        deep=True,
        update={
            "version": str(int(current.version) + 1),
            "status": IdentityLifecycle.Active,
            "verification_ref": proof.verification_ref,
            "updated_at": checked_at,
        },
    )
    return VerifiedOrganization(
        view=view,
        owner_policy_version=owner.policy_version,
        source_verification=proof,
    )


class SimulatedOrganizationSource:
    mode: Literal["SIMULATED"] = "SIMULATED"

    def __init__(self, observations: tuple[OrganizationObservation, ...]) -> None:
        self._lock = RLock()
        self._observations: dict[tuple[UUID, UUID, str], OrganizationObservation] = {}
        self._verifications: dict[UUID, OrganizationVerification] = {}
        for observation in observations:
            self.publish(observation)

    def publish(self, observation: OrganizationObservation) -> None:
        if observation.expires_at <= observation.observed_at:
            raise ValueError("组织来源的有效期限必须晚于观察时间")
        key = (
            observation.environment_id,
            observation.organization_id,
            observation.definition.source.source_record_ref,
        )
        with self._lock:
            current = self._observations.get(key)
            if current is not None and observation.observed_at <= current.observed_at:
                raise ValueError("组织来源更新必须具有递增的观察时间")
            self._observations[key] = observation.model_copy(deep=True)

    def verify(
        self,
        scope: SessionScope,
        definition: OrganizationDefinition,
        command: IdentityVerifyInput,
    ) -> OrganizationVerification:
        now = datetime.now(UTC)
        with self._lock:
            observation = self._observations.get(
                (scope.environment_id, scope.organization_id, command.source_record_ref)
            )
            if observation is None:
                raise IdentityFailure(
                    503,
                    "ORGANIZATION_SOURCE_UNAVAILABLE",
                    "当前组织来源记录不可读取",
                    RecoveryAction.CONTACT_OWNER,
                )
            if (
                not observation.observed_at <= now < observation.expires_at
                or observation.verification_profile_ref != command.verification_profile_ref
                or definition.source.source_record_ref != command.source_record_ref
                or observation.definition.model_dump(mode="json")
                != definition.model_dump(mode="json")
            ):
                raise IdentityFailure(
                    409,
                    "ORGANIZATION_SOURCE_CHANGED",
                    "组织内容、来源版本或核查配置与当前来源不一致",
                    RecoveryAction.READ_CURRENT,
                )
            proof = OrganizationVerification(
                verification_ref=uuid4(),
                environment_id=scope.environment_id,
                organization_id=scope.organization_id,
                source_record_ref=command.source_record_ref,
                source_version=definition.source.source_version,
                verification_profile_ref=command.verification_profile_ref,
                definition_digest=parameter_digest(definition.model_dump(mode="json")),
                verified_at=now,
                expires_at=observation.expires_at,
            )
            self._verifications[proof.verification_ref] = proof
            return proof.model_copy(deep=True)

    def read_verification(self, reference: UUID) -> OrganizationVerification:
        with self._lock:
            proof = self._verifications.get(reference)
            if proof is None:
                raise IdentityFailure(
                    404,
                    "ORGANIZATION_VERIFICATION_NOT_FOUND",
                    "组织核查记录不可读取",
                    RecoveryAction.READ_CURRENT,
                )
            observation = self._observations[
                (proof.environment_id, proof.organization_id, proof.source_record_ref)
            ]
            now = datetime.now(UTC)
            if (
                now >= proof.expires_at
                or not observation.observed_at <= now < observation.expires_at
                or observation.verification_profile_ref != proof.verification_profile_ref
                or parameter_digest(observation.definition.model_dump(mode="json"))
                != proof.definition_digest
            ):
                raise IdentityFailure(
                    409,
                    "ORGANIZATION_VERIFICATION_STALE",
                    "组织核查依据已经变化或到期",
                    RecoveryAction.READ_CURRENT,
                )
            return proof.model_copy(deep=True)
