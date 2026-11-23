from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import AccessGrantRequestInput, ResourceKind
from senly.identity.authorization import require_current_authorization
from senly.identity.directory import IdentityDirectory
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.tooling import store
from senly.tooling.models import ApiStage, ToolStatus


@dataclass(frozen=True)
class TargetSnapshot:
    resource_id: UUID
    revision: str
    resource_kind: ResourceKind
    available: bool


class AccessGrantTargetSource:
    def __init__(self, directory: IdentityDirectory) -> None:
        self.directory = directory

    def require_permission(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        definition: AccessGrantRequestInput,
    ) -> None:
        if not connection.in_transaction():
            raise ValueError("访问目标读取需要调用方当前事务")
        expected = self.directory.store.engine.url
        actual = connection.engine.url
        if (actual.drivername, actual.host, actual.port, actual.database, actual.query) != (
            expected.drivername,
            expected.host,
            expected.port,
            expected.database,
            expected.query,
        ):
            raise ValueError("访问目标与身份授权需要同一数据库")
        if identity.principal_id != context.executor_id:
            raise IdentityFailure(403, "IDENTITY_CHANGED", "当前身份与执行主体不一致")
        identity_store = self.directory.store
        authority = self.directory.authority
        record = authority.validate_current(
            identity,
            lambda issuer, subject: identity_store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
            lambda issuer, token: identity_store.is_token_revoked_in_transaction(
                connection, issuer, token
            ),
            lambda digest: identity_store.read_session_in_transaction(
                connection, digest, restricted_locks=True
            ),
        )
        action = "api.read" if definition.resource_kind == ResourceKind.API else "tool.read"
        read_context = authority.authorize_record(
            record,
            AccessRequest(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                resource_id=definition.resource_id,
                action=action,
                purpose=context.purpose,
                delegation_id=context.delegation_id,
            ),
            lambda issuer, subject: identity_store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=True
            ),
        )
        require_current_authorization(
            connection,
            identity_store,
            authority,
            read_context,
            definition.resource_id,
            action,
            restricted_locks=True,
            authenticated_identity=identity,
        )

    def read(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        identity: AuthenticatedIdentity,
        definition: AccessGrantRequestInput,
    ) -> TargetSnapshot:
        self.require_permission(connection, context, identity, definition)
        table = store.api_registry if definition.resource_kind == ResourceKind.API else store.tool
        state = table.c.stage if definition.resource_kind == ResourceKind.API else table.c.status
        available_state = (
            ApiStage.PUBLISHED.value if definition.resource_kind == ResourceKind.API
            else ToolStatus.ENABLED.value
        )
        row = connection.execute(
            select(table.c.resource_id, table.c.revision, state.label("state"))
            .where(
                table.c.environment_id == str(context.environment_id),
                table.c.organization_id == str(context.organization_id),
                table.c.resource_id == definition.resource_id,
            )
            .with_for_update(read=True)
        ).one_or_none()
        if row is None:
            raise IdentityFailure(404, "ACCESS_TARGET_UNAVAILABLE", "当前范围没有该访问目标")
        if str(row.revision) != definition.resource_revision:
            raise IdentityFailure(409, "ACCESS_TARGET_CHANGED", "访问目标版本已经变化")
        return TargetSnapshot(
            resource_id=row.resource_id,
            revision=str(row.revision),
            resource_kind=definition.resource_kind,
            available=row.state == available_state,
        )
