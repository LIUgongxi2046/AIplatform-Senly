from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.engine import Connection

from senly.contracts.core_models import SessionScope
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.service import IdentityService

from .results import RunScope


def original_asset_authorizer(
    authorities: tuple[TrustedExecutionContext, ...],
) -> Callable[[Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext]:
    grants = {(item.resource_id, item.action): item for item in authorities}

    def authorize(
        _connection: Connection, actor: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        current = grants.get((resource, action))
        if current is None or (current.executor_id, current.initiator_id) != (
            actor.executor_id, actor.initiator_id,
        ):
            raise PermissionError("原工作流缺少当前资源授权")
        return current

    return authorize


def check_workflow_authority(
    identity: IdentityService, connection: Connection, scope: RunScope, purpose: str,
    authorities: tuple[TrustedExecutionContext, ...],
    authentication: AuthenticatedIdentity | None, original_scope: SessionScope | None,
) -> TrustedExecutionContext | IdentityFailure | None:
    store = identity.store
    if not isinstance(store, PostgresIdentityStore):
        raise TypeError("调试恢复需要持久授权存储")

    def read_identity(issuer: str, subject: str):
        return store.read_identity_in_transaction(
            connection, issuer, subject, restricted_locks=True,
        )

    authenticated = None
    if authentication is not None:
        authenticated = identity.check_current(
            authentication, read_identity,
            lambda issuer, token: store.is_token_revoked_in_transaction(connection, issuer, token),
            lambda digest: store.read_session_in_transaction(
                connection, digest, restricted_locks=True,
            ),
        )
        if isinstance(authenticated, IdentityFailure):
            return authenticated
        if authentication.transport == "SESSION":
            if authentication.session_digest is None or original_scope is None:
                return IdentityFailure(403, "WORKFLOW_SCOPE_DENIED", "原调试缺少有效会话")
            selected = store.read_scope_in_transaction(connection, authentication.session_digest)
            if (
                selected is None or not scope_is_current(selected, authenticated, datetime.now(UTC))
                or (selected.environment_id, selected.organization_id, selected.purpose)
                != (scope.environment_id, scope.organization_id, purpose)
                or (selected.membership_id, selected.position_id)
                != (original_scope.membership_id, original_scope.position_id)
            ):
                return IdentityFailure(403, "WORKFLOW_SCOPE_DENIED", "原调试会话范围已经变化")

    model_authority = None
    for original in authorities:
        if (original.environment_id, original.organization_id, original.purpose) != (
            scope.environment_id, scope.organization_id, purpose,
        ) or (authentication is not None and authentication.principal_id != original.executor_id):
            return IdentityFailure(403, "WORKFLOW_SCOPE_DENIED", "恢复执行超出原调试授权范围")
        record = authenticated or store.read_principal_in_transaction(
            connection, original.environment_id, original.executor_id, restricted_locks=True,
        )
        if record is None:
            return IdentityFailure(403, "WORKFLOW_ORIGIN_DENIED", "原调试主体当前不可用")
        current = identity.check_authorization(record, AccessRequest(
            environment_id=original.environment_id, organization_id=original.organization_id,
            resource_id=original.resource_id, purpose=original.purpose, action=original.action,
            delegation_id=original.delegation_id,
        ), read_identity)
        if isinstance(current, IdentityFailure):
            return current
        if (
            current.initiator_id, current.grant_id, current.approval_ref,
            current.delegation_approval_ref,
        ) != (
            original.initiator_id, original.grant_id, original.approval_ref,
            original.delegation_approval_ref,
        ):
            return IdentityFailure(403, "WORKFLOW_ORIGIN_DENIED", "原调试授权已经变化")
        if current.action == "model.call":
            model_authority = current
    return model_authority
