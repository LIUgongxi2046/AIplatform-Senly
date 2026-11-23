from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from typing import Annotated, Any, Protocol, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import MetaData, Table, insert, select, text
from sqlalchemy.engine import Connection, RowMapping

from senly.contracts.core_models import Kind, PrincipalView, SessionScope
from senly.contracts.governance_models import AuditEventView, AuditPage
from senly.contracts.identity_models import (
    AuthorizationRoleDefinition,
    AuthorizationRoleView,
    CredentialReferenceDefinition,
    CredentialReferenceView,
    CredentialRotationInput,
    CredentialVerificationInput,
    CredentialVersionView,
    IdentityCorrectionInput,
    IdentityLifecycle,
    IdentityMappingDefinition,
    IdentityMappingPatchInput,
    IdentityMappingView,
    IdentityStateInput,
    IdentityVerifyInput,
    OrganizationView,
    ServiceDelegationInput,
    ServiceDelegationView,
    ServiceIdentityDefinition,
    ServiceIdentityView,
    State1,
    State2,
    WorkspaceDefinition,
    WorkspaceView,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.commands import ManagedCommand
from senly.identity.directory import (
    Authorize,
    CollectionAuthority,
    CurrentScope,
    IdentityDirectory,
)
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AuthenticatedIdentity,
    IdentityRecord,
    ScopedMembership,
    ServiceDelegation,
    ServiceOwnership,
    TrustedExecutionContext,
)
from senly.identity.organizations import RetentionPolicySource

VIEW_MODELS: dict[str, type[BaseModel]] = {
    "organizations": OrganizationView,
    "identity-mappings": IdentityMappingView,
    "authorization-roles": AuthorizationRoleView,
    "service-identities": ServiceIdentityView,
    "workspaces": WorkspaceView,
    "credential-references": CredentialReferenceView,
}
PERMISSION_PREFIX = {
    "organizations": "organization",
    "identity-mappings": "identity_mapping",
    "authorization-roles": "authorization_role",
    "service-identities": "service_identity",
    "workspaces": "workspace",
    "credential-references": "credential_reference",
}
HISTORY_PREFIX = {
    **PERMISSION_PREFIX,
    "resource-authorizations": "resource_authorization",
}
OBJECT_REF = "urn:senly:identity:{kind}:{resource_id}"
type CommandHandler = Callable[
    [
        TrustedExecutionContext,
        SessionScope,
        UUID,
        BaseModel,
        str,
        str,
        AuthenticatedIdentity,
    ],
    BaseModel,
]
Mutate = Callable[[Connection, Any, datetime, UUID], Any]


