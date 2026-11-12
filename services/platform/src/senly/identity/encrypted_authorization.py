import base64
import json
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, SecretStr

from senly.identity.models import AuthorizationRecord
from senly.identity.secrets import SecretAccessError, SecretProvider
from senly.identity.service import IdentityFailure


@dataclass(frozen=True)
class SealedAuthorization:
    key_version: UUID
    cipher_nonce: bytes = field(repr=False)
    ciphertext: bytes = field(repr=False)


class AuthorizationSecrets(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    nonce: SecretStr
    code_verifier: SecretStr


class AuthorizationCipher:
    def __init__(self, provider: SecretProvider, environment_id: UUID, key_ref: UUID) -> None:
        self.provider = provider
        self.environment_id = environment_id
        self.key_ref = key_ref
        self._resolve_key()

    def _resolve_key(self) -> tuple[UUID, bytes]:
        resolved = self.provider.resolve(
            self.key_ref, self.environment_id, "identity.authorization_encryption"
        )
        key = base64.b64decode(resolved.value.get_secret_value(), validate=True)
        if resolved.credential_ref != self.key_ref or len(key) != 32:
            raise SecretAccessError("授权关联需要有效的AES-256密钥引用")
        return resolved.version_id, key

    def _associated_data(
        self, state_digest: str, binding_digest: str, expires_at: datetime
    ) -> bytes:
        if expires_at.tzinfo is None or expires_at.utcoffset() is None:
            raise ValueError("授权关联期限需要明确时区")
        return json.dumps(
            [
                str(self.environment_id),
                state_digest,
                binding_digest,
                expires_at.astimezone(UTC).isoformat(),
            ],
            separators=(",", ":"),
        ).encode("utf-8")

    def encrypt(self, record: AuthorizationRecord) -> SealedAuthorization:
        version, key = self._resolve_key()
        nonce = secrets.token_bytes(12)
        plaintext = json.dumps(
            {
                "nonce": record.nonce.get_secret_value(),
                "code_verifier": record.code_verifier.get_secret_value(),
            },
            separators=(",", ":"),
        ).encode("utf-8")
        ciphertext = AESGCM(key).encrypt(
            nonce,
            plaintext,
            self._associated_data(record.state_digest, record.binding_digest, record.expires_at),
        )
        return SealedAuthorization(version, nonce, ciphertext)

    def decrypt(
        self,
        state_digest: str,
        binding_digest: str,
        expires_at: datetime,
        sealed: SealedAuthorization,
    ) -> AuthorizationRecord:
        version, key = self._resolve_key()
        if version != sealed.key_version:
            raise IdentityFailure(401, "AUTHORIZATION_KEY_CHANGED", "登录关联密钥版本已经变化")
        plaintext = AESGCM(key).decrypt(
            sealed.cipher_nonce,
            sealed.ciphertext,
            self._associated_data(state_digest, binding_digest, expires_at),
        )
        payload = AuthorizationSecrets.model_validate_json(plaintext)
        return AuthorizationRecord(
            state_digest=state_digest,
            binding_digest=binding_digest,
            expires_at=expires_at,
            nonce=payload.nonce,
            code_verifier=payload.code_verifier,
        )
