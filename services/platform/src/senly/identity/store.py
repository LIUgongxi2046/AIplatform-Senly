from datetime import datetime
from typing import Protocol
from uuid import UUID

from senly.contracts.core_models import SessionScope, SessionScopeSelectionInput
from senly.identity.models import AccessRequest, AuthorizationRecord, IdentityRecord, SessionRecord


class IdentityStore(Protocol):
    def read_identity(
        self, issuer: str, subject: str, *, grant_for: AccessRequest | None = None,
        include_grants: bool = True,
    ) -> IdentityRecord | None: ...

    def read_principal(self, environment_id: UUID, principal_id: UUID) -> IdentityRecord | None: ...

    def is_token_revoked(self, issuer: str, token_id: str) -> bool: ...

    def read_session(self, digest: str) -> SessionRecord | None: ...

    def create_session(self, record: SessionRecord) -> None: ...

    def revoke_session(self, digest: str) -> None: ...

    def rotate_session(self, record: SessionRecord, previous_digest: str | None) -> None: ...

    def read_scope(self, digest: str) -> SessionScope | None: ...

    def select_scope(
        self,
        digest: str,
        principal_id: UUID,
        selection: SessionScopeSelectionInput,
        key: str,
        request_hash: str,
    ) -> None: ...

    def create_authorization(self, record: AuthorizationRecord) -> None: ...

    def consume_authorization(
        self, state_digest: str, binding_digest: str, now: datetime
    ) -> AuthorizationRecord | None: ...
