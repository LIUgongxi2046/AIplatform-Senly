import base64
import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from pydantic import BaseModel, ConfigDict, Field, JsonValue, SecretStr

from senly.contracts.workflow_models import WorkflowVariableName

FEISHU_MESSAGE_EVENT = "im.message.receive_v1"
type FeishuId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
type FeishuField = Literal["message_id", "chat_id", "chat_type", "message_type", "message_date"]


class FeishuMessageSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    app_id: FeishuId
    tenant_key: FeishuId
    encrypt_key_ref: UUID
    verification_token_ref: UUID
    input_fields: Annotated[dict[WorkflowVariableName, FeishuField], Field(max_length=100)]


class FeishuEncryptedBody(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    encrypt: SecretStr

    def decrypt(self, encrypt_key: str) -> bytes:
        ciphertext = base64.b64decode(self.encrypt.get_secret_value(), validate=True)
        if len(ciphertext) < 32 or len(ciphertext) % 16:
            raise ValueError("飞书加密正文格式无效")
        key = hashlib.sha256(encrypt_key.encode("utf-8")).digest()
        decryptor = Cipher(algorithms.AES(key), modes.CBC(ciphertext[:16])).decryptor()
        plaintext = decryptor.update(ciphertext[16:]) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(plaintext) + unpadder.finalize()


class FeishuChallenge(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    type: Literal["url_verification"]
    challenge: Annotated[str, Field(min_length=1, max_length=256)]
    token: SecretStr

    def verify(self, verification_token: str) -> None:
        if not hmac.compare_digest(
            self.token.get_secret_value().encode("utf-8"), verification_token.encode("utf-8"),
        ):
            raise ValueError("飞书地址校验请求无效")


class FeishuAcknowledgement(BaseModel):
    challenge: str | None = None


class FeishuHeader(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    event_id: FeishuId
    event_type: Literal["im.message.receive_v1"]
    app_id: FeishuId
    tenant_key: FeishuId


class FeishuMessage(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    message_id: FeishuId
    chat_id: FeishuId
    chat_type: FeishuId
    message_type: FeishuId
    create_time: Annotated[str, Field(pattern=r"^[0-9]{13}$")]


class FeishuMessageEvent(BaseModel):
    message: FeishuMessage


class FeishuMessageDelivery(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    schema_version: Literal["2.0"] = Field(alias="schema")
    header: FeishuHeader
    event: FeishuMessageEvent

    def variables(self, source: FeishuMessageSource) -> dict[str, JsonValue]:
        message = self.event.message
        message_date = datetime.fromtimestamp(int(message.create_time) // 1000, UTC).date()
        values: dict[FeishuField, JsonValue] = {
            "message_id": message.message_id, "chat_id": message.chat_id,
            "chat_type": message.chat_type, "message_type": message.message_type,
            "message_date": message_date.isoformat(),
        }
        return {name: values[field] for name, field in source.input_fields.items()}


def verify_feishu_signature(
    body: bytes, encrypt_key: str, timestamp: str, nonce: str, signature: str,
    window: timedelta,
) -> datetime:
    if (
        re.fullmatch(r"[0-9]{10,11}", timestamp) is None
        or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", nonce) is None
        or re.fullmatch(r"[a-f0-9]{64}", signature) is None
    ):
        raise PermissionError("飞书请求签名格式无效")
    sent_at = datetime.fromtimestamp(int(timestamp), UTC)
    if abs(datetime.now(UTC) - sent_at) > window:
        raise PermissionError("飞书请求超出签名有效时间")
    expected = hashlib.sha256((timestamp + nonce + encrypt_key).encode("utf-8") + body)
    if not hmac.compare_digest(expected.hexdigest(), signature):
        raise PermissionError("飞书请求签名无效")
    return sent_at
