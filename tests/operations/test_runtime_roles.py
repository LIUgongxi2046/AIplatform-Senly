import base64
import hashlib
import os
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from senly.contracts.core_models import Kind, PrincipalView
from senly.identity.encrypted_authorization import AuthorizationCipher
from senly.identity.models import (
    IdentityRecord,
    ResourceGrant,
    ScopedMembership,
    SessionRecord,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError

from deploy.database import ManagedPostgres, create_runtime_roles, require_success
from deploy.evidence import RecordedCommand, record_command

SESSION_COLUMNS = (
    "environment_id",
    "session_digest",
    "principal_id",
    "authentication_version",
    "expires_at",
    "revoked_at",
)
REVOKED_TOKEN_COLUMNS = ("environment_id", "issuer", "token_digest")
SESSION_SCOPE_COLUMNS = (
    "environment_id",
    "session_digest",
    "principal_id",
    "scope_id",
    "scope_version",
    "organization_id",
    "membership_id",
    "position_id",
    "purpose",
    "policy_version",
    "selected_at",
    "expires_at",
)
LOCK_FUNCTIONS = (
    "identity.lock_principal(uuid,uuid)",
    "identity.lock_external_identity(uuid,text,text)",
    "identity.lock_session(uuid,text)",
    "identity.lock_token_revocation(uuid,text,text)",
)


def column_privilege(role: str, table: str, column: str) -> str:
    return f"SELECT has_column_privilege('{role}','identity.{table}','{column}','SELECT')"


def function_privilege(role: str, function: str) -> str:
    return f"SELECT has_function_privilege('{role}','{function}','EXECUTE')"


def identity_record(environment_id: UUID) -> IdentityRecord:
    now = datetime.now(UTC)
    organization_id = uuid4()
    return IdentityRecord(
        environment_id=environment_id,
        issuer="https://iam.localhost",
        subject=str(uuid4()),
        principal=PrincipalView(
            principal_id=uuid4(), kind=Kind.EMPLOYEE, display_name="模拟员工", status="Active"
        ),
        enabled=True,
        authentication_version="1",
        tokens_valid_after=now - timedelta(days=1),
        allowed_client_ids=("senly-web-simulation",),
        memberships=(
            ScopedMembership(
                environment_id=environment_id,
                organization_id=organization_id,
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
            ),
        ),
        grants=(
            ResourceGrant(
                environment_id=environment_id,
                organization_id=organization_id,
                resource_id=uuid4(),
                action="knowledge.read",
                purpose="模拟知识查询",
                grant_id=uuid4(),
                approval_ref=uuid4(),
                valid_from=now - timedelta(days=1),
                valid_until=now + timedelta(days=1),
                revoked_at=None,
            ),
        ),
        policy_version="1",
        service_ownership=None,
        delegations=(),
    )


def assert_identity_service_privileges(connection: Connection, role: str) -> None:
    function = "identity.lock_token_revocation(uuid,text,text)"
    assert connection.scalar(text(function_privilege(role, function))), role
    assert connection.scalar(text(column_privilege(role, "session", "csrf_digest"))), role


def assert_domain_privileges(connection: Connection, role: str) -> None:
    for column in SESSION_COLUMNS:
        assert connection.scalar(text(column_privilege(role, "session", column))), (
            role,
            column,
        )
    assert not connection.scalar(text(column_privilege(role, "session", "csrf_digest")))
    for column in REVOKED_TOKEN_COLUMNS:
        assert connection.scalar(text(column_privilege(role, "revoked_token", column))), (
            role,
            column,
        )
    for function in LOCK_FUNCTIONS:
        assert connection.scalar(text(function_privilege(role, function))), (role, function)


def assert_session_scope_privileges(connection: Connection, role: str) -> None:
    for column in SESSION_SCOPE_COLUMNS:
        assert connection.scalar(text(column_privilege(role, "session_scope", column))), (
            role,
            column,
        )


def identity_store(engine: Engine, environment_id: UUID) -> PostgresIdentityStore:
    key = SecretVersion(
        credential_ref=uuid4(),
        version_id=uuid4(),
        environment_id=environment_id,
        consumer_ids=frozenset({uuid4()}),
        purpose="identity.authorization_encryption",
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        valid_until=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
        value=SecretStr(base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")),
    )
    provider = SimulatedSecretProvider(next(iter(key.consumer_ids)), (key,))
    cipher = AuthorizationCipher(provider, environment_id, key.credential_ref)
    return PostgresIdentityStore(engine, environment_id, cipher)


def session_record(identity: IdentityRecord) -> SessionRecord:
    now = datetime.now(UTC)
    return SessionRecord(
        environment_id=identity.environment_id,
        session_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        csrf_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        principal_id=identity.principal.principal_id,
        issuer=identity.issuer,
        subject=identity.subject,
        client_id=identity.allowed_client_ids[0],
        authentication_version=identity.authentication_version,
        created_at=now,
        expires_at=now + timedelta(minutes=15),
        revoked_at=None,
    )


@pytest.mark.integration
def test_runtime_roles_accept_current_credential_locks(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ)
    environment["LC_ALL"] = "C"

    def record(name: str, command: tuple[str, ...]) -> RecordedCommand:
        return record_command(root, tmp_path, name, command, environment)

    database = ManagedPostgres(root, tmp_path, uuid4(), record)
    try:
        database.start()
        admin_url = database.url(database.admin).render_as_string(hide_password=False)
        environment["SENLY_DATABASE_URL"] = admin_url
        require_success(record("migrate", (sys.executable, "-m", "alembic", "upgrade", "head")))
        environment["PGHOST"] = str(database.socket)
        environment["PGPORT"] = str(database.port)
        environment["PGUSER"] = database.admin
        environment["PGDATABASE"] = database.database_name
        engine = create_engine(admin_url, hide_parameters=True)
        try:
            with pytest.raises(ValueError, match="不属于登记的独立验证实例"):
                create_runtime_roles(engine, "senly_unregistered_database")
            with engine.connect() as connection:
                for role in (
                    "senly_fr30_cases",
                    "senly_fr31_content",
                    "senly_c03_runtime",
                    "senly_fr07_gateway",
                ):
                    created = text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=:role)")
                    assert not connection.scalar(created, {"role": role}), role
            create_runtime_roles(engine, database.database_name)
            with engine.connect() as connection:
                for identity_role in ("senly_c08_identity", "senly_fr12_identity"):
                    assert_identity_service_privileges(connection, identity_role)
                for domain_role in ("senly_fr31_content", "senly_fr30_cases", "senly_fr07_gateway"):
                    assert_domain_privileges(connection, domain_role)
                assert_session_scope_privileges(connection, "senly_fr07_gateway")
                for table in (
                    "content.source_revision",
                    "content.source_current",
                    "content.source_license",
                    "content.retention_rule",
                    "content.source_acl",
                ):
                    assert connection.scalar(
                        text(f"SELECT has_table_privilege('senly_fr31_content','{table}','SELECT')")
                    ), table
                for table in (
                    "runtime.run",
                    "runtime.step",
                    "runtime.job",
                    "runtime.wait",
                    "runtime.result",
                ):
                    assert connection.scalar(
                        text(f"SELECT has_table_privilege('senly_fr31_content','{table}','SELECT')")
                    ), table
                assert connection.scalar(
                    text(
                        "SELECT has_table_privilege('senly_fr31_content',"
                        "'content.upload_session','SELECT,INSERT,UPDATE')"
                    )
                )
                attributes = connection.execute(
                    text(
                        "SELECT rolsuper, rolbypassrls FROM pg_roles "
                        "WHERE rolname='senly_fr07_gateway'"
                    )
                ).one()
                assert attributes == (False, False)
                content_attributes = connection.execute(
                    text(
                        "SELECT rolsuper, rolbypassrls FROM pg_roles "
                        "WHERE rolname='senly_fr31_content'"
                    )
                ).one()
                assert content_attributes == (False, False)
                case_table = text(
                    "SELECT has_table_privilege('senly_fr30_cases',"
                    "'cases.business_case','SELECT,INSERT,UPDATE')"
                )
                assert connection.scalar(case_table)
                case_delete = text(
                    "SELECT has_table_privilege('senly_fr30_cases','cases.business_case','DELETE')"
                )
                assert not connection.scalar(case_delete)
        finally:
            engine.dispose()
        for identity_role in ("senly_c08_identity", "senly_fr12_identity"):
            role_engine = create_engine(
                database.url(identity_role).render_as_string(hide_password=False),
                hide_parameters=True,
            )
            try:
                identity = identity_record(uuid4())
                store = identity_store(role_engine, identity.environment_id)
                store.put_identity(identity)
                current = session_record(identity)
                store.create_session(current)
                assert store.read_session(current.session_digest) == current
                token_id = secrets.token_urlsafe(32)
                store.revoke_token(identity.issuer, token_id)
                store.revoke_token(identity.issuer, token_id)
                assert store.is_token_revoked(identity.issuer, token_id)
                with store.transaction() as connection:
                    assert store.is_token_revoked_in_transaction(
                        connection, identity.issuer, token_id
                    )
            finally:
                role_engine.dispose()
        content_engine = create_engine(
            database.url("senly_fr31_content").render_as_string(hide_password=False),
            hide_parameters=True,
        )
        try:
            with content_engine.connect() as connection:
                environment_id = str(uuid4())
                connection.execute(
                    text("SELECT set_config('senly.environment_id', :scope, false)"),
                    {"scope": environment_id},
                )
                assert connection.scalar(text("SELECT count(*) FROM identity.session")) == 0
                assert connection.scalar(text("SELECT count(*) FROM identity.revoked_token")) == 0
                assert not connection.scalar(
                    text("SELECT identity.lock_principal(:environment,:principal)"),
                    {"environment": environment_id, "principal": str(uuid4())},
                )
                assert not connection.scalar(
                    text("SELECT identity.lock_external_identity(:environment,:issuer,:id)"),
                    {
                        "environment": environment_id,
                        "issuer": "https://iam.localhost",
                        "id": str(uuid4()),
                    },
                )
                assert not connection.scalar(
                    text("SELECT identity.lock_session(:environment,:session)"),
                    {"environment": environment_id, "session": "0" * 64},
                )
                connection.execute(
                    text("SELECT identity.lock_token_revocation(:environment,:issuer,:digest)"),
                    {
                        "environment": environment_id,
                        "issuer": "https://iam.localhost",
                        "digest": "0" * 64,
                    },
                )
                with pytest.raises(DBAPIError, match="permission denied"):
                    connection.execute(text("SELECT csrf_digest FROM identity.session"))
        finally:
            content_engine.dispose()
        cases_engine = create_engine(
            database.url("senly_fr30_cases").render_as_string(hide_password=False),
            hide_parameters=True,
        )
        try:
            with cases_engine.connect() as connection:
                connection.execute(
                    text("SELECT set_config('senly.environment_id', :scope, false)"),
                    {"scope": str(uuid4())},
                )
                session_count = connection.scalar(
                    text(
                        "SELECT count(*) FROM identity.session "
                        "WHERE environment_id=current_setting('senly.environment_id')::uuid"
                    )
                )
                assert session_count == 0
                with pytest.raises(DBAPIError, match="permission denied"):
                    connection.execute(text("SELECT csrf_digest FROM identity.session"))
        finally:
            cases_engine.dispose()
        gateway_engine = create_engine(
            database.url("senly_fr07_gateway").render_as_string(hide_password=False),
            hide_parameters=True,
        )
        try:
            with gateway_engine.connect() as connection:
                environment_id = str(uuid4())
                connection.execute(
                    text("SELECT set_config('senly.environment_id', :scope, false)"),
                    {"scope": environment_id},
                )
                assert (
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM identity.session_scope "
                            "WHERE environment_id=current_setting('senly.environment_id')::uuid"
                        )
                    )
                    == 0
                )
                scope_columns = ", ".join(SESSION_SCOPE_COLUMNS)
                connection.execute(text(f"SELECT {scope_columns} FROM identity.session_scope"))
                assert not connection.scalar(
                    text("SELECT identity.lock_principal(:environment,:principal)"),
                    {"environment": environment_id, "principal": str(uuid4())},
                )
                connection.execute(
                    text("SELECT identity.lock_token_revocation(:environment,:issuer,:digest)"),
                    {
                        "environment": environment_id,
                        "issuer": "https://iam.localhost",
                        "digest": "0" * 64,
                    },
                )
                with pytest.raises(DBAPIError, match="permission denied"):
                    connection.execute(text("SELECT csrf_digest FROM identity.session"))
        finally:
            gateway_engine.dispose()
    finally:
        database.stop()
