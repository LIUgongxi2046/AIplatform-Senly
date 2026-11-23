import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID
from xml.etree.ElementTree import Element

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from defusedxml.ElementTree import fromstring
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from senly.contracts.workflow_models import WorkflowVariableName

WECOM_MESSAGE_EVENT = "message"
WECOM_APPROVAL_EVENT = "审批完成"
type CorpId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
type AgentId = Annotated[int, Field(gt=0, le=2147483647)]
type ApprovalTemplateId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
type WeComTimestamp = Annotated[str, Field(pattern=r"^[0-9]{10,11}$")]
type WeComField = Literal["message_id", "agent_id", "message_type", "message_date"]
type WeComApprovalField = Literal[
    "approval_number", "template_id", "approval_status", "approval_date", "submitted_date",
]


class WeComSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    corp_id: CorpId
    agent_id: AgentId
    encrypt_key_ref: UUID
    token_ref: UUID


class WeComMessageSource(WeComSource):
    input_fields: Annotated[dict[WorkflowVariableName, WeComField], Field(max_length=100)]


class WeComApprovalSource(WeComSource):
    template_id: ApprovalTemplateId
    input_fields: Annotated[dict[WorkflowVariableName, WeComApprovalField], Field(max_length=100)]


class WeComSignature(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    msg_signature: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    timestamp: WeComTimestamp
    nonce: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class WeComChallengeQuery(WeComSignature):
    echostr: Annotated[str, Field(min_length=1, max_length=1024)]


@dataclass(frozen=True, repr=False)
class WeComCredentials:
    key: bytes
    token: str

    @classmethod
    def from_values(cls, encoding_key: str, token: str) -> "WeComCredentials":
        if re.fullmatch(r"[A-Za-z0-9+/]{43}", encoding_key) is None:
            raise ValueError("企业微信加密密钥格式无效")
        if re.fullmatch(r"[A-Za-z0-9]{1,32}", token) is None:
            raise ValueError("企业微信验签凭证格式无效")
        key = base64.b64decode(encoding_key + "=", validate=True)
        return cls(key, token)

    def open(
        self, ciphertext: str, signature: WeComSignature, corp_id: str, window: timedelta,
    ) -> tuple[bytes, datetime]:
        sent_at = datetime.fromtimestamp(int(signature.timestamp), UTC)
        if abs(datetime.now(UTC) - sent_at) > window:
            raise PermissionError("企业微信请求超出签名有效时间")
        signed = "".join(sorted((self.token, signature.timestamp, signature.nonce, ciphertext)))
        expected = hashlib.sha1(signed.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(expected, signature.msg_signature):
            raise PermissionError("企业微信请求签名无效")
        data = base64.b64decode(ciphertext, validate=True)
        if not data or len(data) % 32:
            raise ValueError("企业微信密文格式无效")
        decryptor = Cipher(algorithms.AES(self.key), modes.CBC(self.key[:16])).decryptor()
        decrypted = decryptor.update(data) + decryptor.finalize()
        unpadder = padding.PKCS7(256).unpadder()
        frame = unpadder.update(decrypted) + unpadder.finalize()
        end = 20 + int.from_bytes(frame[16:20], "big")
        if end <= 20 or end >= len(frame):
            raise ValueError("企业微信解密正文长度无效")
        if frame[end:] != corp_id.encode("utf-8"):
            raise PermissionError("企业微信密文接收方与登记企业不一致")
        return frame[20:end], sent_at


def wecom_xml(body: bytes) -> Element:
    root = fromstring(body, forbid_dtd=True)
    if root.tag != "xml":
        raise ValueError("企业微信消息根元素无效")
    return root


def wecom_field(root: Element, name: str) -> str:
    nodes = root.findall(name)
    if len(nodes) != 1 or len(nodes[0]) or not nodes[0].text:
        raise ValueError("企业微信消息缺少唯一字段 " + name)
    return nodes[0].text


class WeComMessage(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    corp_id: CorpId
    agent_id: AgentId
    message_id: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,19}$")]
    message_type: Literal["text", "image", "voice", "video", "location", "link"]
    created_at: WeComTimestamp

    @classmethod
    def from_xml(cls, body: bytes) -> "WeComMessage":
        root = wecom_xml(body)
        return cls.model_validate({
            "corp_id": wecom_field(root, "ToUserName"),
            "agent_id": wecom_field(root, "AgentID"),
            "message_id": wecom_field(root, "MsgId"),
            "message_type": wecom_field(root, "MsgType"),
            "created_at": wecom_field(root, "CreateTime"),
        })

    def variables(self, source: WeComMessageSource) -> dict[str, JsonValue]:
        created = datetime.fromtimestamp(int(self.created_at), UTC)
        fields: dict[WeComField, JsonValue] = {
            "message_id": self.message_id, "agent_id": str(self.agent_id),
            "message_type": self.message_type, "message_date": created.date().isoformat(),
        }
        return {name: fields[field] for name, field in source.input_fields.items()}


class WeComApprovalNotice(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    corp_id: CorpId
    agent_id: AgentId
    sender: Literal["sys"]
    message_type: Literal["event"]
    event_name: Literal["sys_approval_change"]
    created_at: WeComTimestamp
    approval_number: Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]
    template_id: ApprovalTemplateId
    approval_status: Annotated[str, Field(pattern=r"^[1-9][0-9]?$")]
    change_event: Annotated[str, Field(pattern=r"^[1-9][0-9]?$")]
    submitted_at: WeComTimestamp

    @classmethod
    def from_xml(cls, body: bytes) -> "WeComApprovalNotice":
        root = wecom_xml(body)
        approvals = root.findall("ApprovalInfo")
        if len(approvals) != 1:
            raise ValueError("企业微信通知缺少唯一审批信息")
        approval = approvals[0]
        return cls.model_validate({
            "corp_id": wecom_field(root, "ToUserName"), "agent_id": wecom_field(root, "AgentID"),
            "sender": wecom_field(root, "FromUserName"),
            "message_type": wecom_field(root, "MsgType"), "event_name": wecom_field(root, "Event"),
            "created_at": wecom_field(root, "CreateTime"),
            "approval_number": wecom_field(approval, "SpNo"),
            "template_id": wecom_field(approval, "TemplateId"),
            "approval_status": wecom_field(approval, "SpStatus"),
            "change_event": wecom_field(approval, "StatuChangeEvent"),
            "submitted_at": wecom_field(approval, "ApplyTime"),
        })

    def variables(self, source: WeComApprovalSource) -> dict[str, JsonValue]:
        created = datetime.fromtimestamp(int(self.created_at), UTC).date()
        submitted = datetime.fromtimestamp(int(self.submitted_at), UTC).date()
        fields: dict[WeComApprovalField, JsonValue] = {
            "approval_number": self.approval_number, "template_id": self.template_id,
            "approval_status": int(self.approval_status), "approval_date": created.isoformat(),
            "submitted_date": submitted.isoformat(),
        }
        return {name: fields[field] for name, field in source.input_fields.items()}
