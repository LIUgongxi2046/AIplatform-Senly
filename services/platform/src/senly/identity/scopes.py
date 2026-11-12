from datetime import datetime
from uuid import uuid4

from senly.contracts.core_models import SessionScope, SessionScopeSelectionInput
from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure
from senly.identity.models import IdentityRecord, SessionRecord


def selection_expiry(
    record: IdentityRecord,
    session: SessionRecord,
    selection: SessionScopeSelectionInput,
    now: datetime,
) -> datetime:
    if (
        session.environment_id != record.environment_id
        or session.principal_id != record.principal.principal_id
        or session.revoked_at is not None
        or session.expires_at <= now
        or session.authentication_version != record.authentication_version
        or session.created_at < record.tokens_valid_after
        or session.client_id not in record.allowed_client_ids
        or not record.enabled
    ):
        raise IdentityFailure(401, "SESSION_REVOKED", "当前会话已经失效")
    if selection.policy_version != record.policy_version:
        raise IdentityFailure(
            409, "POLICY_VERSION_CONFLICT", "当前策略版本已经变化", RecoveryAction.READ_CURRENT
        )
    if selection.environment_id != record.environment_id:
        raise IdentityFailure(403, "SCOPE_DENIED", "当前会话没有目标环境权限")
    membership = next(
        (
            item
            for item in record.memberships
            if item.environment_id == selection.environment_id
            and item.organization_id == selection.organization_id
            and item.membership_id == selection.membership_id
            and item.position_id == selection.position_id
            and item.valid_from <= now
            and (item.valid_until is None or now < item.valid_until)
        ),
        None,
    )
    grants = [
        item
        for item in record.grants
        if item.environment_id == selection.environment_id
        and item.organization_id == selection.organization_id
        and item.purpose == selection.purpose
        and item.revoked_at is None
        and item.valid_from <= now < item.valid_until
    ]
    if membership is None or not grants:
        raise IdentityFailure(403, "SCOPE_DENIED", "当前任职或用途没有有效授权")
    expires_at = min(session.expires_at, max(item.valid_until for item in grants))
    if membership.valid_until is not None:
        expires_at = min(expires_at, membership.valid_until)
    return expires_at


def scope_is_current(scope: SessionScope | None, record: IdentityRecord, now: datetime) -> bool:
    return scope is not None and (
        scope.environment_id == record.environment_id
        and scope.policy_version == record.policy_version
        and scope.selected_at <= now < scope.expires_at
        and any(
            item.environment_id == scope.environment_id
            and item.organization_id == scope.organization_id
            and item.membership_id == scope.membership_id
            and item.position_id == scope.position_id
            and item.valid_from <= now
            and (item.valid_until is None or now < item.valid_until)
            for item in record.memberships
        )
        and any(
            item.environment_id == scope.environment_id
            and item.organization_id == scope.organization_id
            and item.purpose == scope.purpose
            and item.revoked_at is None
            and item.valid_from <= now < item.valid_until
            for item in record.grants
        )
    )


def new_scope(
    selection: SessionScopeSelectionInput, version: int, selected_at: datetime, expires_at: datetime
) -> SessionScope:
    return SessionScope(
        scope_id=uuid4(),
        scope_version=str(version),
        environment_id=selection.environment_id,
        organization_id=selection.organization_id,
        membership_id=selection.membership_id,
        position_id=selection.position_id,
        purpose=selection.purpose,
        policy_version=selection.policy_version,
        selected_at=selected_at,
        expires_at=expires_at,
    )


def verify_scope_version(scope: SessionScope | None, selection: SessionScopeSelectionInput) -> None:
    current = None if scope is None else scope.scope_version
    expected = selection.expected_scope_version
    if current != expected:
        raise IdentityFailure(
            409, "SCOPE_VERSION_CONFLICT", "当前会话范围版本已经变化", RecoveryAction.READ_CURRENT
        )
