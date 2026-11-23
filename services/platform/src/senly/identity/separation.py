from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.engine import Connection

from senly.assets.revisions import AssetService
from senly.contracts.identity_models import SeparationPolicyDefinition, SeparationRule
from senly.identity.authorization import require_current_authorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService

SEPARATION_POLICY_KIND = "SEPARATION_POLICY"


class SeparationPolicyVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    policy_ref: UUID
    policy_version: str
    policy_digest: str
    source_ref: str
    rules: list[SeparationRule]


class SeparationPolicySource(Protocol):
    mode: str

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        policy_ref: UUID,
        identity: AuthenticatedIdentity,
    ) -> SeparationPolicyVersion | None: ...


class AssetSeparationPolicySource:
    def __init__(self, assets: AssetService, authority: IdentityService, mode: str) -> None:
        self.assets = assets
        if not isinstance(authority.store, PostgresIdentityStore):
            raise ValueError("职责分离政策需要持久身份存储")
        if mode != authority.settings.mode:
            raise ValueError("职责分离政策与身份服务运行模式必须一致")
        self.store = authority.store
        self.authority = authority
        self.mode = mode

    def require_database(self, connection: Connection) -> None:
        expected = self.store.engine.url
        for actual in (self.assets.engine.url, connection.engine.url):
            if (actual.drivername, actual.host, actual.port, actual.database, actual.query) != (
                expected.drivername,
                expected.host,
                expected.port,
                expected.database,
                expected.query,
            ):
                raise ValueError("职责分离政策与身份授权需要同一数据库")

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        policy_ref: UUID,
        identity: AuthenticatedIdentity,
    ) -> SeparationPolicyVersion | None:
        if not connection.in_transaction():
            raise ValueError("职责分离政策需要调用方当前事务")
        self.require_database(connection)
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(
                403, "IDENTITY_DIRECTORY_SCOPE_DENIED", "认证主体与执行主体不一致"
            )
        record = self.authority.validate_current(
            identity,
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

        def authorize_asset(
            current_connection: Connection,
            current_context: TrustedExecutionContext,
            resource_id: UUID,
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
            asset_context = self.authority.authorize_record(
                record,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=resource_id,
                    action=action,
                    purpose=context.purpose,
                    delegation_id=context.delegation_id,
                ),
                lambda issuer, subject: self.store.read_identity_in_transaction(
                    current_connection, issuer, subject, restricted_locks=True
                ),
            )
            require_current_authorization(
                current_connection,
                self.store,
                self.authority,
                asset_context,
                resource_id,
                action,
                restricted_locks=True,
                authenticated_identity=identity,
            )
            return asset_context

        asset_context = authorize_asset(connection, context, policy_ref, "asset_revision.read")
        caller_assets = AssetService(
            self.assets.engine,
            self.assets.schemas,
            authorize_asset,
            kind_schemas=self.assets.kind_schemas,
        )
        view = caller_assets.read_published_in_transaction(
            connection, asset_context, policy_ref, SEPARATION_POLICY_KIND
        )
        definition = SeparationPolicyDefinition.model_validate(view.content.content)
        return SeparationPolicyVersion(
            policy_ref=policy_ref,
            policy_version=view.revision.version,
            policy_digest=view.revision.checksum,
            source_ref=str(view.revision.asset_revision_id),
            rules=definition.rules,
        )


class SimulatedSeparationPolicySource:
    mode = "SIMULATED"

    def __init__(self, policies: tuple[SeparationPolicyVersion, ...] = ()) -> None:
        self.policies: dict[UUID, SeparationPolicyVersion] = {}
        for policy in policies:
            self.policies[policy.policy_ref] = policy.model_copy(deep=True)
        self.checks: list[tuple[UUID, str, dict[str, Any]]] = []

    def publish(self, policy: SeparationPolicyVersion) -> None:
        self.policies[policy.policy_ref] = policy.model_copy(deep=True)

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        policy_ref: UUID,
        identity: AuthenticatedIdentity,
    ) -> SeparationPolicyVersion | None:
        policy = self.policies.get(policy_ref)
        if policy is None:
            return None
        self.checks.append(
            (
                policy_ref,
                "read",
                {
                    "environment_id": str(context.environment_id),
                    "organization_id": str(context.organization_id),
                },
            )
        )
        return policy.model_copy(deep=True)


def require_separation_policy(
    source: SeparationPolicySource,
    connection: Connection,
    context: TrustedExecutionContext,
    policy_ref: UUID,
    identity: AuthenticatedIdentity,
) -> SeparationPolicyVersion:
    policy = source.read(connection, context, policy_ref, identity)
    if policy is None:
        raise IdentityFailure(
            503, "ACCESS_SEPARATION_UNAVAILABLE", "当前范围缺少有效的职责分离政策"
        )
    return policy