class VerificationProof(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    expected_version: str
    source_record_ref: str
    verification_profile_ref: UUID
    definition_digest: str
    verification_ref: UUID
    verified_at: AwareDatetime
    expires_at: AwareDatetime


class VerificationSource(Protocol):
    mode: str

    def verify(
        self,
        kind: str,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
    ) -> VerificationProof: ...

    def revalidate(
        self,
        connection: Connection,
        kind: str,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
        proof: VerificationProof,
    ) -> None: ...


class UnavailableVerificationSource:
    mode = "UNAVAILABLE"

    def verify(
        self,
        kind: str,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
    ) -> VerificationProof:
        raise IdentityFailure(
            503,
            "IDENTITY_VERIFICATION_UNAVAILABLE",
            "当前范围缺少相应身份核查来源",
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
        raise IdentityFailure(
            503, "IDENTITY_VERIFICATION_UNAVAILABLE", "当前范围缺少相应身份核查来源"
        )


class SimulatedVerificationSource:
    mode = "SIMULATED"

    def __init__(self, proofs: tuple[VerificationProof, ...]) -> None:
        self.proofs = {
            (proof.kind, proof.environment_id, proof.organization_id, proof.resource_id): (
                proof.model_copy(deep=True)
            )
            for proof in proofs
        }
        if len(self.proofs) != len(proofs):
            raise ValueError("身份核查凭据的对象重复")

    def verify(
        self,
        kind: str,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
    ) -> VerificationProof:
        resource_id = current.model_dump()["resource_id"]
        proof = self.proofs.get((kind, scope.environment_id, scope.organization_id, resource_id))
        if proof is None:
            raise IdentityFailure(
                503, "IDENTITY_VERIFICATION_UNAVAILABLE", "当前范围缺少相应身份核查来源"
            )
        now = datetime.now(UTC)
        definition = current.model_dump(mode="json")["definition"]
        if (
            proof.expected_version != current.model_dump()["version"]
            or proof.source_record_ref != command.source_record_ref
            or proof.verification_profile_ref != command.verification_profile_ref
            or proof.definition_digest != parameter_digest(definition)
            or not proof.verified_at <= now < proof.expires_at
        ):
            raise IdentityFailure(
                503, "IDENTITY_VERIFICATION_STALE", "当前身份核查来源已经变化或失效"
            )
        return proof

    def revalidate(
        self,
        connection: Connection,
        kind: str,
        scope: SessionScope,
        current: BaseModel,
        command: IdentityVerifyInput,
        proof: VerificationProof,
    ) -> None:
        raise IdentityFailure(
            503, "IDENTITY_VERIFICATION_UNAVAILABLE", "当前范围缺少持久身份核查来源"
        )


class ManagedResourceService:
    def __init__(
        self,
        directory: IdentityDirectory,
        audit: AuditStore,
        policies: RetentionPolicySource,
        verification: VerificationSource | None = None,
    ) -> None:
        if policies.mode != directory.authority.settings.mode:
            raise ValueError("审计政策来源与当前环境模式不符")
        self.directory = directory
        self.audit = audit
        self.policies = policies
        self.commands = ManagedCommand(directory, audit, policies)
        self.verification = verification or UnavailableVerificationSource()
        if self.verification.mode not in (directory.authority.settings.mode, "UNAVAILABLE"):
            raise ValueError("身份核查来源与当前环境模式不符")
        metadata = MetaData(schema="identity")
        self.audit_event = Table(
            "audit_event", metadata, schema="governance", autoload_with=directory.store.engine
        )
        self.snapshots = Table("consumer_snapshot", metadata, autoload_with=directory.store.engine)

    def _select(
        self, connection: Connection, context: TrustedExecutionContext, kind: str, resource_id: UUID
    ) -> Any:
        payload = (
            connection.execute(
                select(self.directory.resource.c.payload).where(
                    self.directory.resource.c.environment_id == context.environment_id,
                    self.directory.resource.c.organization_id == context.organization_id,
                    self.directory.resource.c.resource_id == resource_id,
                    self.directory.resource.c.resource_kind == kind,
                )
            )
            .mappings()
            .one_or_none()
        )
        if payload is None:
            raise IdentityFailure(404, "IDENTITY_RESOURCE_UNAVAILABLE", "当前范围没有对应管理对象")
        return VIEW_MODELS[kind].model_validate(payload["payload"])

    def _identity(
        self, request: Request, context: TrustedExecutionContext
    ) -> AuthenticatedIdentity:
        identity = self.directory.authority.authenticate(request, None)
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与授权主体不一致")
        return identity

    def create(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        kind: str,
        definition: BaseModel,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        permission = PERMISSION_PREFIX[kind] + ".create"
        resource = self.directory.resources[kind]
        if resource.create_schema is None:
            raise ValueError(f"{kind}缺少创建输入Schema")
        self.directory.schemas.validate_reference(
            resource.create_schema, definition.model_dump(mode="json")
        )
        digest = parameter_digest(
            {
                "kind": kind,
                "definition": definition.model_dump(mode="json"),
                "session_scope": scope.model_dump(mode="json"),
            }
        )
        operation = PERMISSION_PREFIX[kind] + ".create"
        with self.directory.store.transaction() as connection:
            checked_at, policy = self.commands.begin(
                connection,
                context,
                scope,
                identity,
                resource_id=context.organization_id,
                action=permission,
                operation=operation,
                key=key,
                code=kind.replace("-", "_").upper(),
                denial="当前范围没有创建该管理对象的权限",
            )
            self.directory.lock_directory_exclusive(connection, context, kind)
            checked_at = self.commands.recheck_after_lock(
                connection, context, scope, identity, context.organization_id, permission, policy
            )
            prior = self.commands.prior(
                connection, context, operation, key, digest, VIEW_MODELS[kind]
            )
            if prior is not None:
                return prior
            view = self._new_view(connection, context, kind, definition, checked_at)
            document = view.model_dump(mode="json")
            self.directory.schemas.validate_reference(resource.view_schema, document)
            self.commands.insert_resource(
                connection,
                context,
                view,
                document,
                kind=kind,
                operation=operation,
                key=key,
                digest=digest,
                checked_at=checked_at,
                policy=policy,
            )
        return view

    def _new_view(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        kind: str,
        definition: BaseModel,
        checked_at: datetime,
    ) -> BaseModel:
        base: dict[str, Any] = {
            "environment_id": context.environment_id,
            "organization_id": context.organization_id,
            "resource_id": uuid4(),
            "version": "1",
            "created_by": context.executor_id,
            "created_at": checked_at,
            "updated_at": checked_at,
        }
        if kind == "identity-mappings":
            mapping = definition
            assert isinstance(mapping, IdentityMappingDefinition)
            principal = self._mapping_principal(connection, context, mapping)
            record = self.directory.store.read_principal_in_transaction(
                connection, context.environment_id, principal
            )
            if record is None:
                raise IdentityFailure(
                    409, "IDENTITY_PRINCIPAL_UNAVAILABLE", "员工身份映射缺少当前主体"
                )
            memberships = tuple(
                ScopedMembership(
                    environment_id=context.environment_id,
                    organization_id=item.organization_id,
                    membership_id=item.membership_id,
                    position_id=item.position_id,
                    role_ids=item.role_ids,
                    valid_from=item.valid_from,
                    valid_until=item.valid_until,
                )
                for item in mapping.memberships
            )
            updated = record.model_copy(
                update={
                    "memberships": memberships,
                    "allowed_client_ids": tuple(item.root for item in mapping.allowed_client_ids),
                    "policy_version": str(int(record.policy_version) + 1),
                }
            )
            self.directory.store.put_identity_in_transaction(connection, updated)
            return IdentityMappingView(
                **base,
                definition=mapping,
                principal_id=principal,
                status=IdentityLifecycle.Pending,
                authentication_version="1",
                policy_version=updated.policy_version,
                tokens_valid_after=checked_at,
                verification_ref=None,
                superseded_by=None,
            )
        if kind == "authorization-roles":
            assert isinstance(definition, AuthorizationRoleDefinition)
            return AuthorizationRoleView(
                **base,
                definition=definition,
                status=IdentityLifecycle.Pending,
                decision_ref=None,
                policy_version=None,
            )
        if kind == "service-identities":
            service = definition
            assert isinstance(service, ServiceIdentityDefinition)
            principal_id = uuid4()
            record = IdentityRecord(
                environment_id=context.environment_id,
                issuer=self.directory.authority.settings.issuer,
                subject=service.external_subject,
                principal=PrincipalView(
                    principal_id=principal_id,
                    kind=Kind.SERVICE,
                    display_name=service.name,
                    status="Active",
                ),
                enabled=True,
                authentication_version="1",
                tokens_valid_after=checked_at,
                allowed_client_ids=tuple(item.root for item in service.allowed_client_ids),
                memberships=(),
                grants=(),
                policy_version="1",
                service_ownership=ServiceOwnership(
                    organization_id=context.organization_id,
                    department_id=service.department_id,
                    responsible_employee_id=service.responsible_employee_id,
                    cost_center_id=service.cost_center_id,
                    budget_scope_id=service.budget_scope_id,
                    purpose=service.purpose,
                    valid_from=service.valid_from,
                    valid_until=service.valid_until,
                    approval_ref=service.approval_ref,
                ),
                delegations=(),
            )
            self.directory.store.put_identity_in_transaction(connection, record)
            return ServiceIdentityView(
                **base,
                definition=service,
                principal_id=principal_id,
                status=IdentityLifecycle.Pending,
                authentication_version="1",
                policy_version="1",
                verification_ref=None,
                delegations=[],
            )
        if kind == "workspaces":
            workspace = definition
            assert isinstance(workspace, WorkspaceDefinition)
            return WorkspaceView(
                **base,
                definition=workspace,
                status=IdentityLifecycle.Pending,
                member_count=str(len(workspace.members)),
                verification_ref=None,
            )
        if kind == "credential-references":
            credential = definition
            assert isinstance(credential, CredentialReferenceDefinition)
            return CredentialReferenceView(
                **base,
                definition=credential,
                state=State2.Pending,
                current_version_id=None,
                pending_version_id=None,
                last_rotated_at=None,
                next_rotation_at=None,
                verification_ref=None,
                recovery_condition_ref=None,
                consumer_set_snapshot_ref=None,
                effect_receipts=[],
                versions=[],
            )
        raise ValueError(f"当前管理对象不支持创建：{kind}")

    def _mapping_principal(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        definition: IdentityMappingDefinition,
    ) -> UUID:
        row = connection.execute(
            select(self.directory.store.external_identity.c.principal_id).where(
                self.directory.store.external_identity.c.environment_id == context.environment_id,
                self.directory.store.external_identity.c.external_subject
                == definition.external_subject,
            )
        ).scalar_one_or_none()
        if row is None:
            raise IdentityFailure(
                409,
                "IDENTITY_PRINCIPAL_UNAVAILABLE",
                "当前员工身份尚未由可信入口建立",
            )
        return row

    def update(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        kind: str,
        resource_id: UUID,
        definition: BaseModel,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        resource = self.directory.resources[kind]
        if resource.patch_schema is None:
            raise ValueError(f"{kind}缺少更新输入Schema")
        self.directory.schemas.validate_reference(
            resource.patch_schema, definition.model_dump(mode="json")
        )
        permission = PERMISSION_PREFIX[kind] + ".update"
        operation = PERMISSION_PREFIX[kind] + ".update"
        digest = parameter_digest(
            {
                "kind": kind,
                "resource_id": str(resource_id),
                "definition": definition.model_dump(mode="json"),
                "expected_version": expected_version,
                "session_scope": scope.model_dump(mode="json"),
            }
        )
        with self.directory.store.transaction() as connection:
            checked_at, policy = self.commands.begin(
                connection,
                context,
                scope,
                identity,
                resource_id=resource_id,
                action=permission,
                operation=operation,
                key=key,
                code=kind.replace("-", "_").upper(),
                denial="当前范围没有更新该管理对象的权限",
            )
            self.directory.lock_directory_exclusive(connection, context, kind)
            checked_at = self.commands.recheck_after_lock(
                connection, context, scope, identity, resource_id, permission, policy
            )
            prior = self.commands.prior(
                connection, context, operation, key, digest, VIEW_MODELS[kind]
            )
            if prior is not None:
                return prior
            current = self._select(connection, context, kind, resource_id)
            if current.version != expected_version:
                raise IdentityFailure(
                    409,
                    "IDENTITY_RESOURCE_STALE",
                    "当前管理对象版本已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            view = self._merge(current, kind, definition, checked_at)
            document = view.model_dump(mode="json")
            self.directory.schemas.validate_reference(resource.view_schema, document)
            self.commands.update_resource(
                connection,
                context,
                view,
                document,
                kind=kind,
                expected_version=expected_version,
                operation=operation,
                key=key,
                digest=digest,
                checked_at=checked_at,
                policy=policy,
            )
        return view

    def _merge(self, current: Any, kind: str, definition: BaseModel, checked_at: datetime) -> Any:
        if isinstance(definition, IdentityMappingPatchInput):
            changes = definition.model_dump(mode="json", exclude_unset=True)
            merged = current.definition.model_copy(
                update={name: getattr(definition, name) for name in changes}
            )
        else:
            merged = definition
        changes: dict[str, Any] = {
            "version": str(int(current.version) + 1),
            "updated_at": checked_at,
        }
        if kind == "identity-mappings":
            changes.update(
                {
                    "definition": merged,
                    "authentication_version": str(int(current.authentication_version) + 1),
                    "tokens_valid_after": checked_at,
                    "verification_ref": None,
                }
            )
        elif kind == "service-identities":
            assert isinstance(merged, ServiceIdentityDefinition)
            if (
                merged.external_subject != current.definition.external_subject
                or merged.identity_provider_id != current.definition.identity_provider_id
            ):
                raise IdentityFailure(
                    409,
                    "SERVICE_IDENTITY_SUBJECT_IMMUTABLE",
                    "服务主体与身份提供方不能通过配置更新更换",
                )
        elif kind == "workspaces":
            assert isinstance(merged, WorkspaceDefinition)
            changes["member_count"] = str(len(merged.members))
        view = current.model_copy(update={**changes, "definition": merged})
        return view

    def _apply(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        kind: str,
        resource_id: UUID,
        identity: AuthenticatedIdentity,
        *,
        action: str,
        operation: str,
        key: str,
        expected_version: str,
        payload: BaseModel,
        mutate: Mutate,
    ) -> BaseModel:
        digest = parameter_digest(
            {
                "kind": kind,
                "resource_id": str(resource_id),
                "action": action,
                "expected_version": expected_version,
                "payload": payload.model_dump(mode="json"),
                "session_scope": scope.model_dump(mode="json"),
            }
        )
        with self.directory.store.transaction() as connection:
            checked_at, policy = self.commands.begin(
                connection,
                context,
                scope,
                identity,
                resource_id=resource_id,
                action=action,
                operation=operation,
                key=key,
                code=PERMISSION_PREFIX[kind].upper(),
                denial="当前范围没有执行该管理动作的权限",
            )
            self.directory.lock_directory_exclusive(connection, context, kind)
            checked_at = self.commands.recheck_after_lock(
                connection, context, scope, identity, resource_id, action, policy
            )
            prior = self.commands.prior(
                connection, context, operation, key, digest, VIEW_MODELS[kind]
            )
            if prior is not None:
                return prior
            current = self._select(connection, context, kind, resource_id)
            if current.version != expected_version:
                raise IdentityFailure(
                    409,
                    "IDENTITY_RESOURCE_STALE",
                    "当前管理对象版本已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            event_id = uuid4()
            view = mutate(connection, current, checked_at, event_id)
            view = self._next(view, checked_at)
            document = view.model_dump(mode="json")
            self.directory.schemas.validate_reference(
                self.directory.resources[kind].view_schema, document
            )
            self.commands.update_resource(
                connection,
                context,
                view,
                document,
                kind=kind,
                expected_version=expected_version,
                operation=operation,
                key=key,
                digest=digest,
                checked_at=checked_at,
                policy=policy,
                event_id=event_id,
            )
        return view

    @staticmethod
    def _next(view: Any, checked_at: datetime) -> Any:
        return view.model_copy(
            update={
                "version": str(int(view.version) + 1),
                "updated_at": checked_at,
            }
        )

    def state(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        kind: str,
        resource_id: UUID,
        command: IdentityStateInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
        *,
        command_name: str,
        status: IdentityLifecycle,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.status in (IdentityLifecycle.Revoked, IdentityLifecycle.Disabled):
                raise IdentityFailure(
                    409,
                    "IDENTITY_STATE_CONFLICT",
                    "当前管理对象已经停用或撤销",
                    RecoveryAction.READ_CURRENT,
                )
            changes: dict[str, Any] = {"status": status}
            if hasattr(current, "decision_ref"):
                changes["decision_ref"] = event_id
            if kind == "service-identities":
                record = self.directory.store.read_principal_in_transaction(
                    connection, context.environment_id, current.principal_id
                )
                if record is not None:
                    self.directory.store.put_identity_in_transaction(
                        connection,
                        record.model_copy(
                            update={
                                "enabled": False,
                                "policy_version": str(int(record.policy_version) + 1),
                            }
                        ),
                    )
            return current.model_copy(update=changes)

        return self._apply(
            context,
            scope,
            kind,
            resource_id,
            identity,
            action=PERMISSION_PREFIX[kind] + "." + command_name,
            operation=PERMISSION_PREFIX[kind] + "." + command_name,
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def approve_role(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: IdentityStateInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.status is not IdentityLifecycle.Pending:
                raise IdentityFailure(409, "IDENTITY_STATE_CONFLICT", "当前角色不处于待审批状态")
            if current.definition.owner_id == context.executor_id:
                raise IdentityFailure(
                    403, "ROLE_SEPARATION_DENIED", "角色负责人不能审批本人提交的角色"
                )
            return current.model_copy(
                update={
                    "status": IdentityLifecycle.Active,
                    "decision_ref": event_id,
                    "policy_version": context.policy_version,
                }
            )

        return self._apply(
            context,
            scope,
            "authorization-roles",
            resource_id,
            identity,
            action="authorization_role.approve",
            operation="authorization_role.approve",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def verify(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        kind: str,
        resource_id: UUID,
        command: IdentityVerifyInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        with self.directory.store.transaction() as connection:
            current = self._select(connection, context, kind, resource_id)
        if current.version != command.expected_version:
            raise IdentityFailure(409, "IDENTITY_RESOURCE_STALE", "当前管理对象版本已经变化")
        proof = self.verification.verify(kind, scope, current, command)

        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            self.verification.revalidate(connection, kind, scope, current, command, proof)
            if not proof.verified_at <= datetime.now(UTC) < proof.expires_at:
                raise IdentityFailure(
                    503, "IDENTITY_VERIFICATION_STALE", "当前身份核查来源已经变化或失效"
                )
            if (
                proof.expected_version != current.version
                or proof.definition_digest
                != parameter_digest(current.model_dump(mode="json")["definition"])
            ):
                raise IdentityFailure(
                    503, "IDENTITY_VERIFICATION_STALE", "当前身份核查来源已经变化或失效"
                )
            return current.model_copy(
                update={
                    "status": IdentityLifecycle.Active,
                    "verification_ref": proof.verification_ref,
                }
            )

        return self._apply(
            context,
            scope,
            kind,
            resource_id,
            identity,
            action=PERMISSION_PREFIX[kind] + ".verify",
            operation=PERMISSION_PREFIX[kind] + ".verify",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def correct_mapping(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: IdentityCorrectionInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.status in (IdentityLifecycle.Revoked, IdentityLifecycle.Disabled):
                raise IdentityFailure(409, "IDENTITY_STATE_CONFLICT", "当前身份映射已经停用")
            return current.model_copy(
                update={
                    "status": IdentityLifecycle.Superseded,
                    "superseded_by": command.replacement_mapping_ref,
                }
            )

        return self._apply(
            context,
            scope,
            "identity-mappings",
            resource_id,
            identity,
            action="identity_mapping.correct",
            operation="identity_mapping.correct",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def delegate(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: ServiceDelegationInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.status is not IdentityLifecycle.Active:
                raise IdentityFailure(409, "IDENTITY_STATE_CONFLICT", "服务身份当前不可委托")
            record = self.directory.store.read_principal_in_transaction(
                connection, context.environment_id, current.principal_id, restricted_locks=True
            )
            owner = None if record is None else record.service_ownership
            if (
                record is None
                or not record.enabled
                or record.principal.kind != Kind.SERVICE
                or record.principal.status != "Active"
                or record.authentication_version != current.authentication_version
                or owner is None
                or owner.organization_id != context.organization_id
                or owner.purpose != command.purpose
                or owner.purpose != current.definition.purpose
                or command.scope_ref != current.definition.scope_ref
                or owner.department_id != current.definition.department_id
                or owner.responsible_employee_id != current.definition.responsible_employee_id
                or owner.cost_center_id != current.definition.cost_center_id
                or owner.budget_scope_id != current.definition.budget_scope_id
                or owner.approval_ref != current.definition.approval_ref
                or owner.valid_from != current.definition.valid_from
                or owner.valid_until != current.definition.valid_until
                or not owner.valid_from <= checked_at < owner.valid_until
                or not (
                    owner.valid_from
                    <= command.valid_from
                    < command.valid_until
                    <= owner.valid_until
                )
            ):
                raise IdentityFailure(409, "SERVICE_IDENTITY_UNAVAILABLE", "服务主体当前不可用")
            initiator = self.directory.store.read_principal_in_transaction(
                connection, context.environment_id, command.initiator_id, restricted_locks=True
            )
            if initiator is None:
                raise IdentityFailure(403, "INITIATOR_DENIED", "原发起人当前身份无效")
            current_initiator = self.directory.store.read_identity_in_transaction(
                connection, initiator.issuer, initiator.subject, restricted_locks=True
            )
            if (
                current_initiator is None
                or not current_initiator.enabled
                or current_initiator.principal.principal_id != command.initiator_id
                or current_initiator.principal.kind != Kind.EMPLOYEE
                or current_initiator.principal.status != "Active"
                or not any(
                    membership.environment_id == context.environment_id
                    and membership.organization_id == context.organization_id
                    and membership.valid_from <= checked_at
                    and (membership.valid_until is None or checked_at < membership.valid_until)
                    and membership.valid_from <= command.valid_from
                    and (
                        membership.valid_until is None
                        or command.valid_until <= membership.valid_until
                    )
                    for membership in current_initiator.memberships
                )
                or not all(
                    any(
                        grant.environment_id == context.environment_id
                        and grant.organization_id == context.organization_id
                        and grant.resource_id == resource
                        and grant.action == action.root
                        and grant.purpose == command.purpose
                        and grant.revoked_at is None
                        and grant.valid_from <= command.valid_from
                        and command.valid_until <= grant.valid_until
                        for grant in current_initiator.grants
                    )
                    for resource in command.resource_ids
                    for action in command.actions
                )
            ):
                raise IdentityFailure(403, "INITIATOR_DENIED", "原发起人身份、任职或授权无效")
            delegation = ServiceDelegation(
                delegation_id=uuid4(),
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                executor_id=current.principal_id,
                initiator_id=command.initiator_id,
                initiator_issuer=current_initiator.issuer,
                initiator_subject=current_initiator.subject,
                initiator_authentication_version=current_initiator.authentication_version,
                executor_authentication_version=record.authentication_version,
                department_id=current.definition.department_id,
                responsible_employee_id=current.definition.responsible_employee_id,
                cost_center_id=current.definition.cost_center_id,
                budget_scope_id=current.definition.budget_scope_id,
                resource_ids=tuple(command.resource_ids),
                actions=tuple(item.root for item in command.actions),
                purpose=command.purpose,
                valid_from=command.valid_from,
                valid_until=command.valid_until,
                revoked_at=None,
                approval_ref=command.approval_ref,
            )
            self.directory.store.put_identity_in_transaction(
                connection,
                record.model_copy(
                    update={
                        "delegations": (*record.delegations, delegation),
                        "policy_version": str(int(record.policy_version) + 1),
                    }
                ),
            )
            view = ServiceDelegationView(
                delegation_id=delegation.delegation_id,
                environment_id=delegation.environment_id,
                organization_id=delegation.organization_id,
                executor_id=delegation.executor_id,
                initiator_id=delegation.initiator_id,
                initiator_authentication_version=delegation.initiator_authentication_version,
                executor_authentication_version=delegation.executor_authentication_version,
                definition=command,
                granted_by=context.executor_id,
                granted_at=checked_at,
                revoked_at=None,
            )
            return current.model_copy(update={"delegations": [*current.delegations, view]})

        return self._apply(
            context,
            scope,
            "service-identities",
            resource_id,
            identity,
            action="service_identity.delegate",
            operation="service_identity.delegate",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def rotate(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: CredentialRotationInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.state is State2.Revoked:
                raise IdentityFailure(409, "CREDENTIAL_STATE_CONFLICT", "当前凭据引用已经撤销")
            if any(version.version_id == command.target_version_id for version in current.versions):
                raise IdentityFailure(409, "CREDENTIAL_VERSION_CONFLICT", "目标凭据版本已经登记")
            if current.current_version_id != command.current_version_id:
                raise IdentityFailure(409, "CREDENTIAL_VERSION_CONFLICT", "当前凭据版本已经变化")
            versions = [
                version.model_copy(
                    update={
                        "state": State1.Retired,
                        "revoked_at": checked_at,
                    }
                )
                if version.state is State1.Active
                else version
                for version in current.versions
            ]
            versions.append(
                CredentialVersionView(
                    version_id=command.target_version_id,
                    state=State1.Pending,
                    valid_from=checked_at,
                    valid_until=current.definition.valid_until,
                    revoked_at=None,
                    verification_ref=command.verification_task_ref,
                    rotation_ref=event_id,
                )
            )
            return current.model_copy(
                update={
                    "state": State2.RotationPending,
                    "pending_version_id": command.target_version_id,
                    "last_rotated_at": checked_at,
                    "recovery_condition_ref": command.recovery_condition_ref,
                    "versions": versions,
                }
            )

        return self._apply(
            context,
            scope,
            "credential-references",
            resource_id,
            identity,
            action="credential_reference.rotate",
            operation="credential_reference.rotate",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def verify_credential(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: CredentialVerificationInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.state is State2.Revoked:
                raise IdentityFailure(409, "CREDENTIAL_STATE_CONFLICT", "当前凭据引用已经撤销")
            if not any(
                version.version_id == command.target_version_id for version in current.versions
            ):
                raise IdentityFailure(404, "CREDENTIAL_VERSION_UNAVAILABLE", "当前凭据版本不存在")
            versions = [
                version.model_copy(
                    update={
                        "state": State1.Active,
                        "verification_ref": command.verification_task_ref,
                    }
                )
                if version.version_id == command.target_version_id
                else version
                for version in current.versions
            ]
            return current.model_copy(
                update={
                    "state": State2.Active,
                    "current_version_id": command.target_version_id,
                    "pending_version_id": None,
                    "verification_ref": command.verification_task_ref,
                    "consumer_set_snapshot_ref": command.consumer_set_snapshot_ref,
                    "versions": versions,
                }
            )

        return self._apply(
            context,
            scope,
            "credential-references",
            resource_id,
            identity,
            action="credential_reference.verify",
            operation="credential_reference.verify",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def recover(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: CredentialRotationInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.state is State2.Revoked:
                raise IdentityFailure(409, "CREDENTIAL_STATE_CONFLICT", "当前凭据引用已经撤销")
            if not any(
                version.version_id == command.target_version_id for version in current.versions
            ):
                raise IdentityFailure(404, "CREDENTIAL_VERSION_UNAVAILABLE", "当前凭据版本不存在")
            versions = [
                version.model_copy(
                    update={
                        "state": State1.Active,
                        "revoked_at": None,
                        "verification_ref": command.verification_task_ref,
                    }
                )
                if version.version_id == command.target_version_id
                else version
                for version in current.versions
            ]
            return current.model_copy(
                update={
                    "state": State2.Active,
                    "current_version_id": command.target_version_id,
                    "pending_version_id": None,
                    "verification_ref": command.verification_task_ref,
                    "recovery_condition_ref": command.recovery_condition_ref,
                    "last_rotated_at": checked_at,
                    "versions": versions,
                }
            )

        return self._apply(
            context,
            scope,
            "credential-references",
            resource_id,
            identity,
            action="credential_reference.recover",
            operation="credential_reference.recover",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def revoke_credential(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        command: IdentityStateInput,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> BaseModel:
        def mutate(
            connection: Connection, current: Any, checked_at: datetime, event_id: UUID
        ) -> Any:
            if current.state is State2.Revoked:
                raise IdentityFailure(409, "CREDENTIAL_STATE_CONFLICT", "当前凭据引用已经撤销")
            versions = [
                version.model_copy(update={"state": State1.Revoked, "revoked_at": checked_at})
                if version.state in (State1.Active, State1.Pending, State1.Verified)
                else version
                for version in current.versions
            ]
            consumers = [
                {
                    "consumer_ref": str(consumer),
                    "policy_version": context.policy_version,
                    "state": "Revoked",
                    "audit_event_id": None,
                }
                for consumer in sorted(current.definition.consumer_ids, key=str)
            ]
            encoded = dumps(consumers, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            snapshot_id = uuid4()
            connection.execute(
                insert(self.snapshots).values(
                    snapshot_id=snapshot_id,
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    grant_id=resource_id,
                    policy_version=int(context.policy_version),
                    digest=sha256(encoded.encode()).hexdigest(),
                    consumers=consumers,
                    consumer_count=len(consumers),
                    created_by=context.executor_id,
                    created_at=checked_at,
                )
            )
            return current.model_copy(
                update={
                    "state": State2.Revoked,
                    "current_version_id": None,
                    "pending_version_id": None,
                    "consumer_set_snapshot_ref": snapshot_id,
                    "versions": versions,
                }
            )

        return self._apply(
            context,
            scope,
            "credential-references",
            resource_id,
            identity,
            action="credential_reference.revoke",
            operation="credential_reference.revoke",
            key=key,
            expected_version=expected_version,
            payload=command,
            mutate=mutate,
        )

    def history(
        self,
        context: TrustedExecutionContext,
        kind: str,
        resource_id: UUID,
        identity: AuthenticatedIdentity,
        limit: int,
    ) -> AuditPage:
        permission = HISTORY_PREFIX[kind] + ".history"
        reference = OBJECT_REF.format(kind=kind, resource_id=resource_id)
        with self.directory.store.transaction() as connection:
            self.directory.require_current(
                connection,
                context,
                resource_id,
                permission,
                authenticated_identity=identity,
            )
            connection.execute(
                text("SELECT set_config('senly.organization_id', :scope, true)"),
                {"scope": str(context.organization_id)},
            )
            rows = (
                connection.execute(
                    select(self.audit_event)
                    .where(
                        self.audit_event.c.environment_id == context.environment_id,
                        self.audit_event.c.organization_id == context.organization_id,
                        self.audit_event.c.object_ref == reference,
                    )
                    .order_by(self.audit_event.c.sequence.desc())
                    .limit(limit)
                )
                .mappings()
                .all()
            )
        items = [_audit_view(row) for row in rows]
        return AuditPage(items=items, next_cursor=None, as_of=datetime.now(UTC))


def _audit_view(row: RowMapping) -> AuditEventView:
    document = dict(row)
    for name in ("version", "sequence", "object_version"):
        document[name] = str(document[name])
    document.pop("request_hash", None)
    document.pop("object_hash", None)
    return AuditEventView.model_validate(document)


def install_management(
    application: FastAPI,
    service: ManagedResourceService,
    collection_authority: CollectionAuthority,
    current_scope: CurrentScope,
    authorize: Authorize,
) -> None:
    router = APIRouter(prefix="/api/v1")
    manager = service

    def identity_for(
        request: Request,
        context: TrustedExecutionContext,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> AuthenticatedIdentity:
        identity = manager.directory.authority.authenticate(request, credentials)
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与授权主体不一致")
        return identity

    singular = {
        "organizations": "Organization",
        "identity-mappings": "IdentityMapping",
        "authorization-roles": "AuthorizationRole",
        "service-identities": "ServiceIdentity",
        "workspaces": "Workspace",
        "credential-references": "CredentialReference",
        "resource-authorizations": "ResourceAuthorization",
    }

    def register_create(kind: str, model: type[BaseModel], permission: str) -> None:
        operation = "create" + singular[kind]
        response_model = VIEW_MODELS[kind]

        def create(
            request: Request,
            response: Response,
            definition: model,  # type: ignore[valid-type]
            key: Annotated[
                str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
            ],
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            _session: Annotated[str | None, Depends(session_cookie)],
        ) -> BaseModel:
            context = collection_authority(request, permission)
            identity = identity_for(request, context, credentials)
            result = manager.create(
                context,
                current_scope(request),
                kind,
                cast(BaseModel, definition),
                key,
                identity,
            )
            response.headers["ETag"] = '"' + result.model_dump()["version"] + '"'
            return result

        create.__name__ = operation
        router.add_api_route(
            "/" + kind,
            create,  # pyright: ignore[reportUnknownArgumentType]
            methods=["POST"],
            response_model=response_model,
            status_code=201,
            operation_id=operation,
            name=operation,
            openapi_extra={
                "x-permission": permission,
                "x-csrf-required-for-session": True,
                "x-required-readback": "get" + singular[kind],
            },
            responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 409, 422, 503)},
        )

    def register_update(kind: str, model: type[BaseModel], permission: str) -> None:
        operation = "update" + singular[kind]
        response_model = VIEW_MODELS[kind]

        def update(
            request: Request,
            response: Response,
            resource_id: UUID,
            definition: model,  # type: ignore[valid-type]
            key: Annotated[
                str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
            ],
            if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            _session: Annotated[str | None, Depends(session_cookie)],
        ) -> BaseModel:
            context = authorize(request, resource_id, permission)
            identity = identity_for(request, context, credentials)
            result = manager.update(
                context,
                current_scope(request),
                kind,
                resource_id,
                cast(BaseModel, definition),
                if_match[1:-1],
                key,
                identity,
            )
            response.headers["ETag"] = '"' + result.model_dump()["version"] + '"'
            return result

        update.__name__ = operation
        router.add_api_route(
            "/" + kind + "/{resource_id}",
            update,  # pyright: ignore[reportUnknownArgumentType]
            methods=["PATCH"],
            response_model=response_model,
            operation_id=operation,
            name=operation,
            openapi_extra={
                "x-permission": permission,
                "x-csrf-required-for-session": True,
                "x-required-readback": "get" + singular[kind],
            },
            responses={
                code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)
            },
        )

    def register_command(
        kind: str,
        name: str,
        model: type[BaseModel],
        permission: str,
        handler: CommandHandler,
        status_code: int,
    ) -> None:
        prefix, action = permission.split(".")
        operation = action + "".join(part.title() for part in prefix.split("_"))

        def command(
            request: Request,
            response: Response,
            resource_id: UUID,
            body: model,  # type: ignore[valid-type]
            key: Annotated[
                str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
            ],
            if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            _session: Annotated[str | None, Depends(session_cookie)],
        ) -> BaseModel:
            context = authorize(request, resource_id, permission)
            identity = identity_for(request, context, credentials)
            payload = cast(BaseModel, body)
            expected = payload.model_dump().get("expected_version")
            if expected is not None and expected != if_match[1:-1]:
                raise IdentityFailure(
                    409, "IDENTITY_RESOURCE_STALE", "请求版本与当前对象版本不一致"
                )
            result = handler(
                context,
                current_scope(request),
                resource_id,
                payload,
                if_match[1:-1],
                key,
                identity,
            )
            response.headers["ETag"] = '"' + result.model_dump()["version"] + '"'
            return result

        command.__name__ = operation
        router.add_api_route(
            "/" + kind + "/{resource_id}/" + name,
            command,  # pyright: ignore[reportUnknownArgumentType]
            methods=["POST"],
            response_model=VIEW_MODELS[kind],
            status_code=status_code,
            operation_id=operation,
            name=operation,
            openapi_extra={
                "x-permission": permission,
                "x-csrf-required-for-session": True,
                "x-required-readback": "get",
            },
            responses={
                code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)
            },
        )

    register_create("identity-mappings", IdentityMappingDefinition, "identity_mapping.create")
    register_update("identity-mappings", IdentityMappingPatchInput, "identity_mapping.update")
    register_create("authorization-roles", AuthorizationRoleDefinition, "authorization_role.create")
    register_update("authorization-roles", AuthorizationRoleDefinition, "authorization_role.update")
    register_create("service-identities", ServiceIdentityDefinition, "service_identity.create")
    register_update("service-identities", ServiceIdentityDefinition, "service_identity.update")
    register_create("workspaces", WorkspaceDefinition, "workspace.create")
    register_update("workspaces", WorkspaceDefinition, "workspace.update")
    register_create(
        "credential-references",
        CredentialReferenceDefinition,
        "credential_reference.create",
    )
    register_update(
        "credential-references",
        CredentialReferenceDefinition,
        "credential_reference.update",
    )

    def state_handler(kind: str, command_name: str, status: IdentityLifecycle) -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.state(
                context,
                scope,
                kind,
                resource_id,
                cast(IdentityStateInput, body),
                expected,
                key,
                identity,
                command_name=command_name,
                status=status,
            )

        return handler

    def verify_handler(kind: str) -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.verify(
                context,
                scope,
                kind,
                resource_id,
                cast(IdentityVerifyInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def correct_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.correct_mapping(
                context,
                scope,
                resource_id,
                cast(IdentityCorrectionInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def approve_role_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.approve_role(
                context,
                scope,
                resource_id,
                cast(IdentityStateInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def delegate_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.delegate(
                context,
                scope,
                resource_id,
                cast(ServiceDelegationInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def rotate_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.rotate(
                context,
                scope,
                resource_id,
                cast(CredentialRotationInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def verify_credential_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.verify_credential(
                context,
                scope,
                resource_id,
                cast(CredentialVerificationInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def recover_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.recover(
                context,
                scope,
                resource_id,
                cast(CredentialRotationInput, body),
                expected,
                key,
                identity,
            )

        return handler

    def revoke_credential_handler() -> CommandHandler:
        def handler(
            context: TrustedExecutionContext,
            scope: SessionScope,
            resource_id: UUID,
            body: BaseModel,
            expected: str,
            key: str,
            identity: AuthenticatedIdentity,
        ) -> BaseModel:
            return manager.revoke_credential(
                context,
                scope,
                resource_id,
                cast(IdentityStateInput, body),
                expected,
                key,
                identity,
            )

        return handler

    register_command(
        "organizations",
        "disable",
        IdentityStateInput,
        "organization.disable",
        state_handler("organizations", "disable", IdentityLifecycle.Disabled),
        200,
    )
    register_command(
        "organizations",
        "verify",
        IdentityVerifyInput,
        "organization.verify",
        verify_handler("organizations"),
        202,
    )
    register_command(
        "identity-mappings",
        "verify",
        IdentityVerifyInput,
        "identity_mapping.verify",
        verify_handler("identity-mappings"),
        202,
    )
    register_command(
        "identity-mappings",
        "correct",
        IdentityCorrectionInput,
        "identity_mapping.correct",
        correct_handler(),
        200,
    )
    register_command(
        "identity-mappings",
        "disable",
        IdentityStateInput,
        "identity_mapping.disable",
        state_handler("identity-mappings", "disable", IdentityLifecycle.Disabled),
        200,
    )
    register_command(
        "authorization-roles",
        "approve",
        IdentityStateInput,
        "authorization_role.approve",
        approve_role_handler(),
        200,
    )
    register_command(
        "authorization-roles",
        "disable",
        IdentityStateInput,
        "authorization_role.disable",
        state_handler("authorization-roles", "disable", IdentityLifecycle.Disabled),
        200,
    )
    register_command(
        "service-identities",
        "verify",
        IdentityVerifyInput,
        "service_identity.verify",
        verify_handler("service-identities"),
        202,
    )
    register_command(
        "service-identities",
        "delegate",
        ServiceDelegationInput,
        "service_identity.delegate",
        delegate_handler(),
        200,
    )
    register_command(
        "service-identities",
        "revoke",
        IdentityStateInput,
        "service_identity.revoke",
        state_handler("service-identities", "revoke", IdentityLifecycle.Revoked),
        200,
    )
    register_command(
        "workspaces",
        "verify",
        IdentityVerifyInput,
        "workspace.verify",
        verify_handler("workspaces"),
        202,
    )
    register_command(
        "workspaces",
        "disable",
        IdentityStateInput,
        "workspace.disable",
        state_handler("workspaces", "disable", IdentityLifecycle.Disabled),
        200,
    )
    register_command(
        "credential-references",
        "rotate",
        CredentialRotationInput,
        "credential_reference.rotate",
        rotate_handler(),
        202,
    )
    register_command(
        "credential-references",
        "verify",
        CredentialVerificationInput,
        "credential_reference.verify",
        verify_credential_handler(),
        202,
    )
    register_command(
        "credential-references",
        "recover",
        CredentialRotationInput,
        "credential_reference.recover",
        recover_handler(),
        200,
    )
    register_command(
        "credential-references",
        "revoke",
        IdentityStateInput,
        "credential_reference.revoke",
        revoke_credential_handler(),
        200,
    )

    def register_history(kind: str) -> None:
        read_permission = HISTORY_PREFIX[kind] + ".history"
        operation = "list" + singular[kind] + "History"

        def history(
            request: Request,
            resource_id: UUID,
            credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            limit: Annotated[int, Query(ge=1, le=100)] = 50,
        ) -> AuditPage:
            context = authorize(request, resource_id, read_permission)
            identity = manager.directory.authority.authenticate(request, credentials)
            if identity.principal_id != context.executor_id:
                raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与授权主体不一致")
            return manager.history(context, kind, resource_id, identity, limit)

        history.__name__ = operation
        router.add_api_route(
            "/" + kind + "/{resource_id}/history",
            history,
            methods=["GET"],
            response_model=AuditPage,
            operation_id=operation,
            name=operation,
            openapi_extra={"x-permission": read_permission},
            responses={
                code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)
            },
        )

    for kind in HISTORY_PREFIX:
        register_history(kind)

    application.include_router(router)
