from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from senly.assets.revisions import AssetService
from senly.contracts.capability_models import AccessGrantRequestInput
from senly.contracts.core_models import Kind
from senly.contracts.identity_models import (
    AuthorizationRoleView,
    IdentityLifecycle,
    PermissionSetDefinition,
)
from senly.identity.authorization import require_current_authorization
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    IdentityRecord,
    TrustedExecutionContext,
)
from senly.identity.separation import AssetSeparationPolicySource, SeparationPolicyVersion


class AccessGrantPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    role: AuthorizationRoleView
    permission_set_revision: UUID
    permission_set_version: str
    permission_set_digest: str
    separation: SeparationPolicyVersion


class AccessGrantPolicySource:
    def __init__(self, directory: IdentityDirectory, assets: AssetService) -> None:
        self.directory = directory
        self.assets = assets
        self.separation = AssetSeparationPolicySource(
            assets, directory.authority, directory.authority.settings.mode
        )

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        definition: AccessGrantRequestInput,
        requested_by: UUID,
    ) -> AccessGrantPolicy:
        if not connection.in_transaction():
            raise ValueError("访问授权政策需要调用方当前事务")
        self.separation.require_database(connection)
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与执行主体不一致")
        store = self.directory.store
        authority = self.directory.authority

        def read_identity(issuer: str, subject: str) -> IdentityRecord | None:
            return store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            )

        record = authority.validate_current(
            identity,
            read_identity,
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )

        def authorize_asset(
            current_connection: Connection,
            current_context: TrustedExecutionContext,
            target: UUID,
            action: str,
        ) -> TrustedExecutionContext:
            if (
                current_context.environment_id != context.environment_id
                or current_context.organization_id != context.organization_id
                or current_context.executor_id != context.executor_id
                or current_context.initiator_id != context.initiator_id
                or current_context.purpose != context.purpose
            ):
                raise IdentityFailure(403, "IDENTITY_CHANGED", "资产授权主体或范围已经变化")
            asset_context = authority.authorize_record(
                record,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=target,
                    action=action,
                    purpose=context.purpose,
                    delegation_id=context.delegation_id,
                ),
                read_identity,
            )
            require_current_authorization(
                current_connection,
                store,
                authority,
                asset_context,
                target,
                action,
                restricted_locks=True,
                authenticated_identity=identity,
            )
            return asset_context

        caller_assets = AssetService(
            self.assets.engine,
            self.assets.schemas,
            authorize_asset,
            kind_schemas=self.assets.kind_schemas,
        )
        original = store.read_principal_in_transaction(
            connection, context.environment_id, requested_by, restricted_locks=True
        )
        if original is None:
            raise IdentityFailure(403, "INITIATOR_DENIED", "原发起人当前身份无效")
        original = read_identity(original.issuer, original.subject)
        if (
            original is None
            or not original.enabled
            or original.principal.principal_id != requested_by
            or original.principal.kind != Kind.EMPLOYEE
            or original.principal.status != "Active"
        ):
            raise IdentityFailure(403, "INITIATOR_DENIED", "原发起人当前身份无效")
        now = datetime.now(UTC)
        if not any(
            membership.environment_id == context.environment_id
            and membership.organization_id == context.organization_id
            and membership.valid_from <= now
            and (membership.valid_until is None or now < membership.valid_until)
            and definition.policy_ref in (membership.role_ids or [])
            for membership in original.memberships
        ):
            raise IdentityFailure(403, "ACCESS_ROLE_DENIED", "当前任职没有该授权角色")
        role_context = authority.authorize_record(
            record,
            AccessRequest(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=definition.policy_ref,
                action="authorization_role.read",
                purpose=context.purpose,
                delegation_id=context.delegation_id,
            ),
            read_identity,
        )
        connection.execute(
            text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "kind": "authorization-roles",
            },
        )
        require_current_authorization(
            connection,
            store,
            authority,
            role_context,
            definition.policy_ref,
            "authorization_role.read",
            restricted_locks=True,
            authenticated_identity=identity,
        )
        table = self.directory.resource
        payload = connection.scalar(
            select(table.c.payload).where(
                table.c.environment_id == context.environment_id,
                table.c.organization_id == context.organization_id,
                table.c.resource_kind == "authorization-roles",
                table.c.resource_id == definition.policy_ref,
            )
        )
        if payload is None:
            raise IdentityFailure(404, "ACCESS_ROLE_UNAVAILABLE", "当前范围没有该授权角色")
        role = AuthorizationRoleView.model_validate(payload)
        if (
            role.status != IdentityLifecycle.Active
            or role.decision_ref is None
            or role.policy_version is None
            or role.definition.grantable_scope_ref != definition.scope_ref
        ):
            raise IdentityFailure(403, "ACCESS_ROLE_DENIED", "授权角色状态或范围无效")
        asset_context = authority.authorize_record(
            record,
            AccessRequest(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=role.definition.permission_set_ref,
                action="asset_revision.read",
                purpose=context.purpose,
                delegation_id=context.delegation_id,
            ),
            read_identity,
        )
        permission = caller_assets.read_published_in_transaction(
            connection, asset_context, role.definition.permission_set_ref, "PERMISSION_SET"
        )
        permission_set = PermissionSetDefinition.model_validate(permission.content.content)
        requested_actions = {action.root for action in definition.actions}
        if (
            permission_set.role_id != role.resource_id
            or permission_set.owner_id != role.definition.owner_id
            or permission_set.grantable_scope_ref != definition.scope_ref
            or definition.expires_at <= now
            or not any(
                entry.resource_kind.value == definition.resource_kind.value
                and entry.resource_id == definition.resource_id
                and entry.resource_revision == definition.resource_revision
                and entry.scope_ref == definition.scope_ref
                and entry.purpose == definition.purpose
                and entry.valid_from
                <= definition.valid_from
                < definition.expires_at
                <= entry.expires_at
                and requested_actions <= {action.root for action in entry.actions}
                for entry in permission_set.entries
            )
        ):
            raise IdentityFailure(403, "ACCESS_PERMISSION_DENIED", "请求超出已发布权限范围")
        separation = AssetSeparationPolicySource(
            caller_assets, authority, authority.settings.mode
        ).read(connection, context, role.definition.separation_policy_ref, identity)
        if separation is None:
            raise IdentityFailure(503, "SEPARATION_POLICY_UNAVAILABLE", "缺少职责政策")
        return AccessGrantPolicy(
            role=role,
            permission_set_revision=permission.revision.asset_revision_id,
            permission_set_version=permission.revision.revision,
            permission_set_digest=permission.revision.checksum,
            separation=separation,
        )
