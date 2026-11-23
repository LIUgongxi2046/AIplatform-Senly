from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.engine import Connection

from senly.assets.quota_policy import (
    AccessQuotaPolicySnapshot,
    BudgetReader,
    read_access_quota_policy_in_transaction,
)
from senly.assets.revisions import AssetAuthority, AssetService
from senly.contracts.capability_models import (
    AccessGrantRequestInput,
    AccessGrantVerificationProfile,
    GrantRequestDefinition,
)
from senly.contracts.catalog_models import AssetRevisionContentView
from senly.contracts.core_models import Kind, SessionScope
from senly.identity.access_consumers import ServiceConsumerSource
from senly.identity.access_grant_policy import AccessGrantPolicy, AccessGrantPolicySource
from senly.identity.authorization import require_current_authorization
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    IdentityRecord,
    TrustedExecutionContext,
)
from senly.identity.scopes import scope_is_current
from senly.tooling.access_grant_targets import AccessGrantTargetSource, TargetSnapshot


@dataclass(frozen=True)
class SourceAccess:
    context: TrustedExecutionContext
    identity: AuthenticatedIdentity
    scope: SessionScope | None


@dataclass(frozen=True)
class GrantSources:
    target: TargetSnapshot
    policy: AccessGrantPolicy
    quota: AccessQuotaPolicySnapshot
    consumer_principal_id: UUID


class SourceAccessAuthority:
    def __init__(self, directory: IdentityDirectory) -> None:
        self.directory = directory

    def require_current(
        self,
        connection: Connection,
        access: SourceAccess,
        operation: str,
    ) -> IdentityRecord:
        if not connection.in_transaction():
            raise ValueError("访问授权来源核验需要调用方当前事务")
        context, identity, scope = access.context, access.identity, access.scope
        now = datetime.now(UTC)
        if (
            context.resource_id != context.organization_id
            or context.action != "access_grant." + operation
            or context.executor_id != identity.principal_id
        ):
            raise IdentityFailure(403, "ACCESS_GRANT_SCOPE_DENIED", "访问授权操作超出当前范围")
        store = self.directory.store
        authority = self.directory.authority
        require_current_authorization(
            connection,
            store,
            authority,
            context,
            context.organization_id,
            context.action,
            restricted_locks=True,
            authenticated_identity=identity,
        )
        record = authority.validate_current(
            identity,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        if scope is not None:
            if (
                scope.environment_id != context.environment_id
                or scope.organization_id != context.organization_id
                or scope.policy_version != context.policy_version
                or scope.purpose != context.purpose
                or not scope_is_current(scope, record, now)
            ):
                raise IdentityFailure(403, "ACCESS_GRANT_SCOPE_DENIED", "当前任职范围已经失效")
        elif identity.transport != "BEARER" or record.principal.kind != Kind.SERVICE:
            raise IdentityFailure(403, "ACCESS_GRANT_SCOPE_DENIED", "缺少当前员工会话范围")
        if identity.transport == "SESSION":
            if (
                scope is None
                or identity.session_digest is None
                or store.read_scope_in_transaction(connection, identity.session_digest) != scope
            ):
                raise IdentityFailure(403, "ACCESS_GRANT_SCOPE_DENIED", "当前会话范围已经变化")
        return record


class AccessGrantAuthority(SourceAccessAuthority):
    def __init__(
        self, directory: IdentityDirectory, assets: AssetService, budget_reader: BudgetReader
    ) -> None:
        super().__init__(directory)
        self.assets = assets
        self.budget_reader = budget_reader
        self.targets = AccessGrantTargetSource(directory)
        self.policies = AccessGrantPolicySource(directory, assets)
        self.consumers = ServiceConsumerSource(directory)

    def _asset_reader(
        self,
        access: SourceAccess,
        record: IdentityRecord,
    ) -> tuple[AssetService, AssetAuthority]:
        context, identity = access.context, access.identity
        store = self.directory.store
        authority = self.directory.authority

        def authorize_asset(
            current_connection: Connection,
            current_context: TrustedExecutionContext,
            asset_id: UUID,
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
                    environment_id=current_context.environment_id,
                    organization_id=current_context.organization_id,
                    resource_id=asset_id,
                    action=action,
                    purpose=current_context.purpose,
                    delegation_id=current_context.delegation_id,
                ),
                lambda issuer, subject: store.read_identity_in_transaction(
                    current_connection, issuer, subject, restricted_locks=True
                ),
            )
            require_current_authorization(
                current_connection,
                store,
                authority,
                asset_context,
                asset_id,
                action,
                restricted_locks=True,
                authenticated_identity=identity,
            )
            return asset_context

        return AssetService(
            self.assets.engine,
            self.assets.schemas,
            authorize_asset,
            kind_schemas=self.assets.kind_schemas,
        ), authorize_asset

    def read_verification_profile(
        self,
        connection: Connection,
        access: SourceAccess,
        definition: AccessGrantRequestInput,
        profile_ref: UUID,
        *,
        operation: str = "verify",
    ) -> AssetRevisionContentView:
        record = self.require_current(connection, access, operation)
        assets, authorize = self._asset_reader(access, record)
        context = authorize(connection, access.context, profile_ref, "asset_revision.read")
        profile = assets.read_published_in_transaction(
            connection, context, profile_ref, "ACCESS_GRANT_VERIFY_PROFILE"
        )
        configured = AccessGrantVerificationProfile.model_validate(profile.content.content)
        if (
            configured.resource_kind.value != definition.resource_kind.value
            or configured.resource_id != definition.resource_id
            or configured.resource_revision != definition.resource_revision
            or configured.scope_ref != definition.scope_ref
            or configured.purpose != definition.purpose
        ):
            raise IdentityFailure(
                409, "ACCESS_VERIFY_PROFILE_MISMATCH", "核查配置与原授权范围不一致"
            )
        return profile

    def revalidate(
        self,
        connection: Connection,
        access: SourceAccess,
        operation: str,
        definition: AccessGrantRequestInput,
        requested_by: UUID,
    ) -> GrantSources:
        record = self.require_current(connection, access, operation)
        context, identity = access.context, access.identity
        target = self.targets.read(connection, context, identity, definition)
        policy = self.policies.read(connection, context, identity, definition, requested_by)
        if definition.consumer.kind.value != "SERVICE":
            raise IdentityFailure(503, "ACCESS_CONSUMER_UNAVAILABLE", "当前消费者来源尚未登记")
        consumer = self.consumers.read(
            connection,
            context,
            identity,
            definition.consumer.consumer_id,
            definition.purpose,
            definition.valid_from,
            definition.expires_at,
        )
        caller_assets, authorize_asset = self._asset_reader(access, record)

        quota = read_access_quota_policy_in_transaction(
            connection,
            caller_assets,
            context,
            GrantRequestDefinition.model_validate(definition.model_dump(mode="json")),
            authorize_asset,
            self.budget_reader,
        )
        return GrantSources(target, policy, quota, consumer.principal_id)
