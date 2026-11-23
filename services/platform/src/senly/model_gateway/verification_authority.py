from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal, Self, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import ModelVerificationInput
from senly.contracts.core_models import SessionScope
from senly.contracts.signing import parameter_digest
from senly.identity.authorization import require_current_authorization
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.service import IdentityService
from senly.model_gateway.export_authority import ExportAuthentication
from senly.runtime.queue import JobLease


class VerificationAuthorization(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal["1.0.0"] = "1.0.0"
    environment_id: UUID
    organization_id: UUID
    verification_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    principal_id: UUID
    model_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    profile_ref: UUID
    input_ref: UUID
    scope_ref: UUID
    budget_scope_id: UUID
    scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    session_scope_id: UUID | None
    purpose: str
    authenticated_identity: AuthenticatedIdentity
    execution_context: TrustedExecutionContext
    session_scope: SessionScope | None
    request_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        context = self.execution_context
        if (
            context.environment_id != self.environment_id
            or context.organization_id != self.organization_id
            or context.resource_id != self.model_id
            or context.action != "model.verify"
            or context.initiator_id != self.principal_id
            or context.executor_id != self.principal_id
            or context.purpose != self.purpose
            or context.policy_version != self.policy_version
            or self.authenticated_identity.principal_id != self.principal_id
        ):
            raise ValueError("模型验证原身份与授权依据不一致")
        if self.authenticated_identity.transport == "SESSION":
            scope = self.session_scope
            if (
                scope is None
                or scope.scope_id != self.session_scope_id
                or scope.organization_id != self.scope_ref
                or scope.scope_version != self.scope_version
                or scope.policy_version != self.policy_version
                or scope.environment_id != self.environment_id
                or scope.organization_id != self.organization_id
                or scope.purpose != self.purpose
                or self.authenticated_identity.session_digest is None
                or self.authenticated_identity.token_id is not None
            ):
                raise ValueError("模型验证原会话范围不一致")
        elif self.session_scope is not None or self.session_scope_id is not None:
            raise ValueError("Bearer模型验证不能声明会话范围")
        return self

    def digest(self) -> str:
        return parameter_digest(cast(dict[str, JsonValue], self.model_dump(mode="json")))


class VerificationAuthorityStore:
    def __call__(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        authentication: ExportAuthentication,
        request: ModelVerificationInput,
        verification_id: UUID,
        run_id: UUID,
        step_id: UUID,
        job_id: UUID,
        scope_version: str,
    ) -> None:
        selected = authentication.session_scope
        proof = VerificationAuthorization(
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            verification_id=verification_id,
            run_id=run_id,
            step_id=step_id,
            job_id=job_id,
            principal_id=context.initiator_id,
            model_id=context.resource_id,
            revision=request.revision,
            profile_ref=request.profile_ref,
            input_ref=request.input_ref,
            scope_ref=request.scope_ref,
            budget_scope_id=request.budget_scope_id,
            scope_version=scope_version,
            policy_version=context.policy_version,
            session_scope_id=selected.scope_id if selected else None,
            purpose=context.purpose,
            authenticated_identity=authentication.authenticated_identity,
            execution_context=context,
            session_scope=selected,
            request_hash=parameter_digest(request.model_dump(mode="json")),
        )
        if not connection.in_transaction():
            raise ValueError("模型验证原身份保存需要当前事务")
        values = proof.model_dump(mode="json")
        values.update(
            authority_hash=proof.digest(),
            revision=int(proof.revision),
            scope_version=int(proof.scope_version),
            policy_version=int(proof.policy_version),
        )
        connection.execute(
            text(
                "INSERT INTO model_gateway.verification_authority "
                "(environment_id,organization_id,verification_id,run_id,step_id,job_id,"
                "principal_id,model_id,revision,profile_ref,input_ref,scope_ref,budget_scope_id,"
                "scope_version,policy_version,session_scope_id,purpose,schema_version,"
                "authenticated_identity,execution_context,session_scope,request_hash,"
                "authority_hash) VALUES (:environment_id,:organization_id,:verification_id,"
                ":run_id,:step_id,:job_id,:principal_id,:model_id,:revision,:profile_ref,"
                ":input_ref,:scope_ref,:budget_scope_id,"
                ":scope_version,:policy_version,:session_scope_id,:purpose,:schema_version,"
                ":authenticated_identity,:execution_context,:session_scope,:request_hash,:authority_hash)"
            ).bindparams(
                bindparam("authenticated_identity", type_=JSONB),
                bindparam("execution_context", type_=JSONB),
                bindparam("session_scope", type_=JSONB(none_as_null=True)),
            ),
            values,
        )

    def read(
        self, connection: Connection, lease: JobLease, verification_id: UUID
    ) -> VerificationAuthorization:
        return self.read_for_job(
            connection,
            lease.environment_id,
            lease.organization_id,
            lease.run_id,
            lease.step_id,
            lease.job_id,
            verification_id,
        )

    def read_for_job(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        run_id: UUID,
        step_id: UUID,
        job_id: UUID,
        verification_id: UUID,
    ) -> VerificationAuthorization:
        if not connection.in_transaction():
            raise ValueError("模型验证原身份读取需要当前事务")
        row = (
            connection.execute(
                text(
                    "SELECT * FROM model_gateway.verification_authority "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND run_id=:run AND step_id=:step AND job_id=:job "
                    "AND verification_id=:verification"
                ),
                {
                    "environment": environment_id,
                    "organization": organization_id,
                    "run": run_id,
                    "step": step_id,
                    "job": job_id,
                    "verification": verification_id,
                },
            )
            .mappings()
            .one()
        )
        payload = dict(row)
        stored_hash = payload.pop("authority_hash")
        payload.pop("created_at")
        for key in ("revision", "scope_version", "policy_version"):
            payload[key] = str(payload[key])
        proof = VerificationAuthorization.model_validate(payload)
        if proof.digest() != stored_hash:
            raise ValueError("模型验证原身份摘要不一致")
        return proof


def revalidate_verification_authority(
    connection: Connection,
    store: PostgresIdentityStore,
    identity: IdentityService,
    proof: VerificationAuthorization,
) -> None:
    context = proof.execution_context
    require_current_authorization(
        connection,
        store,
        identity,
        context,
        proof.model_id,
        "model.verify",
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
            raise ValueError("模型验证原会话身份缺少会话关联")
        selected = store.read_scope_in_transaction(connection, digest)
        if selected != proof.session_scope or not scope_is_current(
            selected, record, datetime.now(UTC)
        ):
            raise PermissionError("模型验证原会话范围已经变化或失效")


class VerificationAuthorityGuard:
    def __init__(
        self,
        authorities: VerificationAuthorityStore,
        store: PostgresIdentityStore,
        identity: IdentityService,
        authorize_service: Callable[[Connection, TrustedExecutionContext, UUID, str], None],
    ) -> None:
        self.authorities = authorities
        self.store = store
        self.identity = identity
        self.authorize_service = authorize_service

    def __call__(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        request: ModelVerificationInput,
        verification_id: UUID,
    ) -> None:
        proof = self.authorities.read(connection, lease, verification_id)
        if (
            context.environment_id != proof.environment_id
            or context.organization_id != proof.organization_id
            or context.resource_id != proof.model_id
            or context.action != "model.verify"
            or context.initiator_id != proof.principal_id
            or context.purpose != proof.purpose
            or request.revision != proof.revision
            or request.profile_ref != proof.profile_ref
            or request.input_ref != proof.input_ref
            or request.scope_ref != proof.scope_ref
            or request.budget_scope_id != proof.budget_scope_id
            or parameter_digest(request.model_dump(mode="json")) != proof.request_hash
        ):
            raise PermissionError("模型验证执行身份与原运行依据不一致")
        revalidate_verification_authority(connection, self.store, self.identity, proof)
        self.authorize_service(connection, context, proof.model_id, "model.verify")


class VerificationSessionScopeGuard:
    def __init__(self, store: PostgresIdentityStore, identity: IdentityService) -> None:
        self.store = store
        self.identity = identity

    def __call__(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        authentication: ExportAuthentication,
        scope_ref: UUID,
    ) -> str:
        original = authentication.authenticated_identity
        selected = authentication.session_scope
        if original.transport != "SESSION" or original.session_digest is None or selected is None:
            raise PermissionError("模型验证需要当前有效的服务端会话范围")
        require_current_authorization(
            connection,
            self.store,
            self.identity,
            context,
            context.resource_id,
            "model.verify",
            restricted_locks=True,
            authenticated_identity=original,
        )
        current = self.store.read_scope_in_transaction(connection, original.session_digest)
        record = self.identity.validate_current(
            original,
            lambda issuer, subject: self.store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: self.store.is_token_revoked_in_transaction(
                connection, issuer, token
            ),
            lambda digest: self.store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        if (
            current != selected
            or selected.organization_id != scope_ref
            or selected.environment_id != context.environment_id
            or selected.organization_id != context.organization_id
            or selected.purpose != context.purpose
            or not scope_is_current(selected, record, datetime.now(UTC))
        ):
            raise PermissionError("模型验证当前会话范围不一致或已失效")
        return selected.scope_version
