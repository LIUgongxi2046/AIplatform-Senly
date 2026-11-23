from collections.abc import Callable
from datetime import UTC, datetime
from re import fullmatch
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from senly.assets.revisions import AssetService
from senly.contracts.core_models import Kind
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.identity_models import (
    AuthorizationResourceKind,
    AuthorizationRoleView,
    IdentityLifecycle,
    PermissionSetDefinition,
    ServiceIdentityView,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.authorization import require_current_authorization
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    IdentityRecord,
    ResourceGrant,
    TrustedExecutionContext,
)
from senly.identity.organizations import RetentionPolicySource


class SimulatedRoleGrants:
    def __init__(
        self,
        directory: IdentityDirectory,
        assets: AssetService,
        resource_reader: Callable[
            [Connection, TrustedExecutionContext, AuthorizationResourceKind, UUID], str
        ],
        audit: AuditStore,
        retention: RetentionPolicySource,
    ) -> None:
        if directory.authority.settings.mode != "SIMULATED" or retention.mode != "SIMULATED":
            raise ValueError("角色授权登记仅适用于SIMULATED环境")
        self.directory = directory
        self.assets = assets
        self.resource_reader = resource_reader
        self.audit = audit
        self.retention = retention

    def grant(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        role_id: UUID,
        recipient_id: UUID,
        resource_kind: AuthorizationResourceKind,
        resource_id: UUID,
        resource_revision: str,
        actions: tuple[str, ...],
        scope_ref: UUID,
        valid_from: datetime,
        valid_until: datetime,
    ) -> tuple[ResourceGrant, ...]:
        if not connection.in_transaction():
            raise ValueError("模拟角色授权需要调用方当前事务")
        expected = self.directory.store.engine.url
        for actual in (connection.engine.url, self.assets.engine.url):
            if (actual.drivername, actual.host, actual.port, actual.database, actual.query) != (
                expected.drivername,
                expected.host,
                expected.port,
                expected.database,
                expected.query,
            ):
                raise ValueError("模拟角色授权与资产需要同一数据库")
        if (
            identity.principal_id != context.executor_id
            or context.initiator_id != context.executor_id
            or not actions
            or len(set(actions)) != len(actions)
            or fullmatch(r"[1-9][0-9]*", resource_revision) is None
            or any(not action.strip() or len(action) > 64 for action in actions)
            or valid_from.tzinfo is None
            or valid_until.tzinfo is None
            or valid_from >= valid_until
        ):
            raise IdentityFailure(403, "SIMULATED_GRANT_DENIED", "角色授权主体或请求无效")
        store = self.directory.store
        authority = self.directory.authority
        require_current_authorization(
            connection,
            store,
            authority,
            context,
            context.resource_id,
            context.action,
            restricted_locks=True,
            authenticated_identity=identity,
        )

        def read_identity(issuer: str, subject: str) -> IdentityRecord | None:
            return store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            )

        actor = authority.validate_current(
            identity,
            read_identity,
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        now = datetime.now(UTC)
        if valid_until <= now:
            raise IdentityFailure(403, "SIMULATED_GRANT_DENIED", "角色授权期限已经失效")
        if (
            actor.principal.kind != Kind.EMPLOYEE
            or actor.principal.status != "Active"
            or not any(
                membership.environment_id == context.environment_id
                and membership.organization_id == context.organization_id
                and membership.valid_from <= now
                and (membership.valid_until is None or now < membership.valid_until)
                and membership.valid_from <= valid_from
                and (membership.valid_until is None or valid_until <= membership.valid_until)
                and role_id in (membership.role_ids or [])
                for membership in actor.memberships
            )
        ):
            raise IdentityFailure(403, "SIMULATED_ROLE_DENIED", "当前员工没有有效角色任职")

        def derive(target: UUID, action: str) -> TrustedExecutionContext:
            result = authority.authorize_record(
                actor,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=target,
                    action=action,
                    purpose=context.purpose,
                ),
                read_identity,
            )
            require_current_authorization(
                connection,
                store,
                authority,
                result,
                target,
                action,
                restricted_locks=True,
                authenticated_identity=identity,
            )
            return result

        connection.execute(
            text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "kind": "authorization-roles",
            },
        )
        derive(role_id, "authorization_role.read")
        managed = self.directory.resource
        payload = connection.scalar(
            select(managed.c.payload).where(
                managed.c.environment_id == context.environment_id,
                managed.c.organization_id == context.organization_id,
                managed.c.resource_kind == "authorization-roles",
                managed.c.resource_id == role_id,
            )
        )
        if payload is None:
            raise IdentityFailure(404, "SIMULATED_ROLE_UNAVAILABLE", "当前范围没有该授权角色")
        role = AuthorizationRoleView.model_validate(payload)
        if (
            role.status != IdentityLifecycle.Active
            or role.decision_ref is None
            or role.policy_version is None
            or role.definition.grantable_scope_ref != scope_ref
        ):
            raise IdentityFailure(403, "SIMULATED_ROLE_DENIED", "角色批准或范围无效")

        def asset_authority(
            current: Connection, asset_context: TrustedExecutionContext, target: UUID, action: str
        ) -> TrustedExecutionContext:
            if current is not connection or (
                asset_context.environment_id != context.environment_id
                or asset_context.organization_id != context.organization_id
                or asset_context.executor_id != context.executor_id
                or asset_context.initiator_id != context.initiator_id
                or asset_context.purpose != context.purpose
            ):
                raise IdentityFailure(403, "SIMULATED_GRANT_DENIED", "资产授权主体或范围无效")
            return derive(target, action)

        assets = AssetService(
            self.assets.engine,
            self.assets.schemas,
            asset_authority,
            kind_schemas=self.assets.kind_schemas,
        )
        permission = assets.read_published_in_transaction(
            connection,
            derive(role.definition.permission_set_ref, "asset_revision.read"),
            role.definition.permission_set_ref,
            "PERMISSION_SET",
        )
        definition = PermissionSetDefinition.model_validate(permission.content.content)
        if (
            definition.role_id != role_id
            or definition.owner_id != role.definition.owner_id
            or definition.grantable_scope_ref != scope_ref
            or not any(
                entry.resource_kind == resource_kind
                and entry.resource_id == resource_id
                and entry.resource_revision == resource_revision
                and entry.scope_ref == scope_ref
                and entry.purpose == context.purpose
                and entry.valid_from <= valid_from < valid_until <= entry.expires_at
                and set(actions) <= {action.root for action in entry.actions}
                for entry in definition.entries
            )
        ):
            raise IdentityFailure(403, "SIMULATED_GRANT_DENIED", "请求超出已发布角色权限")
        if (
            self.resource_reader(connection, context, resource_kind, resource_id)
            != resource_revision
        ):
            raise IdentityFailure(409, "SIMULATED_RESOURCE_CHANGED", "目标资源版本已经变化")
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            {"key": f"simulated-role-grant:{context.environment_id}:{recipient_id}"},
        )
        recipient = store.read_principal_in_transaction(
            connection, context.environment_id, recipient_id, restricted_locks=True
        )
        if recipient is None:
            raise IdentityFailure(403, "SIMULATED_RECIPIENT_DENIED", "接收主体不存在")
        recipient = read_identity(recipient.issuer, recipient.subject)
        if recipient is None or not recipient.enabled or recipient.principal.status != "Active":
            raise IdentityFailure(403, "SIMULATED_RECIPIENT_DENIED", "接收主体当前无效")
        if recipient.principal.kind == Kind.SERVICE:
            owner = recipient.service_ownership
            connection.execute(
                text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "kind": "service-identities",
                },
            )
            service_rows = (
                connection.execute(
                    select(managed.c.payload).where(
                        managed.c.environment_id == context.environment_id,
                        managed.c.organization_id == context.organization_id,
                        managed.c.resource_kind == "service-identities",
                        managed.c.payload["principal_id"].as_string() == str(recipient_id),
                    )
                )
                .scalars()
                .all()
            )
            if len(service_rows) != 1:
                raise IdentityFailure(403, "SIMULATED_RECIPIENT_DENIED", "服务身份来源无效")
            service = ServiceIdentityView.model_validate(service_rows[0])
            derive(service.resource_id, "service_identity.read")
            if (
                service.status != IdentityLifecycle.Active
                or service.principal_id != recipient_id
                or owner is None
                or owner.organization_id != context.organization_id
                or owner.responsible_employee_id != actor.principal.principal_id
                or owner.purpose != context.purpose
                or owner.department_id != service.definition.department_id
                or owner.responsible_employee_id != service.definition.responsible_employee_id
                or owner.cost_center_id != service.definition.cost_center_id
                or owner.budget_scope_id != service.definition.budget_scope_id
                or owner.approval_ref != service.definition.approval_ref
                or owner.valid_from != service.definition.valid_from
                or owner.valid_until != service.definition.valid_until
                or not owner.valid_from <= now < owner.valid_until
                or not owner.valid_from <= valid_from < valid_until <= owner.valid_until
            ):
                raise IdentityFailure(403, "SIMULATED_RECIPIENT_DENIED", "服务责任范围无效")
        elif (
            recipient.principal.kind != Kind.EMPLOYEE
            or recipient_id != actor.principal.principal_id
        ):
            raise IdentityFailure(403, "SIMULATED_RECIPIENT_DENIED", "员工接收主体与当前员工不一致")
        if datetime.now(UTC) >= valid_until:
            raise IdentityFailure(403, "SIMULATED_GRANT_DENIED", "角色授权期限已经失效")
        matches = tuple(
            grant
            for grant in recipient.grants
            if grant.environment_id == context.environment_id
            and grant.organization_id == context.organization_id
            and grant.resource_id == resource_id
            and grant.action in actions
            and grant.purpose == context.purpose
            and grant.valid_from == valid_from
            and grant.valid_until == valid_until
            and grant.revoked_at is None
            and grant.approval_ref == role.decision_ref
        )
        if matches:
            if len(matches) != len(actions) or {grant.action for grant in matches} != set(actions):
                raise IdentityFailure(409, "SIMULATED_GRANT_CONFLICT", "原角色授权记录不完整或重复")
            return matches
        grants = tuple(
            ResourceGrant(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=resource_id,
                action=action,
                purpose=context.purpose,
                grant_id=uuid4(),
                valid_from=valid_from,
                valid_until=valid_until,
                revoked_at=None,
                approval_ref=role.decision_ref,
            )
            for action in actions
        )
        checked_at = datetime.now(UTC)
        retention = self.retention.current(context)
        if (
            retention.environment_id != context.environment_id
            or retention.organization_id != context.organization_id
            or not retention.source_ref.strip()
            or not retention.valid_from <= checked_at < retention.valid_until
        ):
            raise IdentityFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        store.put_identity_in_transaction(
            connection,
            recipient.model_copy(
                update={
                    "grants": (*recipient.grants, *grants),
                    "policy_version": str(int(recipient.policy_version) + 1),
                }
            ),
        )
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=uuid4(),
                resource_id=recipient_id,
                event_type="identity.simulated_role_grant",
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=checked_at,
                object_ref=f"principal:{recipient_id}:role:{role_id}:resource:{resource_id}",
                object_version=str(int(recipient.policy_version) + 1),
                outcome=Outcome.Succeeded,
                evidence_refs=[
                    EvidenceRef(root=f"role-decision:{role.decision_ref}"),
                    EvidenceRef(root=f"asset-revision:{permission.revision.asset_revision_id}"),
                    EvidenceRef(root=f"asset-checksum:{permission.revision.checksum}"),
                ],
                retention_policy_id=retention.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )
        return grants
