from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Literal, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import MetaData, Table, insert, select, text, update
from sqlalchemy.engine import Connection

from senly.contracts.core_models import SessionScope
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.identity_models import (
    IdentityLifecycle,
    OrganizationDefinition,
    OrganizationView,
)
from senly.contracts.models import ErrorEnvelope, RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.application import bearer, session_cookie
from senly.identity.directory import Authorize, CollectionAuthority, CurrentScope, IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import AuthenticatedIdentity, TrustedExecutionContext

if TYPE_CHECKING:
    from senly.identity.management import VerificationSource


class RetentionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    organization_id: UUID
    retention_policy_id: UUID
    source_ref: str
    valid_from: AwareDatetime
    valid_until: AwareDatetime


class RetentionPolicySource(Protocol):
    @property
    def mode(self) -> Literal["SIMULATED", "PRODUCTION"]: ...

    def current(self, context: TrustedExecutionContext) -> RetentionPolicy: ...


class SimulatedRetentionPolicySource:
    mode: Literal["SIMULATED"] = "SIMULATED"

    def __init__(self, policies: tuple[RetentionPolicy, ...]) -> None:
        self.policies = {
            (policy.environment_id, policy.organization_id): policy.model_copy(deep=True)
            for policy in policies
        }
        if len(self.policies) != len(policies):
            raise ValueError("审计保留政策的范围重复")

    def current(self, context: TrustedExecutionContext) -> RetentionPolicy:
        policy = self.policies.get((context.environment_id, context.organization_id))
        if policy is None:
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前范围缺少审计保留政策")
        return policy.model_copy(deep=True)


