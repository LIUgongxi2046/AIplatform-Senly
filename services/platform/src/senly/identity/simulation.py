from datetime import UTC, datetime
from threading import RLock
from uuid import UUID

from senly.contracts.core_models import SessionScope, SessionScopeSelectionInput
from senly.contracts.models import RecoveryAction
from senly.identity.errors import IdentityFailure
from senly.identity.models import AccessRequest, AuthorizationRecord, IdentityRecord, SessionRecord
from senly.identity.scopes import (
    new_scope,
    scope_is_current,
    selection_expiry,
    verify_scope_version,
)


class SimulatedIdentityStore:
    mode = "SIMULATED"

    def __init__(self) -> None:
        self._identities: dict[tuple[str, str], IdentityRecord] = {}
        self._sessions: dict[str, SessionRecord] = {}
        self._revoked_tokens: set[tuple[str, str]] = set()
        self._authorizations: dict[str, AuthorizationRecord] = {}
        self._scopes: dict[str, SessionScope] = {}
        self._scope_versions: dict[str, int] = {}
        self._scope_commands: dict[tuple[UUID, UUID, UUID, str], tuple[str, str, SessionScope]] = {}
        self._lock = RLock()

    def put_identity(self, record: IdentityRecord) -> None:
        with self._lock:
            key = (record.issuer, record.subject)
            current = self._identities.get(key)
            if current is not None:
                if current.principal.principal_id != record.principal.principal_id:
                    raise ValueError("已有身份映射的principal_id不能更换")
                if int(record.policy_version) <= int(current.policy_version):
                    raise ValueError("身份与授权更新必须增加policy_version")
            self._identities[key] = record.model_copy(deep=True)
            for digest, session in self._sessions.items():
                if (
                    session.environment_id == record.environment_id
                    and session.principal_id == record.principal.principal_id
                ):
                    self._scopes.pop(digest, None)

    def read_identity(
        self, issuer: str, subject: str, *, grant_for: AccessRequest | None = None,
        include_grants: bool = True,
    ) -> IdentityRecord | None:
        record = self._identities.get((issuer, subject))
        if record is None:
            return None
        if not include_grants:
            record = record.model_copy(update={"grants": ()})
        elif grant_for is not None:
            grants = tuple(
                grant for grant in record.grants
                if grant.environment_id == grant_for.environment_id
                and grant.organization_id == grant_for.organization_id
                and grant.resource_id == grant_for.resource_id
                and grant.action == grant_for.action
                and grant.purpose == grant_for.purpose
            )
            record = record.model_copy(update={"grants": grants})
        return record.model_copy(deep=True)

    def read_principal(self, environment_id: UUID, principal_id: UUID) -> IdentityRecord | None:
        with self._lock:
            record = next(
                (
                    item
                    for item in self._identities.values()
                    if item.environment_id == environment_id
                    and item.principal.principal_id == principal_id
                ),
                None,
            )
            return None if record is None else record.model_copy(deep=True)

    def revoke_token(self, issuer: str, token_id: str) -> None:
        self._revoked_tokens.add((issuer, token_id))

    def is_token_revoked(self, issuer: str, token_id: str) -> bool:
        return (issuer, token_id) in self._revoked_tokens

    def read_session(self, digest: str) -> SessionRecord | None:
        return self._sessions.get(digest)

    def create_session(self, record: SessionRecord) -> None:
        with self._lock:
            if record.session_digest in self._sessions:
                raise ValueError("会话摘要已经存在")
            self._sessions[record.session_digest] = record
            self._scope_versions[record.session_digest] = 0

    def revoke_session(self, digest: str) -> None:
        with self._lock:
            record = self._sessions[digest]
            if record.revoked_at is None:
                self._sessions[digest] = record.model_copy(update={"revoked_at": datetime.now(UTC)})
            self._scopes.pop(digest, None)

    def rotate_session(self, record: SessionRecord, previous_digest: str | None) -> None:
        with self._lock:
            self.create_session(record)
            if previous_digest is not None and previous_digest in self._sessions:
                self.revoke_session(previous_digest)

    def read_scope(self, digest: str) -> SessionScope | None:
        with self._lock:
            scope = self._scopes.get(digest)
            return None if scope is None else scope.model_copy(deep=True)

    def select_scope(
        self,
        digest: str,
        principal_id: UUID,
        selection: SessionScopeSelectionInput,
        key: str,
        request_hash: str,
    ) -> None:
        with self._lock:
            session = self._sessions.get(digest)
            if session is None or session.principal_id != principal_id:
                raise IdentityFailure(401, "SESSION_REVOKED", "当前会话已经失效")
            record = self._identities[(session.issuer, session.subject)]
            now = datetime.now(UTC)
            expires_at = selection_expiry(record, session, selection, now)
            command_key = (selection.environment_id, selection.organization_id, principal_id, key)
            command = self._scope_commands.get(command_key)
            if command is not None:
                if command[0] != request_hash or command[1] != digest:
                    raise IdentityFailure(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "原请求标识对应不同内容或会话",
                        RecoveryAction.READ_CURRENT,
                    )
                return
            scope = self._scopes.get(digest)
            if not scope_is_current(scope, record, now):
                scope = None
            verify_scope_version(scope, selection)
            version = self._scope_versions[digest] + 1
            selected = new_scope(selection, version, now, expires_at)
            self._scope_versions[digest] = version
            self._scopes[digest] = selected
            self._scope_commands[command_key] = (
                request_hash,
                digest,
                selected.model_copy(deep=True),
            )

    def create_authorization(self, record: AuthorizationRecord) -> None:
        with self._lock:
            if record.state_digest in self._authorizations:
                raise ValueError("授权请求已经存在")
            self._authorizations[record.state_digest] = record

    def consume_authorization(
        self, state_digest: str, binding_digest: str, now: datetime
    ) -> AuthorizationRecord | None:
        with self._lock:
            record = self._authorizations.get(state_digest)
            if (
                record is None
                or record.binding_digest != binding_digest
                or now >= record.expires_at
            ):
                return None
            return self._authorizations.pop(state_digest)
