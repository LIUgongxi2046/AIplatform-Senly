import base64
import hashlib
import os
import secrets
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from senly.contracts.core_models import Kind, PrincipalView
from senly.identity.encrypted_authorization import AuthorizationCipher
from senly.identity.models import (
    AuthorizationRecord,
    IdentityRecord,
    ResourceGrant,
    ScopedMembership,
    SessionRecord,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError


@pytest.fixture
def engine() -> Iterator[Engine]:
    database = create_engine(os.environ["SENLY_IDENTITY_DATABASE_URL"], hide_parameters=True)
    yield database
    database.dispose()


@pytest.fixture
def identity() -> IdentityRecord:
    now = datetime.now(UTC)
    environment_id = uuid4()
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


@pytest.fixture
def store(engine: Engine, identity: IdentityRecord) -> PostgresIdentityStore:
    key = SecretVersion(
        credential_ref=uuid4(),
        version_id=uuid4(),
        environment_id=identity.environment_id,
        consumer_ids=frozenset({uuid4()}),
        purpose="identity.authorization_encryption",
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        valid_until=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
        value=SecretStr(base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")),
    )
    provider = SimulatedSecretProvider(next(iter(key.consumer_ids)), (key,))
    cipher = AuthorizationCipher(provider, identity.environment_id, key.credential_ref)
    return PostgresIdentityStore(engine, identity.environment_id, cipher)


def session(identity: IdentityRecord) -> SessionRecord:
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


def authorization() -> AuthorizationRecord:
    return AuthorizationRecord(
        state_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        binding_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        nonce=SecretStr(secrets.token_urlsafe(32)),
        code_verifier=SecretStr(secrets.token_urlsafe(48)),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_ac_c04_postgres_identity_survives_reconnection(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    store.engine.dispose()
    reconnected = PostgresIdentityStore(store.engine, store.environment_id, store.cipher)
    assert reconnected.read_identity(identity.issuer, identity.subject) == identity


def test_ac_c04_policy_updates_are_current_and_reject_old_versions(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    replacement = identity.model_copy(
        update={"policy_version": "2", "grants": (), "enabled": False}
    )
    store.put_identity(replacement)
    assert store.read_identity(identity.issuer, identity.subject) == replacement
    with pytest.raises(ValueError, match="policy_version"):
        store.put_identity(identity)
    assert store.read_identity(identity.issuer, identity.subject) == replacement


def test_ac_c04_session_rotation_is_persistent_and_atomic(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    previous = session(identity)
    current = session(identity)
    store.create_session(previous)
    store.rotate_session(current, previous.session_digest)
    store.engine.dispose()
    old = store.read_session(previous.session_digest)
    assert old is not None and old.revoked_at is not None
    assert store.read_session(current.session_digest) == current
    store.revoke_session(current.session_digest)
    revoked = store.read_session(current.session_digest)
    assert revoked is not None and revoked.revoked_at is not None


def test_ac_c04_failed_rotation_preserves_previous_session(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    previous = session(identity)
    store.create_session(previous)
    invalid = session(identity).model_copy(update={"principal_id": uuid4()})
    with pytest.raises(IntegrityError):
        store.rotate_session(invalid, previous.session_digest)
    assert store.read_session(previous.session_digest) == previous


def test_ac_c04_token_revocation_is_persistent_without_raw_token_id(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    token_id = secrets.token_urlsafe(32)
    assert store.is_token_revoked(identity.issuer, token_id) is False
    store.revoke_token(identity.issuer, token_id)
    store.revoke_token(identity.issuer, token_id)
    store.engine.dispose()
    assert store.is_token_revoked(identity.issuer, token_id)
    with store.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :scope, true)"),
            {"scope": str(identity.environment_id)},
        )
        digest = connection.execute(
            text("SELECT token_digest FROM identity.revoked_token WHERE issuer=:issuer"),
            {"issuer": identity.issuer},
        ).scalar_one()
    assert digest == hashlib.sha256(token_id.encode()).hexdigest()


def test_ac_c04_authorization_is_encrypted_and_consumed_once(
    store: PostgresIdentityStore,
) -> None:
    record = authorization()
    store.create_authorization(record)
    with store.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :scope, true)"),
            {"scope": str(store.environment_id)},
        )
        ciphertext = connection.execute(
            text(
                "SELECT ciphertext FROM identity.authorization_request WHERE state_digest=:digest"
            ),
            {"digest": record.state_digest},
        ).scalar_one()
    nonce_is_encrypted = record.nonce.get_secret_value().encode() not in ciphertext
    verifier_is_encrypted = record.code_verifier.get_secret_value().encode() not in ciphertext
    assert nonce_is_encrypted and verifier_is_encrypted
    assert store.consume_authorization(record.state_digest, "0" * 64, datetime.now(UTC)) is None
    store.engine.dispose()
    restored = store.consume_authorization(
        record.state_digest, record.binding_digest, datetime.now(UTC)
    )
    assert restored == record
    assert (
        store.consume_authorization(record.state_digest, record.binding_digest, datetime.now(UTC))
        is None
    )


def test_ac_c04_concurrent_authorization_has_one_consumer(store: PostgresIdentityStore) -> None:
    record = authorization()
    store.create_authorization(record)
    barrier = Barrier(2)

    def consume() -> AuthorizationRecord | None:
        barrier.wait()
        return store.consume_authorization(
            record.state_digest, record.binding_digest, datetime.now(UTC)
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(consume) for _ in range(2)]
        results = [future.result() for future in futures]
    assert sum(item is not None for item in results) == 1


def test_ac_c04_expired_authorization_remains_unconsumed(store: PostgresIdentityStore) -> None:
    record = authorization().model_copy(
        update={"expires_at": datetime.now(UTC) - timedelta(seconds=1)}
    )
    store.create_authorization(record)
    assert (
        store.consume_authorization(record.state_digest, record.binding_digest, datetime.now(UTC))
        is None
    )


def test_ac_c04_environment_rls_and_connection_scope_are_enforced(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    with store.engine.begin() as connection:
        assert connection.execute(text("SELECT count(*) FROM identity.principal")).scalar_one() == 0
        connection.execute(
            text("SELECT set_config('senly.environment_id', :scope, true)"),
            {"scope": str(uuid4())},
        )
        assert connection.execute(text("SELECT count(*) FROM identity.principal")).scalar_one() == 0
    assert store.read_identity(identity.issuer, identity.subject) == identity
    with pytest.raises(ValueError, match="环境"):
        store.put_identity(identity.model_copy(update={"environment_id": uuid4()}))


def test_ac_c04_membership_replacement_is_atomic(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    invalid = identity.model_copy(
        update={"policy_version": "2", "memberships": identity.memberships + identity.memberships}
    )
    with pytest.raises(IntegrityError):
        store.put_identity(invalid)
    assert store.read_identity(identity.issuer, identity.subject) == identity


def test_fr14_external_identity_reads_current_stable_principal(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    alias = "SIMULATED-external-" + str(uuid4())
    with store.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :scope, true)"),
            {"scope": str(identity.environment_id)},
        )
        connection.execute(
            text(
                "INSERT INTO identity.external_identity "
                "(environment_id,issuer,external_subject,principal_id,enabled) "
                "VALUES (:environment_id,:issuer,:subject,:principal_id,true)"
            ),
            {
                "environment_id": identity.environment_id,
                "issuer": identity.issuer,
                "subject": alias,
                "principal_id": identity.principal.principal_id,
            },
        )
    expected = identity.model_copy(update={"subject": alias})
    assert store.read_identity(identity.issuer, alias) == expected
    original_session = session(expected)
    store.create_session(original_session)
    store.engine.dispose()
    assert store.read_session(original_session.session_digest) == original_session
    replacement = identity.model_copy(update={"policy_version": "2", "grants": ()})
    store.put_identity(replacement)
    assert store.read_identity(identity.issuer, alias) == replacement.model_copy(
        update={"subject": alias}
    )
    assert (
        store.read_principal(identity.environment_id, identity.principal.principal_id)
        == replacement
    )
    assert store.read_session(original_session.session_digest) == original_session


def test_fr14_disabled_external_identity_preserves_other_login_and_historical_session(
    store: PostgresIdentityStore, identity: IdentityRecord
) -> None:
    store.put_identity(identity)
    original_session = session(identity)
    store.create_session(original_session)
    with store.engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('senly.environment_id', :scope, true)"),
            {"scope": str(identity.environment_id)},
        )
        connection.execute(
            text(
                "UPDATE identity.external_identity SET enabled=false,version=version+1 "
                "WHERE environment_id=:environment_id AND issuer=:issuer "
                "AND external_subject=:subject"
            ),
            {
                "environment_id": identity.environment_id,
                "issuer": identity.issuer,
                "subject": identity.subject,
            },
        )
    assert store.read_identity(identity.issuer, identity.subject) == identity.model_copy(
        update={"enabled": False}
    )
    assert (
        store.read_principal(identity.environment_id, identity.principal.principal_id) == identity
    )
    assert store.read_session(original_session.session_digest) == original_session
