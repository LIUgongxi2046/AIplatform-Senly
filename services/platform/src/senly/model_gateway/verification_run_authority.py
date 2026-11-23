from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.assets.model_verification import verify_model_input_sources
from senly.assets.revisions import AssetService
from senly.contracts.capability_models import (
    ModelVerificationInputDefinition,
    ModelVerificationProfileDefinition,
)
from senly.contracts.core_models import SessionScope
from senly.contracts.metering_models import ModelCallView
from senly.identity.authorization import require_current_authorization, trusted_request_identity
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.service import IdentityService
from senly.metering.queries import MeteringQueries
from senly.runtime.authority import RuntimeSourceAccess, RuntimeSourceResult
from senly.runtime.results import ResultStore, RunScope, set_scope


@dataclass(frozen=True)
class VerificationRunBinding:
    environment_id: UUID
    organization_id: UUID
    verification_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    principal_id: UUID
    model_id: UUID
    revision: str
    profile_ref: UUID
    input_ref: UUID
    scope_ref: UUID
    budget_scope_id: UUID
    purpose: str


class VerificationResultSourceGuard:
    def __init__(self, identity: IdentityService, assets: AssetService) -> None:
        if not isinstance(identity.store, PostgresIdentityStore):
            raise TypeError("模型验证资料读取需要持久身份存储")
        self.identity = identity
        self.store = identity.store
        self.assets = assets

    def __call__(
        self, request: Request, connection: Connection, proof: VerificationRunBinding
    ) -> bool:
        authenticated = trusted_request_identity(request)
        if authenticated.principal_id != proof.principal_id:
            return False
        record = self.identity.validate_current(
            authenticated,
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
        contexts: dict[UUID, TrustedExecutionContext] = {}
        for revision_id in (proof.profile_ref, proof.input_ref):
            decision = self.identity.check_authorization(
                record,
                AccessRequest(
                    environment_id=proof.environment_id,
                    organization_id=proof.organization_id,
                    resource_id=revision_id,
                    action="asset_revision.read",
                    purpose=proof.purpose,
                ),
                self.identity.store.read_identity,
            )
            if isinstance(decision, IdentityFailure):
                raise decision
            require_current_authorization(
                connection,
                self.store,
                self.identity,
                decision,
                revision_id,
                "asset_revision.read",
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            contexts[revision_id] = decision
        rows = connection.execute(
            text(
                "SELECT asset_revision_id,status FROM assets.revision "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND asset_revision_id=ANY(:revisions) ORDER BY asset_revision_id FOR SHARE"
            ),
            {
                "environment": proof.environment_id,
                "organization": proof.organization_id,
                "revisions": [proof.profile_ref, proof.input_ref],
            },
        ).all()
        if len(rows) != 2 or any(row.status != "Published" for row in rows):
            return False

        def asset_authority(
            current: Connection,
            original: TrustedExecutionContext,
            revision_id: UUID,
            action: str,
        ) -> TrustedExecutionContext:
            if (
                current is not connection
                or action != "asset_revision.read"
                or original.environment_id != proof.environment_id
                or original.organization_id != proof.organization_id
                or original.initiator_id != proof.principal_id
                or original.executor_id != proof.principal_id
                or original.purpose != proof.purpose
            ):
                raise PermissionError("模型验证历史资产依赖授权范围不一致")
            decision = self.identity.check_authorization(
                record,
                AccessRequest(
                    environment_id=proof.environment_id,
                    organization_id=proof.organization_id,
                    resource_id=revision_id,
                    action=action,
                    purpose=proof.purpose,
                ),
                self.identity.store.read_identity,
            )
            if isinstance(decision, IdentityFailure):
                raise decision
            require_current_authorization(
                connection,
                self.store,
                self.identity,
                decision,
                revision_id,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            return decision

        reader = AssetService(
            self.assets.engine,
            self.assets.schemas,
            asset_authority,
            kind_schemas=self.assets.kind_schemas,
        )
        profile_record = reader.read_published_in_transaction(
            connection, contexts[proof.profile_ref], proof.profile_ref, "MODEL_VERIFICATION_PROFILE"
        )
        input_record = reader.read_published_in_transaction(
            connection, contexts[proof.input_ref], proof.input_ref, "MODEL_VERIFICATION_INPUT"
        )
        profile = ModelVerificationProfileDefinition.model_validate(profile_record.content.content)
        input_definition = ModelVerificationInputDefinition.model_validate(
            input_record.content.content
        )
        if (
            profile.model_id != proof.model_id
            or profile.model_revision != proof.revision
            or profile.input_ref != proof.input_ref
            or profile.input_checksum != input_record.content.checksum
            or profile.scope_ref != proof.scope_ref
            or profile.budget_scope_id != proof.budget_scope_id
            or profile.purpose != proof.purpose
            or input_definition.purpose != proof.purpose
            or input_definition.data_policy_ref != profile.configuration.data_policy_ref
            or input_definition.retention_policy_id != profile.configuration.retention_policy_id
        ):
            raise ValueError("模型验证历史资料与原运行依据不一致")
        verify_model_input_sources(connection, contexts[proof.input_ref], input_record.content)
        return True


class ModelVerificationRunAuthority:
    def __init__(
        self,
        engine: Engine,
        identity: IdentityService,
        results: ResultStore,
        scope: Callable[[Request], SessionScope | None],
        authorize: Callable[[Request, UUID, str], TrustedExecutionContext],
        source_access: Callable[[Request, Connection, VerificationRunBinding], bool],
    ) -> None:
        if not isinstance(identity.store, PostgresIdentityStore):
            raise TypeError("模型验证运行来源需要持久身份存储")
        self.engine = engine
        self.identity = identity
        self.store = identity.store
        self.results = results
        self.scope = scope
        self.model_authorize = authorize
        self.source_access = source_access

    def original_usage(
        self, request: Request, call_id: UUID, queries: MeteringQueries,
        *, connection: Connection | None = None,
    ) -> ModelCallView | None:
        selected = self.scope(request)
        authenticated = trusted_request_identity(request)
        if selected is None or authenticated.session_digest is None:
            return None
        transaction = queries.engine.begin() if connection is None else nullcontext(connection)
        with transaction as connection:
            set_scope(
                connection, RunScope(selected.environment_id, selected.organization_id, call_id)
            )
            original = connection.execute(
                text(
                    "SELECT a.run_id,a.step_id,a.purpose "
                    "FROM model_gateway.verification_authority a "
                    "JOIN metering.model_call c "
                    "USING(environment_id,organization_id,run_id,step_id) "
                    "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                    "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                    "AND a.principal_id=:principal AND a.principal_id=r.initiator_id "
                    "AND a.principal_id=c.initiator_id AND a.purpose=r.purpose "
                    "AND c.call_id=:call AND c.model_id=a.model_id AND c.model_revision=a.revision "
                    "AND c.invocation_key='model-verification:'||a.verification_id::text"
                ),
                {
                    "environment": selected.environment_id,
                    "organization": selected.organization_id,
                    "principal": authenticated.principal_id,
                    "call": call_id,
                },
            ).one_or_none()
            if original is None:
                return None
            authority = self.model_authorize(request, selected.organization_id, "usage.read")
            if (
                authority.environment_id != selected.environment_id
                or authority.organization_id != selected.organization_id
                or authority.initiator_id != authenticated.principal_id
                or authority.executor_id != authenticated.principal_id
                or authority.purpose != selected.purpose
                or authority.purpose != original.purpose
            ):
                raise PermissionError("调用计量超出当前员工或原用途范围")
            require_current_authorization(
                connection, self.store, self.identity, authority, selected.organization_id,
                "usage.read", restricted_locks=True, authenticated_identity=authenticated,
            )
            current_scope = self.store.read_scope_in_transaction(
                connection, authenticated.session_digest
            )
            if current_scope != selected:
                raise PermissionError("读取调用计量时会话范围已变化")
            call = queries.call(authority, call_id, connection=connection)
            if (call.run_id, call.step_id) != (original.run_id, original.step_id):
                raise PermissionError("调用计量与原验证步骤不一致")
            return call

    def original_receipt_access(
        self, request: Request, call_id: UUID, queries: MeteringQueries, connection: Connection,
    ) -> tuple[TrustedExecutionContext, ModelCallView]:
        call = self.original_usage(request, call_id, queries, connection=connection)
        selected = self.scope(request)
        if call is None or selected is None:
            raise PermissionError("调用计量超出当前员工或原用途范围")
        proof = self._find(connection, selected, call.run_id)
        if proof is None or (proof.step_id, proof.model_id, proof.revision) != (
            call.step_id, call.configuration.model_id, call.configuration.model_revision,
        ):
            raise PermissionError("调用计量与原验证步骤不一致")
        self._access(request, proof, "run.read").revalidate(connection)
        authenticated = trusted_request_identity(request)
        permission = "usage_reconciliation.execute"
        context = self.model_authorize(request, proof.model_id, permission)
        if (
            context.environment_id, context.organization_id, context.initiator_id,
            context.executor_id, context.purpose,
        ) != (
            proof.environment_id, proof.organization_id, proof.principal_id,
            proof.principal_id, proof.purpose,
        ):
            raise PermissionError("查单授权与原员工及用途不一致")
        require_current_authorization(
            connection, self.store, self.identity, context, proof.model_id, permission,
            restricted_locks=True, authenticated_identity=authenticated,
        )
        return context, call

    def _find(
        self, connection: Connection, scope: SessionScope | TrustedExecutionContext, run_id: UUID
    ) -> VerificationRunBinding | None:
        set_scope(connection, RunScope(scope.environment_id, scope.organization_id, run_id))
        row = connection.execute(
            text(
                "SELECT a.environment_id,a.organization_id,a.verification_id,a.run_id,"
                "a.step_id,a.job_id,a.principal_id,a.model_id,a.revision,a.profile_ref,"
                "a.input_ref,a.scope_ref,a.budget_scope_id,a.purpose,r.initiator_id,r.purpose "
                "AS run_purpose "
                "FROM model_gateway.verification_authority a "
                "JOIN runtime.run r USING(environment_id,organization_id,run_id) "
                "JOIN model_gateway.verification v USING "
                "(environment_id,organization_id,verification_id,run_id,model_id,revision) "
                "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                "AND a.run_id=:run"
            ),
            {
                "environment": scope.environment_id,
                "organization": scope.organization_id,
                "run": run_id,
            },
        ).one_or_none()
        if row is None:
            return None
        proof = VerificationRunBinding(
            environment_id=row.environment_id,
            organization_id=row.organization_id,
            verification_id=row.verification_id,
            run_id=row.run_id,
            step_id=row.step_id,
            job_id=row.job_id,
            principal_id=row.principal_id,
            model_id=row.model_id,
            revision=str(row.revision),
            profile_ref=row.profile_ref,
            input_ref=row.input_ref,
            scope_ref=row.scope_ref,
            budget_scope_id=row.budget_scope_id,
            purpose=row.purpose,
        )
        if row.initiator_id != proof.principal_id or row.run_purpose != proof.purpose:
            raise PermissionError("模型验证原运行与身份依据不一致")
        return proof

    def _access(
        self, request: Request, proof: VerificationRunBinding, action: str
    ) -> RuntimeSourceAccess:
        selected = self.scope(request)
        if selected is None:
            raise PermissionError("模型验证运行需要当前会话范围")
        read_context = self.model_authorize(request, proof.model_id, "model.read")
        cancel_context = (
            self.model_authorize(request, proof.model_id, "model.verify")
            if action == "run.cancel"
            else None
        )

        def revalidate(connection: Connection) -> None:
            authenticated = trusted_request_identity(request)
            if (
                authenticated.transport != "SESSION"
                or authenticated.session_digest is None
                or authenticated.principal_id != proof.principal_id
                or read_context.executor_id != proof.principal_id
                or read_context.initiator_id != proof.principal_id
                or read_context.environment_id != proof.environment_id
                or read_context.organization_id != proof.organization_id
                or read_context.purpose != proof.purpose
                or selected.environment_id != proof.environment_id
                or selected.organization_id != proof.organization_id
                or selected.purpose != proof.purpose
            ):
                raise PermissionError("当前主体或范围不能访问原模型验证运行")
            for current, permission in (
                (read_context, "model.read"),
                (cancel_context, "model.verify"),
            ):
                if current is not None:
                    if (
                        current.environment_id != proof.environment_id
                        or current.organization_id != proof.organization_id
                        or current.initiator_id != proof.principal_id
                        or current.executor_id != proof.principal_id
                        or current.purpose != proof.purpose
                    ):
                        raise PermissionError("模型验证运行授权范围或主体不一致")
                    require_current_authorization(
                        connection,
                        self.store,
                        self.identity,
                        current,
                        proof.model_id,
                        permission,
                        restricted_locks=True,
                        authenticated_identity=authenticated,
                    )
            record = self.identity.validate_current(
                authenticated,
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
            current_scope = self.store.read_scope_in_transaction(
                connection, authenticated.session_digest
            )
            if current_scope != selected or not scope_is_current(
                selected, record, datetime.now(UTC)
            ):
                raise PermissionError("模型验证运行的当前会话范围已经变化")
            current_proof = self._find(connection, selected, proof.run_id)
            if current_proof != proof:
                raise PermissionError("模型验证原运行绑定已经变化")
            if not self.source_access(request, connection, proof):
                raise PermissionError("模型验证原资料当前不可读取")

        return RuntimeSourceAccess(
            read_context.model_copy(update={"resource_id": proof.run_id, "action": action}),
            revalidate,
        )

    def authorize(
        self,
        request: Request,
        run_id: UUID,
        action: str,
        *,
        scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceAccess | None:
        if action not in {"run.read", "run.cancel"}:
            return None
        selected = scope_hint if scope_hint is not None else self.scope(request)
        if selected is None:
            return None
        with self.engine.begin() as connection:
            proof = self._find(connection, selected, run_id)
            if proof is None:
                return None
            access = self._access(request, proof, action)
            access.revalidate(connection)
            return access

    def result_access(
        self,
        request: Request,
        connection: Connection,
        result_ref: UUID,
        *,
        scope_hint: TrustedExecutionContext | None = None,
    ) -> RuntimeSourceResult | None:
        selected = scope_hint if scope_hint is not None else self.scope(request)
        if selected is None:
            return None
        set_scope(
            connection, RunScope(selected.environment_id, selected.organization_id, result_ref)
        )
        row = connection.execute(
            text(
                "SELECT a.run_id,v.document FROM model_gateway.verification_authority a "
                "JOIN model_gateway.verification v USING "
                "(environment_id,organization_id,verification_id,run_id,model_id,revision) "
                "JOIN runtime.result r ON r.environment_id=a.environment_id "
                "AND r.organization_id=a.organization_id AND r.run_id=a.run_id "
                "AND r.object_id=a.step_id AND r.result_ref::text=v.document->>'result_ref' "
                "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                "AND r.result_ref=:result"
            ),
            {
                "environment": selected.environment_id,
                "organization": selected.organization_id,
                "result": result_ref,
            },
        ).one_or_none()
        if row is None:
            return None
        proof = self._find(connection, selected, row.run_id)
        if proof is None:
            raise PermissionError("模型验证结果缺少原运行绑定")
        access = self._access(request, proof, "run.read")
        access.revalidate(connection)
        result = self.results.read(
            connection,
            RunScope(proof.environment_id, proof.organization_id, proof.run_id),
            result_ref,
        )
        if (
            str(result.schema_id)
            != "urn:senly:lld:capabilities:1.0.0#/$defs/CapabilityVerificationResult"
            or result.schema_version != "1.0.0"
            or result.content != row.document
        ):
            raise ValueError("模型验证受控结果与原记录不一致")
        return RuntimeSourceResult(access, result)

    def list_runs(self, request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
        selected = self.scope(request)
        if selected is None:
            return None, []
        authenticated = trusted_request_identity(request)
        if authenticated.transport != "SESSION" or authenticated.session_digest is None:
            raise PermissionError("模型验证运行需要当前会话身份")
        with self.engine.begin() as connection:
            set_scope(
                connection, RunScope(selected.environment_id, selected.organization_id, UUID(int=0))
            )
            record = self.identity.validate_current(
                authenticated,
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
            current_scope = self.store.read_scope_in_transaction(
                connection, authenticated.session_digest
            )
            if current_scope != selected or not scope_is_current(
                selected, record, datetime.now(UTC)
            ):
                raise PermissionError("模型验证运行的当前会话范围已经变化")
            rows = connection.execute(
                text(
                    "SELECT run_id,model_id FROM model_gateway.verification_authority "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND principal_id=:principal AND purpose=:purpose"
                ),
                {
                    "environment": selected.environment_id,
                    "organization": selected.organization_id,
                    "principal": authenticated.principal_id,
                    "purpose": selected.purpose,
                },
            ).all()
            valid: list[UUID] = []
            first: TrustedExecutionContext | None = None
            for row in rows:
                decision = self.identity.check_authorization(
                    record,
                    AccessRequest(
                        environment_id=selected.environment_id,
                        organization_id=selected.organization_id,
                        resource_id=row.model_id,
                        action="model.read",
                        purpose=selected.purpose,
                    ),
                    self.identity.store.read_identity,
                )
                if isinstance(decision, IdentityFailure):
                    continue
                require_current_authorization(
                    connection,
                    self.store,
                    self.identity,
                    decision,
                    row.model_id,
                    "model.read",
                    restricted_locks=True,
                    authenticated_identity=authenticated,
                )
                proof = self._find(connection, selected, row.run_id)
                if proof is None:
                    raise ValueError("模型验证原运行缺少完整绑定")
                if not self.source_access(request, connection, proof):
                    continue
                access = self._access(request, proof, "run.read")
                access.revalidate(connection)
                valid.append(row.run_id)
                first = first or access.context
            return first, valid