class OrganizationService:
    def __init__(
        self,
        directory: IdentityDirectory,
        audit: AuditStore,
        policies: RetentionPolicySource,
    ) -> None:
        if policies.mode != directory.authority.settings.mode:
            raise ValueError("审计政策来源与当前环境模式不符")
        self.directory = directory
        self.audit = audit
        self.policies = policies
        self.command = Table(
            "management_command", MetaData(schema="identity"), autoload_with=directory.store.engine
        )

    def _recheck_after_lock(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        scope: SessionScope,
        identity: AuthenticatedIdentity,
        resource_id: UUID,
        action: str,
        policy: RetentionPolicy,
    ) -> datetime:
        self.directory.require_current(
            connection, context, resource_id, action, authenticated_identity=identity
        )
        checked_at = datetime.now(UTC)
        if not scope.selected_at <= checked_at < scope.expires_at:
            raise IdentityFailure(409, "SESSION_SCOPE_CHANGED", "当前会话范围已经变化")
        if not policy.valid_from <= checked_at < policy.valid_until:
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return checked_at

    def update_pending(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        resource_id: UUID,
        definition: OrganizationDefinition,
        expected_version: str,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> OrganizationView:
        session_digest = identity.session_digest
        now = datetime.now(UTC)
        if (
            scope.environment_id != context.environment_id
            or scope.organization_id != context.organization_id
            or scope.policy_version != context.policy_version
            or scope.purpose != context.purpose
            or not scope.selected_at <= now < scope.expires_at
        ):
            raise IdentityFailure(403, "ORGANIZATION_SCOPE_DENIED", "组织更新超出当前会话范围")
        policy = self.policies.current(context)
        resource = self.directory.resources["organizations"]
        if resource.patch_schema is None:
            raise ValueError("组织资源缺少更新输入Schema")
        self.directory.schemas.validate_reference(
            resource.patch_schema, definition.model_dump(mode="json")
        )
        operation = "updateOrganization"
        digest = parameter_digest(
            {
                "resource_id": str(resource_id),
                "definition": definition.model_dump(mode="json"),
                "expected_version": expected_version,
                "session_scope": scope.model_dump(mode="json"),
                "session_digest": session_digest,
            }
        )
        with self.directory.store.transaction() as connection:
            self.directory.require_current(
                connection,
                context,
                resource_id,
                "organization.update",
                authenticated_identity=identity,
            )
            session = None
            saved_scope = None
            if session_digest is not None:
                session = (
                    connection.execute(
                        select(self.directory.store.session)
                        .where(
                            self.directory.store.session.c.environment_id == context.environment_id,
                            self.directory.store.session.c.session_digest == session_digest,
                            self.directory.store.session.c.principal_id == context.executor_id,
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .one_or_none()
                )
                scope_row = (
                    connection.execute(
                        select(self.directory.store.scope)
                        .where(
                            self.directory.store.scope.c.environment_id == context.environment_id,
                            self.directory.store.scope.c.session_digest == session_digest,
                            self.directory.store.scope.c.principal_id == context.executor_id,
                        )
                        .with_for_update(read=True)
                    )
                    .mappings()
                    .one_or_none()
                )
                if session is None or scope_row is None:
                    raise IdentityFailure(401, "SESSION_REVOKED", "当前会话或范围已经失效")
                saved_scope = SessionScope.model_validate(
                    {
                        **{name: scope_row[name] for name in SessionScope.model_fields},
                        "scope_version": str(scope_row["scope_version"]),
                        "policy_version": str(scope_row["policy_version"]),
                    }
                )
            lock_key = parameter_digest(
                {
                    "environment_id": str(context.environment_id),
                    "organization_id": str(context.organization_id),
                    "principal_id": str(context.executor_id),
                    "operation": operation,
                    "key": key,
                }
            )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": lock_key}
            )
            checked_at = datetime.now(UTC)
            if checked_at >= scope.expires_at or (
                session_digest is not None
                and (
                    session is None
                    or saved_scope != scope
                    or session["revoked_at"] is not None
                    or checked_at >= session["expires_at"]
                )
            ):
                raise IdentityFailure(
                    409,
                    "SESSION_SCOPE_CHANGED",
                    "当前会话范围已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            if (
                policy.environment_id != context.environment_id
                or policy.organization_id != context.organization_id
                or not policy.source_ref.strip()
                or not policy.valid_from <= checked_at < policy.valid_until
            ):
                raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
            self.directory.lock_directory_exclusive(connection, context, "organizations")
            checked_at = self._recheck_after_lock(
                connection, context, scope, identity, resource_id, "organization.update", policy
            )
            prior = (
                connection.execute(
                    select(self.command).where(
                        self.command.c.environment_id == context.environment_id,
                        self.command.c.organization_id == context.organization_id,
                        self.command.c.principal_id == context.executor_id,
                        self.command.c.operation_id == operation,
                        self.command.c.client_key == key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if prior["request_hash"] != digest:
                    raise IdentityFailure(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "原请求标识对应不同内容",
                        RecoveryAction.READ_CURRENT,
                    )
                payload = connection.execute(
                    select(self.directory.revision.c.payload).where(
                        self.directory.revision.c.environment_id == context.environment_id,
                        self.directory.revision.c.organization_id == context.organization_id,
                        self.directory.revision.c.resource_id == prior["resource_id"],
                        self.directory.revision.c.version == prior["result_version"],
                    )
                ).scalar_one()
                return OrganizationView.model_validate(payload)
            row = (
                connection.execute(
                    select(self.directory.resource)
                    .where(
                        self.directory.resource.c.environment_id == context.environment_id,
                        self.directory.resource.c.organization_id == context.organization_id,
                        self.directory.resource.c.resource_id == resource_id,
                        self.directory.resource.c.resource_kind == "organizations",
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise IdentityFailure(
                    404, "IDENTITY_RESOURCE_UNAVAILABLE", "当前范围没有对应管理对象"
                )
            current = OrganizationView.model_validate(row["payload"])
            if current.version != expected_version:
                raise IdentityFailure(
                    409,
                    "ORGANIZATION_VERSION_CONFLICT",
                    "当前组织版本已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            if current.status != IdentityLifecycle.Pending:
                raise IdentityFailure(
                    409,
                    "ORGANIZATION_STATE_CONFLICT",
                    "当前组织状态不允许更新",
                    RecoveryAction.READ_CURRENT,
                )
            owner = connection.execute(
                select(self.directory.store.principal.c.enabled)
                .where(
                    self.directory.store.principal.c.environment_id == context.environment_id,
                    self.directory.store.principal.c.principal_id == definition.owner_id,
                )
                .with_for_update(read=True)
            ).scalar_one_or_none()
            if owner is not True:
                raise IdentityFailure(
                    403, "ORGANIZATION_OWNER_UNAVAILABLE", "组织负责人当前身份无效"
                )
            view = current.model_copy(
                update={
                    "version": str(int(current.version) + 1),
                    "definition": definition,
                    "verification_ref": None,
                    "updated_at": checked_at,
                }
            )
            payload = view.model_dump(mode="json")
            self.directory.schemas.validate_reference(resource.view_schema, payload)
            connection.execute(
                update(self.directory.resource)
                .where(
                    self.directory.resource.c.environment_id == context.environment_id,
                    self.directory.resource.c.organization_id == context.organization_id,
                    self.directory.resource.c.resource_id == resource_id,
                    self.directory.resource.c.version == int(expected_version),
                )
                .values(version=int(view.version), payload=payload, updated_at=checked_at)
            )
            connection.execute(
                insert(self.directory.revision).values(
                    environment_id=view.environment_id,
                    organization_id=view.organization_id,
                    resource_id=view.resource_id,
                    version=int(view.version),
                    payload=payload,
                    actor_id=context.executor_id,
                    operation_id=operation,
                    request_hash=digest,
                    created_at=checked_at,
                )
            )
            connection.execute(
                insert(self.command).values(
                    environment_id=view.environment_id,
                    organization_id=view.organization_id,
                    principal_id=context.executor_id,
                    operation_id=operation,
                    client_key=key,
                    request_hash=digest,
                    resource_id=view.resource_id,
                    result_version=int(view.version),
                    created_at=checked_at,
                )
            )
            event_id = uuid4()
            self.audit.append(
                connection,
                context,
                AuditEventDraft(
                    event_id=event_id,
                    resource_id=event_id,
                    event_type=operation,
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=checked_at,
                    object_ref="urn:senly:identity:organizations:" + str(view.resource_id),
                    object_version=view.version,
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=policy.source_ref)],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )
            return view

    def create(
        self,
        context: TrustedExecutionContext,
        scope: SessionScope,
        definition: OrganizationDefinition,
        key: str,
        identity: AuthenticatedIdentity,
    ) -> OrganizationView:
        session_digest = identity.session_digest
        now = datetime.now(UTC)
        if (
            scope.environment_id != context.environment_id
            or scope.organization_id != context.organization_id
            or scope.policy_version != context.policy_version
            or scope.purpose != context.purpose
            or not scope.selected_at <= now < scope.expires_at
        ):
            raise IdentityFailure(403, "ORGANIZATION_SCOPE_DENIED", "组织创建超出当前会话范围")
        policy = self.policies.current(context)
        digest = parameter_digest(
            {
                "definition": definition.model_dump(mode="json"),
                "session_scope": scope.model_dump(mode="json"),
                "session_digest": session_digest,
            }
        )
        operation = "createOrganization"
        resource = self.directory.resources["organizations"]
        if resource.create_schema is None:
            raise ValueError("组织资源缺少创建输入Schema")
        self.directory.schemas.validate_reference(
            resource.create_schema, definition.model_dump(mode="json")
        )
        with self.directory.store.transaction() as connection:
            self.directory.require_current(
                connection,
                context,
                context.organization_id,
                "organization.create",
                authenticated_identity=identity,
            )
            session = None
            saved_scope = None
            if session_digest is not None:
                session = (
                    connection.execute(
                        select(self.directory.store.session)
                        .where(
                            self.directory.store.session.c.environment_id == context.environment_id,
                            self.directory.store.session.c.session_digest == session_digest,
                            self.directory.store.session.c.principal_id == context.executor_id,
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .one_or_none()
                )
                scope_row = (
                    connection.execute(
                        select(self.directory.store.scope)
                        .where(
                            self.directory.store.scope.c.environment_id == context.environment_id,
                            self.directory.store.scope.c.session_digest == session_digest,
                            self.directory.store.scope.c.principal_id == context.executor_id,
                        )
                        .with_for_update(read=True)
                    )
                    .mappings()
                    .one_or_none()
                )
                if session is None or scope_row is None:
                    raise IdentityFailure(401, "SESSION_REVOKED", "当前会话或范围已经失效")
                saved_scope = SessionScope.model_validate(
                    {
                        **{name: scope_row[name] for name in SessionScope.model_fields},
                        "scope_version": str(scope_row["scope_version"]),
                        "policy_version": str(scope_row["policy_version"]),
                    }
                )
            lock_key = parameter_digest(
                {
                    "environment_id": str(context.environment_id),
                    "organization_id": str(context.organization_id),
                    "principal_id": str(context.executor_id),
                    "operation": operation,
                    "key": key,
                }
            )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": lock_key}
            )
            checked_at = datetime.now(UTC)
            if checked_at >= scope.expires_at or (
                session_digest is not None
                and (
                    session is None
                    or saved_scope != scope
                    or session["revoked_at"] is not None
                    or checked_at >= session["expires_at"]
                )
            ):
                raise IdentityFailure(
                    409,
                    "SESSION_SCOPE_CHANGED",
                    "当前会话范围已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            if (
                policy.environment_id != context.environment_id
                or policy.organization_id != context.organization_id
                or not policy.source_ref.strip()
                or not policy.valid_from <= checked_at < policy.valid_until
            ):
                raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
            self.directory.lock_directory_exclusive(connection, context, "organizations")
            checked_at = self._recheck_after_lock(
                connection,
                context,
                scope,
                identity,
                context.organization_id,
                "organization.create",
                policy,
            )
            prior = (
                connection.execute(
                    select(self.command).where(
                        self.command.c.environment_id == context.environment_id,
                        self.command.c.organization_id == context.organization_id,
                        self.command.c.principal_id == context.executor_id,
                        self.command.c.operation_id == operation,
                        self.command.c.client_key == key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if prior["request_hash"] != digest:
                    raise IdentityFailure(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "原请求标识对应不同内容",
                        RecoveryAction.READ_CURRENT,
                    )
                payload = connection.execute(
                    select(self.directory.revision.c.payload).where(
                        self.directory.revision.c.environment_id == context.environment_id,
                        self.directory.revision.c.organization_id == context.organization_id,
                        self.directory.revision.c.resource_id == prior["resource_id"],
                        self.directory.revision.c.version == prior["result_version"],
                    )
                ).scalar_one()
                return OrganizationView.model_validate(payload)
            owner = connection.execute(
                select(self.directory.store.principal.c.enabled)
                .where(
                    self.directory.store.principal.c.environment_id == context.environment_id,
                    self.directory.store.principal.c.principal_id == definition.owner_id,
                )
                .with_for_update(read=True)
            ).scalar_one_or_none()
            if owner is not True:
                raise IdentityFailure(
                    403, "ORGANIZATION_OWNER_UNAVAILABLE", "组织负责人当前身份无效"
                )
            view = OrganizationView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=uuid4(),
                version="1",
                created_by=context.executor_id,
                created_at=checked_at,
                updated_at=checked_at,
                definition=definition,
                status=IdentityLifecycle.Pending,
                verification_ref=None,
            )
            payload = view.model_dump(mode="json")
            self.directory.schemas.validate_reference(resource.view_schema, payload)
            connection.execute(
                insert(self.directory.resource).values(
                    environment_id=view.environment_id,
                    organization_id=view.organization_id,
                    resource_id=view.resource_id,
                    resource_kind="organizations",
                    version=1,
                    payload=payload,
                    created_by=view.created_by,
                    created_at=view.created_at,
                    updated_at=view.updated_at,
                )
            )
            connection.execute(
                insert(self.directory.revision).values(
                    environment_id=view.environment_id,
                    organization_id=view.organization_id,
                    resource_id=view.resource_id,
                    version=1,
                    payload=payload,
                    actor_id=context.executor_id,
                    operation_id=operation,
                    request_hash=digest,
                    created_at=checked_at,
                )
            )
            connection.execute(
                insert(self.command).values(
                    environment_id=view.environment_id,
                    organization_id=view.organization_id,
                    principal_id=context.executor_id,
                    operation_id=operation,
                    client_key=key,
                    request_hash=digest,
                    resource_id=view.resource_id,
                    result_version=1,
                    created_at=checked_at,
                )
            )
            event_id = uuid4()
            self.audit.append(
                connection,
                context,
                AuditEventDraft(
                    event_id=event_id,
                    resource_id=event_id,
                    event_type=operation,
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=checked_at,
                    object_ref="urn:senly:identity:organizations:" + str(view.resource_id),
                    object_version=view.version,
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=policy.source_ref)],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )
            return view


def install_organizations(
    application: FastAPI,
    service: OrganizationService,
    collection_authority: CollectionAuthority,
    current_scope: CurrentScope,
    authorize: Authorize,
    *,
    verification: "VerificationSource | None" = None,
) -> None:
    router = APIRouter(prefix="/api/v1")

    @router.post(
        "/organizations",
        response_model=OrganizationView,
        status_code=201,
        operation_id="createOrganization",
        openapi_extra={
            "x-permission": "organization.create",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getOrganization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 409, 422, 503)},
    )
    def create(
        request: Request,
        response: Response,
        definition: OrganizationDefinition,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> OrganizationView:
        context = collection_authority(request, "organization.create")
        identity = service.directory.authority.authenticate(request, credentials)
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与授权主体不一致")
        result = service.create(context, current_scope(request), definition, key, identity)
        response.headers["ETag"] = '"' + result.version + '"'
        return result

    @router.patch(
        "/organizations/{resource_id}",
        response_model=OrganizationView,
        operation_id="updateOrganization",
        openapi_extra={
            "x-permission": "organization.update",
            "x-csrf-required-for-session": True,
            "x-required-readback": "getOrganization",
        },
        responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 503)},
    )
    def update_organization(
        request: Request,
        response: Response,
        resource_id: UUID,
        definition: OrganizationDefinition,
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern="\\S")
        ],
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')],
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        _session: Annotated[str | None, Depends(session_cookie)],
    ) -> OrganizationView:
        context = authorize(request, resource_id, "organization.update")
        identity = service.directory.authority.authenticate(request, credentials)
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与授权主体不一致")
        result = service.update_pending(
            context,
            current_scope(request),
            resource_id,
            definition,
            if_match[1:-1],
            key,
            identity,
        )
        response.headers["ETag"] = '"' + result.version + '"'
        return result

    application.include_router(router)

    from senly.identity.management import ManagedResourceService, install_management

    management = ManagedResourceService(
        service.directory, service.audit, service.policies, verification
    )
    install_management(
        application,
        management,
        collection_authority,
        current_scope,
        authorize,
    )
