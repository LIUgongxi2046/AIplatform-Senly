import hashlib
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import MetaData, Table, delete, func, insert, null, select, text, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.core_models import SessionScope, SessionScopeSelectionInput
from senly.contracts.models import RecoveryAction
from senly.identity.encrypted_authorization import AuthorizationCipher, SealedAuthorization
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthorizationRecord,
    IdentityRecord,
    ResourceGrant,
    ScopedMembership,
    SessionRecord,
    SessionValidity,
)
from senly.identity.scopes import (
    new_scope,
    scope_is_current,
    selection_expiry,
    verify_scope_version,
)


class PostgresIdentityStore:
    def __init__(self, engine: Engine, environment_id: UUID, cipher: AuthorizationCipher) -> None:
        self.engine = engine
        self.environment_id = environment_id
        self.cipher = cipher
        if cipher.environment_id != environment_id:
            raise ValueError("授权关联密钥与身份存储环境不符")
        with engine.connect() as connection:
            role = connection.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one()
            if role.rolsuper or role.rolbypassrls:
                raise ValueError("身份服务角色必须执行数据库范围限制")
        metadata = MetaData(schema="identity")
        self.principal = Table("principal", metadata, autoload_with=engine)
        self.external_identity = Table("external_identity", metadata, autoload_with=engine)
        self.membership = Table("membership", metadata, autoload_with=engine)
        self.grant = Table("resource_grant", metadata, autoload_with=engine)
        self.session = Table("session", metadata, autoload_with=engine)
        self.revoked_token = Table("revoked_token", metadata, autoload_with=engine)
        self.authorization = Table("authorization_request", metadata, autoload_with=engine)
        self.scope = Table("session_scope", metadata, autoload_with=engine)
        self.command = Table("command", metadata, autoload_with=engine)

    @contextmanager
    def transaction(self) -> Generator[Connection]:
        with self.engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('senly.environment_id', :scope, true)"),
                {"scope": str(self.environment_id)},
            )
            yield connection

    def put_identity(self, record: IdentityRecord) -> None:
        with self.transaction() as connection:
            self.put_identity_in_transaction(connection, record)

    def put_identity_in_transaction(self, connection: Connection, record: IdentityRecord) -> None:
        if (
            record.environment_id != self.environment_id
            or any(
                membership.environment_id != self.environment_id
                for membership in record.memberships
            )
            or any(grant.environment_id != self.environment_id for grant in record.grants)
        ):
            raise ValueError("身份记录与成员授权必须属于当前环境")
        principal_id = record.principal.principal_id
        values = {
            "environment_id": self.environment_id,
            "principal_id": principal_id,
            "issuer": record.issuer,
            "subject": record.subject,
            "kind": record.principal.kind.value,
            "display_name": record.principal.display_name,
            "status": record.principal.status,
            "enabled": record.enabled,
            "authentication_version": int(record.authentication_version),
            "tokens_valid_after": record.tokens_valid_after,
            "allowed_client_ids": list(record.allowed_client_ids),
            "policy_version": int(record.policy_version),
            "service_ownership": null()
            if record.service_ownership is None
            else record.service_ownership.model_dump(mode="json"),
            "delegations": [item.model_dump(mode="json") for item in record.delegations],
        }
        principal_scope = (
            (self.principal.c.environment_id == self.environment_id)
            & (self.principal.c.issuer == record.issuer)
            & (self.principal.c.subject == record.subject)
        )
        current = (
            connection.execute(select(self.principal).where(principal_scope).with_for_update())
            .mappings()
            .one_or_none()
        )
        if current is None:
            connection.execute(insert(self.principal).values(**values))
        else:
            if current["principal_id"] != principal_id:
                raise ValueError("已有身份映射的principal_id不能更换")
            if int(record.policy_version) <= current["policy_version"]:
                raise ValueError("身份与授权更新必须增加policy_version")
            connection.execute(update(self.principal).where(principal_scope).values(**values))
        connection.execute(
            delete(self.scope).where(
                self.scope.c.environment_id == self.environment_id,
                self.scope.c.principal_id == principal_id,
            )
        )
        for table in (self.membership, self.grant):
            connection.execute(
                delete(table).where(
                    table.c.environment_id == self.environment_id,
                    table.c.principal_id == principal_id,
                )
            )
        for membership in record.memberships:
            connection.execute(
                insert(self.membership).values(
                    **membership.model_dump(
                        exclude={"organization_name"}, exclude_unset=True, exclude_none=True,
                    ),
                    principal_id=principal_id,
                )
            )
        for grant in record.grants:
            connection.execute(
                insert(self.grant).values(**grant.model_dump(), principal_id=principal_id)
            )

    def read_identity(
        self, issuer: str, subject: str, *, grant_for: AccessRequest | None = None,
        include_grants: bool = True,
    ) -> IdentityRecord | None:
        with self.transaction() as connection:
            return self.read_identity_in_transaction(
                connection, issuer, subject, grant_for=grant_for, include_grants=include_grants
            )

    def read_identity_in_transaction(
        self,
        connection: Connection,
        issuer: str,
        subject: str,
        *,
        restricted_locks: bool = False,
        grant_for: AccessRequest | None = None,
        include_grants: bool = True,
        scope_grant_at: tuple[SessionScope, datetime] | None = None,
    ) -> IdentityRecord | None:
        if restricted_locks:
            found = connection.execute(
                text("SELECT identity.lock_external_identity(:environment, :issuer, :subject)"),
                {"environment": self.environment_id, "issuer": issuer, "subject": subject},
            ).scalar_one()
            if not found:
                return None
        statement = (
            select(
                self.principal,
                self.external_identity.c.enabled.label("external_enabled"),
            )
            .join(
                self.external_identity,
                (self.external_identity.c.environment_id == self.principal.c.environment_id)
                & (self.external_identity.c.principal_id == self.principal.c.principal_id),
            )
            .where(
                self.principal.c.environment_id == self.environment_id,
                self.external_identity.c.environment_id == self.environment_id,
                self.external_identity.c.issuer == issuer,
                self.external_identity.c.external_subject == subject,
            )
        )
        if not restricted_locks:
            statement = statement.with_for_update(read=True)
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            return None
        record = self.read_record(connection, row, grant_for=grant_for, include_grants=include_grants,
                                  scope_grant_at=scope_grant_at)
        return record.model_copy(
            update={
                "issuer": issuer,
                "subject": subject,
                "enabled": record.enabled and row["external_enabled"],
            }
        )

    def read_principal(self, environment_id: UUID, principal_id: UUID) -> IdentityRecord | None:
        with self.transaction() as connection:
            return self.read_principal_in_transaction(connection, environment_id, principal_id)

    def read_principal_in_transaction(
        self,
        connection: Connection,
        environment_id: UUID,
        principal_id: UUID,
        *,
        restricted_locks: bool = False,
    ) -> IdentityRecord | None:
        if environment_id != self.environment_id:
            return None
        if restricted_locks:
            found = connection.scalar(
                text("SELECT identity.lock_principal(:environment, :principal)"),
                {"environment": environment_id, "principal": principal_id},
            )
            if not found:
                return None
        statement = select(self.principal).where(
            self.principal.c.environment_id == self.environment_id,
            self.principal.c.principal_id == principal_id,
        )
        if not restricted_locks:
            statement = statement.with_for_update(read=True)
        row = connection.execute(statement).mappings().one_or_none()
        return None if row is None else self.read_record(connection, row)

    def read_record(
        self, connection: Connection, row: RowMapping, *, grant_for: AccessRequest | None = None,
        include_grants: bool = True,
        scope_grant_at: tuple[SessionScope, datetime] | None = None,
    ) -> IdentityRecord:
        memberships = (
            connection.execute(
                select(self.membership)
                .where(
                    self.membership.c.environment_id == self.environment_id,
                    self.membership.c.principal_id == row["principal_id"],
                )
                .order_by(self.membership.c.organization_id, self.membership.c.valid_from)
            )
            .mappings()
            .all()
        )
        grant_query = select(self.grant).where(
            self.grant.c.environment_id == self.environment_id,
            self.grant.c.principal_id == row["principal_id"],
        )
        if grant_for is not None:
            grant_query = grant_query.where(
                self.grant.c.environment_id == grant_for.environment_id,
                self.grant.c.organization_id == grant_for.organization_id,
                self.grant.c.resource_id == grant_for.resource_id,
                self.grant.c.action == grant_for.action,
                self.grant.c.purpose == grant_for.purpose,
            )
        if scope_grant_at is not None:
            selected, now = scope_grant_at
            grant_query = grant_query.where(
                self.grant.c.environment_id == selected.environment_id,
                self.grant.c.organization_id == selected.organization_id,
                self.grant.c.purpose == selected.purpose, self.grant.c.revoked_at.is_(None),
                self.grant.c.valid_from <= now, self.grant.c.valid_until > now,
            ).limit(1)
        grants = (
            connection.execute(grant_query.order_by(self.grant.c.grant_id)).mappings().all()
            if include_grants else ()
        )
        return IdentityRecord.model_validate(
            {
                "environment_id": row["environment_id"],
                "issuer": row["issuer"],
                "subject": row["subject"],
                "principal": {
                    name: row[name] for name in ("principal_id", "kind", "display_name", "status")
                },
                "enabled": row["enabled"],
                "authentication_version": str(row["authentication_version"]),
                "tokens_valid_after": row["tokens_valid_after"],
                "allowed_client_ids": row["allowed_client_ids"],
                "memberships": [
                    {name: item[name] for name in ScopedMembership.model_fields if name in item}
                    for item in memberships
                ],
                "grants": [
                    {name: item[name] for name in ResourceGrant.model_fields if name in item}
                    for item in grants
                ],
                "policy_version": str(row["policy_version"]),
                "service_ownership": row["service_ownership"],
                "delegations": row["delegations"],
            }
        )

    def is_token_revoked(self, issuer: str, token_id: str) -> bool:
        with self.transaction() as connection:
            return (
                connection.execute(
                    select(self.revoked_token.c.token_digest).where(
                        self.revoked_token.c.environment_id == self.environment_id,
                        self.revoked_token.c.issuer == issuer,
                        self.revoked_token.c.token_digest
                        == hashlib.sha256(token_id.encode()).hexdigest(),
                    )
                ).first()
                is not None
            )

    def is_token_revoked_in_transaction(
        self, connection: Connection, issuer: str, token_id: str
    ) -> bool:
        digest = hashlib.sha256(token_id.encode()).hexdigest()
        connection.execute(
            text("SELECT identity.lock_token_revocation(:environment, :issuer, :digest)"),
            {"environment": self.environment_id, "issuer": issuer, "digest": digest},
        )
        return (
            connection.execute(
                select(self.revoked_token.c.token_digest).where(
                    self.revoked_token.c.environment_id == self.environment_id,
                    self.revoked_token.c.issuer == issuer,
                    self.revoked_token.c.token_digest == digest,
                )
            ).first()
            is not None
        )

    def revoke_token(self, issuer: str, token_id: str) -> None:
        with self.transaction() as connection:
            connection.execute(
                text("SELECT identity.lock_token_revocation(:environment, :issuer, :digest)"),
                {
                    "environment": self.environment_id,
                    "issuer": issuer,
                    "digest": hashlib.sha256(token_id.encode()).hexdigest(),
                },
            )
            connection.execute(
                postgres_insert(self.revoked_token)
                .values(
                    environment_id=self.environment_id,
                    issuer=issuer,
                    token_digest=hashlib.sha256(token_id.encode()).hexdigest(),
                )
                .on_conflict_do_nothing()
            )

    def read_session(self, digest: str) -> SessionRecord | None:
        with self.transaction() as connection:
            row = (
                connection.execute(
                    select(*(self.session.c[name] for name in SessionRecord.model_fields)).where(
                        self.session.c.environment_id == self.environment_id,
                        self.session.c.session_digest == digest,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            return SessionRecord.model_validate(
                {**row, "authentication_version": str(row["authentication_version"])}
            )

    def read_session_in_transaction(
        self, connection: Connection, digest: str, *, restricted_locks: bool = False
    ) -> SessionValidity | None:
        if restricted_locks:
            found = connection.execute(
                text("SELECT identity.lock_session(:environment, :digest)"),
                {"environment": self.environment_id, "digest": digest},
            ).scalar_one()
            if not found:
                return None
        statement = select(*(self.session.c[name] for name in SessionValidity.model_fields)).where(
            self.session.c.environment_id == self.environment_id,
            self.session.c.session_digest == digest,
        )
        if not restricted_locks:
            statement = statement.with_for_update(read=True)
        row = connection.execute(statement).mappings().one_or_none()
        if row is None:
            return None
        return SessionValidity.model_validate(
            {**row, "authentication_version": str(row["authentication_version"])}
        )

    def create_session(self, record: SessionRecord) -> None:
        self.rotate_session(record, None)

    def rotate_session(self, record: SessionRecord, previous_digest: str | None) -> None:
        if record.environment_id != self.environment_id:
            raise ValueError("会话与身份存储环境不符")
        values = {
            **record.model_dump(),
            "authentication_version": int(record.authentication_version),
        }
        with self.transaction() as connection:
            connection.execute(insert(self.session).values(**values))
            if previous_digest is not None:
                connection.execute(
                    update(self.session)
                    .where(
                        self.session.c.environment_id == self.environment_id,
                        self.session.c.session_digest == previous_digest,
                        self.session.c.revoked_at.is_(None),
                    )
                    .values(revoked_at=func.statement_timestamp())
                )
                connection.execute(
                    delete(self.scope).where(
                        self.scope.c.environment_id == self.environment_id,
                        self.scope.c.session_digest == previous_digest,
                    )
                )

    def revoke_session(self, digest: str) -> None:
        with self.transaction() as connection:
            connection.execute(
                update(self.session)
                .where(
                    self.session.c.environment_id == self.environment_id,
                    self.session.c.session_digest == digest,
                    self.session.c.revoked_at.is_(None),
                )
                .values(revoked_at=func.statement_timestamp())
            )
            connection.execute(
                delete(self.scope).where(
                    self.scope.c.environment_id == self.environment_id,
                    self.scope.c.session_digest == digest,
                )
            )

    def read_scope(self, digest: str) -> SessionScope | None:
        with self.transaction() as connection:
            return self.read_scope_in_transaction(connection, digest)

    def read_scope_in_transaction(self, connection: Connection, digest: str) -> SessionScope | None:
        row = (
            connection.execute(
                select(self.scope).where(
                    self.scope.c.environment_id == self.environment_id,
                    self.scope.c.session_digest == digest,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        return SessionScope.model_validate(
            {
                **{name: row[name] for name in SessionScope.model_fields},
                "scope_version": str(row["scope_version"]),
                "policy_version": str(row["policy_version"]),
            }
        )

    def select_scope(
        self,
        digest: str,
        principal_id: UUID,
        selection: SessionScopeSelectionInput,
        key: str,
        request_hash: str,
    ) -> None:
        previous_session = self.read_session(digest)
        if previous_session is None or previous_session.principal_id != principal_id:
            raise IdentityFailure(401, "SESSION_REVOKED", "当前会话已经失效")
        record = self.read_identity(previous_session.issuer, previous_session.subject)
        if record is None:
            raise IdentityFailure(401, "IDENTITY_CHANGED", "当前身份映射已经变化")
        session_scope = (self.session.c.environment_id == self.environment_id) & (
            self.session.c.session_digest == digest
        )
        scope_query = (self.scope.c.environment_id == self.environment_id) & (
            self.scope.c.session_digest == digest
        )
        command_query = (
            (self.command.c.environment_id == self.environment_id)
            & (self.command.c.organization_id == selection.organization_id)
            & (self.command.c.principal_id == principal_id)
            & (self.command.c.operation_id == "selectSessionScope")
            & (self.command.c.client_key == key)
        )
        with self.transaction() as connection:
            session_row = (
                connection.execute(select(self.session).where(session_scope).with_for_update())
                .mappings()
                .one_or_none()
            )
            if session_row is None:
                raise IdentityFailure(401, "SESSION_REVOKED", "当前会话已经失效")
            policy_version = connection.execute(
                select(self.principal.c.policy_version)
                .where(
                    self.principal.c.environment_id == self.environment_id,
                    self.principal.c.principal_id == principal_id,
                )
                .with_for_update(read=True)
            ).scalar_one_or_none()
            if policy_version != int(record.policy_version):
                raise IdentityFailure(
                    409,
                    "POLICY_VERSION_CONFLICT",
                    "当前策略版本已经变化",
                    RecoveryAction.READ_CURRENT,
                )
            session = SessionRecord.model_validate(
                {
                    **{name: session_row[name] for name in SessionRecord.model_fields},
                    "authentication_version": str(session_row["authentication_version"]),
                }
            )
            now = connection.execute(select(func.statement_timestamp())).scalar_one()
            expires_at = selection_expiry(record, session, selection, now)
            command = (
                connection.execute(select(self.command).where(command_query))
                .mappings()
                .one_or_none()
            )
            if command is not None:
                if command["request_hash"] != request_hash or command["session_digest"] != digest:
                    raise IdentityFailure(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "原请求标识对应不同内容或会话",
                        RecoveryAction.READ_CURRENT,
                    )
                return
            row = connection.execute(select(self.scope).where(scope_query)).mappings().one_or_none()
            scope = (
                None
                if row is None
                else SessionScope.model_validate(
                    {
                        **{name: row[name] for name in SessionScope.model_fields},
                        "scope_version": str(row["scope_version"]),
                        "policy_version": str(row["policy_version"]),
                    }
                )
            )
            if not scope_is_current(scope, record, now):
                scope = None
            verify_scope_version(scope, selection)
            selected = new_scope(selection, session_row["scope_version"] + 1, now, expires_at)
            values = {
                **selected.model_dump(),
                "session_digest": digest,
                "principal_id": principal_id,
                "scope_version": int(selected.scope_version),
                "policy_version": int(selected.policy_version),
            }
            connection.execute(delete(self.scope).where(scope_query))
            connection.execute(insert(self.scope).values(**values))
            connection.execute(
                update(self.session)
                .where(session_scope)
                .values(scope_version=int(selected.scope_version))
            )
            connection.execute(
                insert(self.command).values(
                    environment_id=self.environment_id,
                    organization_id=selection.organization_id,
                    principal_id=principal_id,
                    operation_id="selectSessionScope",
                    client_key=key,
                    session_digest=digest,
                    request_hash=request_hash,
                    result=selected.model_dump(mode="json"),
                )
            )

    def create_authorization(self, record: AuthorizationRecord) -> None:
        sealed = self.cipher.encrypt(record)
        with self.transaction() as connection:
            connection.execute(
                insert(self.authorization).values(
                    environment_id=self.environment_id,
                    state_digest=record.state_digest,
                    binding_digest=record.binding_digest,
                    key_version=sealed.key_version,
                    cipher_nonce=sealed.cipher_nonce,
                    ciphertext=sealed.ciphertext,
                    expires_at=record.expires_at,
                )
            )

    def consume_authorization(
        self, state_digest: str, binding_digest: str, now: datetime
    ) -> AuthorizationRecord | None:
        scope = (
            (self.authorization.c.environment_id == self.environment_id)
            & (self.authorization.c.state_digest == state_digest)
            & (self.authorization.c.binding_digest == binding_digest)
            & (self.authorization.c.expires_at > now)
            & (self.authorization.c.expires_at > func.statement_timestamp())
        )
        with self.transaction() as connection:
            row = (
                connection.execute(select(self.authorization).where(scope)).mappings().one_or_none()
            )
        if row is None:
            return None
        # 秘密服务读取及解密位于两个短事务之间。
        record = self.cipher.decrypt(
            state_digest,
            binding_digest,
            row["expires_at"],
            SealedAuthorization(row["key_version"], row["cipher_nonce"], row["ciphertext"]),
        )
        with self.transaction() as connection:
            consumed = connection.execute(
                delete(self.authorization)
                .where(
                    scope,
                    self.authorization.c.key_version == row["key_version"],
                    self.authorization.c.cipher_nonce == row["cipher_nonce"],
                    self.authorization.c.ciphertext == row["ciphertext"],
                )
                .returning(self.authorization.c.state_digest)
            ).scalar_one_or_none()
        return None if consumed is None else record
