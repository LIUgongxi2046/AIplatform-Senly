from datetime import UTC, datetime
from typing import Annotated, Literal, Self, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.core_models import SessionScope
from senly.contracts.signing import parameter_digest
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.service import IdentityService
from senly.runtime.results import RunScope, set_scope

Version = Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ExportModelBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    model_id: UUID
    version: Version


class ExportAuthentication(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    authenticated_identity: AuthenticatedIdentity
    session_scope: SessionScope | None


class ExportAuthorization(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    schema_version: Literal["1.0.0"] = "1.0.0"
    environment_id: UUID
    organization_id: UUID
    export_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    principal_id: UUID
    scope_version: Version
    policy_version: Version
    session_scope_id: UUID | None
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    authenticated_identity: AuthenticatedIdentity
    execution_context: TrustedExecutionContext
    session_scope: SessionScope | None
    request_hash: Digest
    models: tuple[ExportModelBinding, ...]

    @model_validator(mode="after")
    def verify_original_scope(self) -> Self:
        context = self.execution_context
        if (
            context.environment_id != self.environment_id
            or context.organization_id != self.organization_id
            or context.resource_id != self.organization_id
            or context.action != "model.export"
            or context.purpose != self.purpose
            or context.policy_version != self.policy_version
            or context.executor_id != self.principal_id
            or self.authenticated_identity.principal_id != self.principal_id
        ):
            raise ValueError("导出原认证、授权与原绑定不一致")
        if self.authenticated_identity.transport == "SESSION":
            scope = self.session_scope
            if (
                scope is None
                or scope.scope_id != self.session_scope_id
                or scope.scope_version != self.scope_version
                or scope.policy_version != self.policy_version
                or scope.environment_id != self.environment_id
                or scope.organization_id != self.organization_id
                or scope.purpose != self.purpose
                or self.authenticated_identity.session_digest is None
                or self.authenticated_identity.token_id is not None
            ):
                raise ValueError("导出原会话范围与原绑定不一致")
        elif (
            self.session_scope is not None
            or self.session_scope_id is not None
            or self.authenticated_identity.session_digest is not None
        ):
            raise ValueError("Bearer导出不能声明会话范围")
        return self

    def digest(self) -> str:
        return parameter_digest(cast(dict[str, JsonValue], self.model_dump(mode="json")))


class ModelExportAuthorityStore:
    def save(self, connection: Connection, proof: ExportAuthorization) -> None:
        if not connection.in_transaction():
            raise ValueError("导出原身份需要调用方当前事务")
        set_scope(connection, RunScope(proof.environment_id, proof.organization_id, proof.run_id))
        values = proof.model_dump(exclude={"models", "request_hash"})
        values.update(
            scope_version=int(proof.scope_version),
            policy_version=int(proof.policy_version),
            authenticated_identity=proof.authenticated_identity.model_dump(mode="json"),
            execution_context=proof.execution_context.model_dump(mode="json"),
            session_scope=(
                proof.session_scope.model_dump(mode="json") if proof.session_scope else None
            ),
            authority_hash=proof.digest(),
        )
        connection.execute(
            text(
                "INSERT INTO model_gateway.export_authority(environment_id,organization_id,"
                "export_id,run_id,step_id,job_id,principal_id,scope_version,policy_version,"
                "session_scope_id,purpose,schema_version,authenticated_identity,execution_context,"
                "session_scope,authority_hash) VALUES(:environment_id,:organization_id,:export_id,"
                ":run_id,:step_id,:job_id,:principal_id,:scope_version,:policy_version,"
                ":session_scope_id,:purpose,:schema_version,:authenticated_identity,"
                ":execution_context,:session_scope,:authority_hash)"
            ).bindparams(
                bindparam("authenticated_identity", type_=JSONB),
                bindparam("execution_context", type_=JSONB),
                bindparam("session_scope", type_=JSONB(none_as_null=True)),
            ),
            values,
        )

    def read(
        self, connection: Connection, environment_id: UUID, organization_id: UUID, export_id: UUID
    ) -> ExportAuthorization | None:
        row = (
            connection.execute(
                text(
                    "SELECT a.*,j.models,j.request_hash FROM model_gateway.export_authority a "
                    "JOIN model_gateway.export_job j "
                    "USING(environment_id,organization_id,export_id) "
                    "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                    "AND a.export_id=:export"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "export": export_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        fields = {name: row[name] for name in ExportAuthorization.model_fields}
        fields.update(
            scope_version=str(row["scope_version"]),
            policy_version=str(row["policy_version"]),
        )
        proof = ExportAuthorization.model_validate(fields)
        if proof.digest() != row["authority_hash"]:
            raise ValueError("导出原身份摘要与原输入不一致")
        return proof


def revalidate_export_authority(
    connection: Connection,
    store: PostgresIdentityStore,
    identity: IdentityService,
    proof: ExportAuthorization,
) -> list[UUID]:
    if not connection.in_transaction():
        raise ValueError("导出执行资格需要调用方当前事务")
    context = proof.execution_context
    require_current_authorization(
        connection,
        store,
        identity,
        context,
        proof.organization_id,
        "model.export",
        restricted_locks=True,
        authenticated_identity=proof.authenticated_identity,
    )
    record = identity.validate_current(
        proof.authenticated_identity,
        lambda issuer, subject: store.read_identity_in_transaction(
            connection, issuer, subject, restricted_locks=True
        ),
        lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
        lambda digest: store.read_session_in_transaction(connection, digest, restricted_locks=True),
    )
    if proof.authenticated_identity.transport == "SESSION":
        digest = proof.authenticated_identity.session_digest
        if digest is None:
            raise ValueError("导出原会话身份缺少会话关联")
        selected = store.read_scope_in_transaction(connection, digest)
        if selected != proof.session_scope or not scope_is_current(
            selected, record, datetime.now(UTC)
        ):
            raise PermissionError("导出原会话范围已经变化或失效")
    for model in proof.models:
        current = identity.authorize_record(
            record,
            AccessRequest(
                environment_id=proof.environment_id,
                organization_id=proof.organization_id,
                resource_id=model.model_id,
                action="model.read",
                purpose=proof.purpose,
                delegation_id=context.delegation_id,
            ),
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
        )
        require_current_authorization(
            connection,
            store,
            identity,
            current,
            model.model_id,
            "model.read",
            restricted_locks=True,
            authenticated_identity=proof.authenticated_identity,
        )
    return [model.model_id for model in proof.models]
