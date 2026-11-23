from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.core_models import SessionScope
from senly.contracts.identity_models import IdentityVerifyInput, ResourceAuthorizationView, Status
from senly.contracts.signing import parameter_digest
from senly.identity.access_requests import AccessProof, AccessVerificationCommand
from senly.identity.errors import IdentityFailure
from senly.identity.management import VerificationProof


def _require_database_match(engine: Engine, connection: Connection) -> None:
    source, target = engine.url, connection.engine.url
    if (source.drivername, source.host, source.port, source.database, source.query) != (
        target.drivername,
        target.host,
        target.port,
        target.database,
        target.query,
    ):
        raise ValueError("身份核查来源与管理事务必须使用同一数据库地址")


def _set_identity_scope(
    connection: Connection, environment_id: UUID, organization_id: UUID
) -> None:
    if not connection.in_transaction():
        raise ValueError("核查来源需要调用方当前事务")
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id',:environment,true),"
            "set_config('senly.organization_id',:organization,true)"
        ),
        {"environment": str(environment_id), "organization": str(organization_id)},
    )


class SourceRevision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_version: int = Field(gt=0)
    proof: VerificationProof
    revoked_at: datetime | None


class VersionedVerificationProof(VerificationProof):
    source_version: int = Field(gt=0)


class PostgresVerificationSource:
    def __init__(self, engine: Engine, mode: Literal["SIMULATED", "PRODUCTION"]) -> None:
        self.engine = engine
        self.mode = mode

    def _require_same_database(self, connection: Connection) -> None:
        _require_database_match(self.engine, connection)

    @staticmethod
    def _scope(connection: Connection, environment_id: UUID, organization_id: UUID) -> None:
        _set_identity_scope(connection, environment_id, organization_id)

    @staticmethod
    def _latest(
        connection: Connection,
        kind: str,
        environment_id: UUID,
        organization_id: UUID,
        resource_id: UUID,
        source_record_ref: str,
    ) -> SourceRevision | None:
        row = (
            connection.execute(
                text(
                    "SELECT * FROM identity.verification_source_revision "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND kind=:kind AND resource_id=:resource "
                    "AND source_record_ref=:source ORDER BY source_version DESC LIMIT 1"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "kind": kind,
                    "resource": resource_id,
                    "source": source_record_ref,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        return SourceRevision(
            source_version=row["source_version"],
            revoked_at=row["revoked_at"],
            proof=VerificationProof(
                kind=row["kind"],
                environment_id=row["environment_id"],
                organization_id=row["organization_id"],
                resource_id=row["resource_id"],
                expected_version=str(row["expected_version"]),
                source_record_ref=row["source_record_ref"],
                verification_profile_ref=row["verification_profile_ref"],
                definition_digest=row["definition_digest"],
                verification_ref=row["verification_ref"],
                verified_at=row["verified_at"],
                expires_at=row["expires_at"],
            ),
        )

    @staticmethod
    def _check(
        revision: SourceRevision | None,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
    ) -> VerificationProof:
        if revision is None or revision.revoked_at is not None:
            raise IdentityFailure(
                503, "IDENTITY_VERIFICATION_UNAVAILABLE", "当前身份核查来源不可用"
            )
        proof = revision.proof
        document = current.model_dump(mode="json")
        if (
            proof.environment_id != scope.environment_id
            or proof.organization_id != scope.organization_id
            or str(proof.resource_id) != document["resource_id"]
            or proof.expected_version != document["version"]
            or proof.source_record_ref != command.source_record_ref
            or proof.verification_profile_ref != command.verification_profile_ref
            or proof.definition_digest != parameter_digest(document["definition"])
            or not proof.verified_at <= datetime.now(UTC) < proof.expires_at
        ):
            raise IdentityFailure(
                503, "IDENTITY_VERIFICATION_STALE", "当前身份核查来源已经变化或失效"
            )
        return proof

    def verify(
        self, kind: str, scope: SessionScope, current: BaseModel, command: IdentityVerifyInput
    ) -> VerificationProof:
        with self.engine.begin() as connection:
            self._scope(connection, scope.environment_id, scope.organization_id)
            revision = self._latest(
                connection,
                kind,
                scope.environment_id,
                scope.organization_id,
                UUID(str(current.model_dump()["resource_id"])),
                command.source_record_ref,
            )
            proof = self._check(revision, scope, current, command)
            if revision is None:
                raise ValueError("当前核查来源缺少版本")
            return VersionedVerificationProof.model_validate(
                {**proof.model_dump(), "source_version": revision.source_version}
            )

    def revalidate(
        self,
        connection: Connection,
        kind: str,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
        proof: VerificationProof,
    ) -> None:
        self._require_same_database(connection)
        self._scope(connection, scope.environment_id, scope.organization_id)
        latest = self._latest(
            connection,
            kind,
            scope.environment_id,
            scope.organization_id,
            proof.resource_id,
            proof.source_record_ref,
        )
        current_proof = self._check(latest, scope, current, command)
        if (
            latest is None
            or not isinstance(proof, VersionedVerificationProof)
            or latest.source_version != proof.source_version
            or current_proof.model_dump() != proof.model_dump(exclude={"source_version"})
        ):
            raise IdentityFailure(
                503, "IDENTITY_VERIFICATION_STALE", "当前身份核查来源已经变化或失效"
            )

    def append(
        self,
        connection: Connection,
        proof: VerificationProof,
        *,
        expected_source_version: int,
        revoke: bool,
    ) -> SourceRevision:
        if self.mode != "SIMULATED":
            raise ValueError("生产核查来源登记需要获准的外部同步服务")
        self._require_same_database(connection)
        self._scope(connection, proof.environment_id, proof.organization_id)
        connection.execute(
            text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
            {
                "environment": proof.environment_id,
                "organization": proof.organization_id,
                "kind": proof.kind,
            },
        )
        current = self._latest(
            connection,
            proof.kind,
            proof.environment_id,
            proof.organization_id,
            proof.resource_id,
            proof.source_record_ref,
        )
        version = 0 if current is None else current.source_version
        if version != expected_source_version:
            raise IdentityFailure(
                409, "IDENTITY_SOURCE_VERSION_CHANGED", "当前核查来源版本已经变化"
            )
        if revoke and (current is None or current.revoked_at is not None or current.proof != proof):
            raise IdentityFailure(409, "IDENTITY_SOURCE_REVOKE_DENIED", "当前核查来源不能撤销")
        now = datetime.now(UTC)
        if not revoke and not proof.verified_at <= now < proof.expires_at:
            raise IdentityFailure(422, "IDENTITY_SOURCE_INVALID", "核查来源有效期限无效")
        if not revoke:
            resource = (
                connection.execute(
                    text(
                        "SELECT resource_kind,version,payload FROM identity.managed_resource "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND resource_id=:resource"
                    ),
                    {
                        "environment": proof.environment_id,
                        "organization": proof.organization_id,
                        "resource": proof.resource_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if (
                resource is None
                or resource["resource_kind"] != proof.kind
                or str(resource["version"]) != proof.expected_version
                or parameter_digest(resource["payload"]["definition"]) != proof.definition_digest
            ):
                raise IdentityFailure(409, "IDENTITY_SOURCE_OBJECT_CHANGED", "当前核查对象已经变化")
            source = resource["payload"]["definition"].get("source")
            if source is not None and source["source_record_ref"] != proof.source_record_ref:
                raise IdentityFailure(409, "IDENTITY_SOURCE_OBJECT_CHANGED", "当前核查对象已经变化")
        connection.execute(
            text(
                "INSERT INTO identity.verification_source_revision("
                "environment_id,organization_id,kind,resource_id,source_record_ref,"
                "source_version,expected_version,verification_profile_ref,definition_digest,"
                "verification_ref,verified_at,expires_at,revoked_at,created_at) VALUES("
                ":environment,:organization,:kind,:resource,:source,:version,:expected,"
                ":profile,:digest,:verification,:verified,:expires,:revoked,:created)"
            ),
            {
                "environment": proof.environment_id,
                "organization": proof.organization_id,
                "kind": proof.kind,
                "resource": proof.resource_id,
                "source": proof.source_record_ref,
                "version": version + 1,
                "expected": int(proof.expected_version),
                "profile": proof.verification_profile_ref,
                "digest": proof.definition_digest,
                "verification": proof.verification_ref,
                "verified": proof.verified_at,
                "expires": proof.expires_at,
                "revoked": now if revoke else None,
                "created": now,
            },
        )
        return SourceRevision(
            source_version=version + 1, proof=proof, revoked_at=now if revoke else None
        )


class VersionedAccessProof(AccessProof):
    source_record_ref: str
    source_version: int = Field(gt=0)
    resource_version: str
    approved_scope_ref: UUID
    approved_expires_at: datetime
    policy_version: str
    revoked_at: datetime | None


class PostgresAccessVerificationSource:
    mode = "SIMULATED"

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def _latest(
        connection: Connection, command: AccessVerificationCommand
    ) -> VersionedAccessProof | None:
        row = (
            connection.execute(
                text(
                    "SELECT * FROM identity.access_verification_source_revision "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND resource_id=:resource AND source_record_ref=:source "
                    "AND kind='resource-authorizations' AND mode='SIMULATED' "
                    "ORDER BY source_version DESC LIMIT 1"
                ),
                {
                    "environment": command.environment_id,
                    "organization": command.organization_id,
                    "resource": command.resource_id,
                    "source": command.source_record_ref,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        fields = {name: row[name] for name in VersionedAccessProof.model_fields}
        fields["resource_version"] = str(row["resource_version"])
        return VersionedAccessProof.model_validate(fields)

    @staticmethod
    def _check(
        command: AccessVerificationCommand, proof: VersionedAccessProof | None
    ) -> VersionedAccessProof:
        if proof is None or proof.revoked_at is not None:
            raise IdentityFailure(503, "ACCESS_VERIFICATION_UNAVAILABLE", "当前访问核查来源不可用")
        if (
            proof.environment_id != command.environment_id
            or proof.organization_id != command.organization_id
            or proof.resource_id != command.resource_id
            or proof.source_record_ref != command.source_record_ref
            or proof.resource_version != command.resource_version
            or proof.definition_digest != command.definition_digest
            or proof.approved_scope_ref != command.approved_scope_ref
            or proof.approved_expires_at != command.approved_expires_at
            or proof.policy_version != command.policy_version
            or not proof.verified_at <= datetime.now(UTC) < proof.expires_at
            or proof.expires_at > command.approved_expires_at
        ):
            raise IdentityFailure(
                503, "ACCESS_VERIFICATION_STALE", "当前访问核查来源已经变化或失效"
            )
        return proof

    def verify(self, command: AccessVerificationCommand) -> AccessProof:
        with self.engine.begin() as connection:
            _set_identity_scope(connection, command.environment_id, command.organization_id)
            return self._check(command, self._latest(connection, command))

    def revalidate(
        self, connection: Connection, command: AccessVerificationCommand, proof: AccessProof
    ) -> None:
        _require_database_match(self.engine, connection)
        _set_identity_scope(connection, command.environment_id, command.organization_id)
        current = self._check(command, self._latest(connection, command))
        if not isinstance(proof, VersionedAccessProof) or current != proof:
            raise IdentityFailure(503, "ACCESS_VERIFICATION_STALE", "当前访问核查来源版本已经变化")

    def append(
        self,
        connection: Connection,
        command: AccessVerificationCommand,
        proof: AccessProof,
        *,
        expected_source_version: int,
        revoke: bool,
    ) -> VersionedAccessProof:
        _require_database_match(self.engine, connection)
        _set_identity_scope(connection, command.environment_id, command.organization_id)
        connection.execute(
            text("SELECT identity.lock_directory_exclusive(:environment,:organization,:kind)"),
            {
                "environment": command.environment_id,
                "organization": command.organization_id,
                "kind": "resource-authorizations",
            },
        )
        prior = self._latest(connection, command)
        version = 0 if prior is None else prior.source_version
        if version != expected_source_version:
            raise IdentityFailure(
                409, "ACCESS_SOURCE_VERSION_CHANGED", "当前访问核查来源版本已经变化"
            )
        now = datetime.now(UTC)
        candidate = VersionedAccessProof.model_validate(
            {
                **proof.model_dump(include=set(AccessProof.model_fields)),
                "source_record_ref": command.source_record_ref,
                "source_version": version + 1,
                "resource_version": command.resource_version,
                "approved_scope_ref": command.approved_scope_ref,
                "approved_expires_at": command.approved_expires_at,
                "policy_version": command.policy_version,
                "revoked_at": now if revoke else None,
            }
        )
        if revoke:
            if (
                prior is None
                or prior.revoked_at is not None
                or prior.model_copy(
                    update={
                        "source_version": version + 1,
                        "revoked_at": now,
                    }
                )
                != candidate
            ):
                raise IdentityFailure(
                    409, "ACCESS_SOURCE_REVOKE_DENIED", "当前访问核查来源不能撤销"
                )
        else:
            self._check(command, candidate)
            resource = (
                connection.execute(
                    text(
                        "SELECT version,payload FROM identity.managed_resource "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND resource_id=:resource AND resource_kind='resource-authorizations'"
                    ),
                    {
                        "environment": command.environment_id,
                        "organization": command.organization_id,
                        "resource": command.resource_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if resource is None:
                raise IdentityFailure(409, "ACCESS_SOURCE_OBJECT_CHANGED", "当前核查对象已经变化")
            current = ResourceAuthorizationView.model_validate(resource["payload"])
            if (
                str(resource["version"]) != command.resource_version
                or parameter_digest(current.definition.model_dump(mode="json"))
                != command.definition_digest
                or current.approved_scope_ref != command.approved_scope_ref
                or current.approved_expires_at != command.approved_expires_at
                or current.policy_version != command.policy_version
                or current.status != Status.Approved
            ):
                raise IdentityFailure(409, "ACCESS_SOURCE_OBJECT_CHANGED", "当前批准内容已经变化")
        values = candidate.model_dump()
        values.update(resource_version=int(candidate.resource_version), created_at=now)
        connection.execute(
            text(
                "INSERT INTO identity.access_verification_source_revision "
                "(environment_id,organization_id,resource_id,kind,source_record_ref,source_version,"
                "resource_version,definition_digest,approved_scope_ref,approved_expires_at,"
                "policy_version,verification_ref,source_check_ref,verified_at,expires_at,revoked_at,"
                "created_at,mode) VALUES (:environment_id,:organization_id,:resource_id,"
                "'resource-authorizations',:source_record_ref,:source_version,:resource_version,"
                ":definition_digest,:approved_scope_ref,:approved_expires_at,:policy_version,"
                ":verification_ref,:source_check_ref,:verified_at,:expires_at,:revoked_at,"
                ":created_at,'SIMULATED')"
            ),
            values,
        )
        return candidate
