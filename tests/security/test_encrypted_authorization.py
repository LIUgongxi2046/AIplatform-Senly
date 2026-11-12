import base64
import hashlib
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from senly.identity.encrypted_authorization import AuthorizationCipher
from senly.identity.models import AuthorizationRecord
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.service import IdentityFailure


@pytest.fixture
def authorization() -> AuthorizationRecord:
    return AuthorizationRecord(
        state_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        binding_digest=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        nonce=SecretStr(secrets.token_urlsafe(32)),
        code_verifier=SecretStr(secrets.token_urlsafe(48)),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


@pytest.fixture
def key_version() -> SecretVersion:
    return SecretVersion(
        credential_ref=uuid4(),
        version_id=uuid4(),
        environment_id=uuid4(),
        consumer_ids=frozenset({uuid4()}),
        purpose="identity.authorization_encryption",
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        valid_until=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
        value=SecretStr(base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")),
    )


def test_ac_c04_authorization_secrets_are_authenticated_and_encrypted(
    authorization: AuthorizationRecord, key_version: SecretVersion
) -> None:
    provider = SimulatedSecretProvider(next(iter(key_version.consumer_ids)), (key_version,))
    cipher = AuthorizationCipher(provider, key_version.environment_id, key_version.credential_ref)
    sealed = cipher.encrypt(authorization)
    assert len(sealed.cipher_nonce) == 12
    nonce_is_encrypted = authorization.nonce.get_secret_value().encode() not in sealed.ciphertext
    verifier_is_encrypted = (
        authorization.code_verifier.get_secret_value().encode() not in sealed.ciphertext
    )
    assert nonce_is_encrypted
    assert verifier_is_encrypted
    restored = cipher.decrypt(
        authorization.state_digest, authorization.binding_digest, authorization.expires_at, sealed
    )
    assert restored == authorization
    assert cipher.encrypt(authorization).cipher_nonce != sealed.cipher_nonce


@pytest.mark.parametrize("change", ["binding", "ciphertext"])
def test_ac_c04_encrypted_authorization_rejects_changed_scope_or_content(
    authorization: AuthorizationRecord, key_version: SecretVersion, change: str
) -> None:
    provider = SimulatedSecretProvider(next(iter(key_version.consumer_ids)), (key_version,))
    cipher = AuthorizationCipher(provider, key_version.environment_id, key_version.credential_ref)
    sealed = cipher.encrypt(authorization)
    binding = authorization.binding_digest
    if change == "binding":
        binding = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    else:
        sealed = replace(
            sealed, ciphertext=bytes([sealed.ciphertext[0] ^ 1]) + sealed.ciphertext[1:]
        )
    with pytest.raises(InvalidTag):
        cipher.decrypt(authorization.state_digest, binding, authorization.expires_at, sealed)


def test_ac_c04_authorization_key_rotation_requires_new_login_state(
    authorization: AuthorizationRecord, key_version: SecretVersion
) -> None:
    provider = SimulatedSecretProvider(next(iter(key_version.consumer_ids)), (key_version,))
    cipher = AuthorizationCipher(provider, key_version.environment_id, key_version.credential_ref)
    sealed = cipher.encrypt(authorization)
    replacement = key_version.model_copy(
        update={
            "version_id": uuid4(),
            "value": SecretStr(
                base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")
            ),
        }
    )
    provider.rotate(key_version.version_id, replacement)
    with pytest.raises(IdentityFailure, match="密钥版本"):
        cipher.decrypt(
            authorization.state_digest,
            authorization.binding_digest,
            authorization.expires_at,
            sealed,
        )
