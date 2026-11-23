from uuid import UUID

from fastapi import Request
from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService


def trusted_request_identity(request: Request) -> AuthenticatedIdentity:
    identity = getattr(request.state, "senly_authenticated_identity", None)
    if identity is None:
        raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "当前请求尚未通过可信身份认证")
    if not isinstance(identity, AuthenticatedIdentity):
        raise TypeError("请求记录的可信身份格式无效")
    return identity


def require_current_authorization(
    connection: Connection,
    store: PostgresIdentityStore,
    authority: IdentityService,
    context: TrustedExecutionContext,
    resource_id: UUID,
    action: str,
    *,
    restricted_locks: bool = False,
    authenticated_identity: AuthenticatedIdentity | None = None,
) -> None:
    if authority.store is not store:
        raise ValueError("授权服务与身份存储必须一致")
    if restricted_locks and authenticated_identity is None:
        raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "事务授权需要可信登录身份")
    if (
        context.environment_id != store.environment_id
        or context.resource_id != resource_id
        or context.action != action
    ):
        raise IdentityFailure(403, "IDENTITY_DIRECTORY_SCOPE_DENIED", "身份目录请求超出当前授权")
    principal_ids = {context.executor_id, context.initiator_id}
    if restricted_locks:
        for principal_id in sorted(principal_ids):
            connection.execute(
                text("SELECT identity.lock_principal(:environment, :principal)"),
                {"environment": context.environment_id, "principal": principal_id},
            ).scalar_one()
    statement = (
        select(store.principal)
        .where(
            store.principal.c.environment_id == context.environment_id,
            store.principal.c.principal_id.in_(principal_ids),
        )
        .order_by(store.principal.c.principal_id)
    )
    if not restricted_locks:
        statement = statement.with_for_update(read=True)
    principals = connection.execute(statement).mappings().all()
    actor = next((row for row in principals if row["principal_id"] == context.executor_id), None)
    if actor is None or not actor["enabled"]:
        raise IdentityFailure(403, "IDENTITY_DISABLED", "当前管理主体无效")
    if authenticated_identity is not None:
        if authenticated_identity.principal_id != context.executor_id:
            raise IdentityFailure(
                403, "IDENTITY_DIRECTORY_SCOPE_DENIED", "认证主体与执行主体不一致"
            )
        record = authority.validate_current(
            authenticated_identity,
            lambda issuer, subject: store.read_identity_in_transaction(
                connection, issuer, subject, restricted_locks=restricted_locks
            ),
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=restricted_locks
            ),
        )
    else:
        record = store.read_record(connection, actor)
    current = authority.authorize_record(
        record,
        AccessRequest(
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            resource_id=resource_id,
            action=action,
            purpose=context.purpose,
            delegation_id=context.delegation_id,
        ),
        lambda issuer, subject: store.read_identity_in_transaction(
            connection, issuer, subject, restricted_locks=restricted_locks
        ),
    )
    if current.model_copy(update={"checked_at": context.checked_at}) != context:
        raise IdentityFailure(
            409,
            "IDENTITY_DIRECTORY_POLICY_CHANGED",
            "当前管理授权已经变化",
            RecoveryAction.READ_CURRENT,
        )
