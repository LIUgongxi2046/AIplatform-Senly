import base64
import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from secrets import token_bytes
from uuid import UUID, uuid4, uuid5
from xml.etree.ElementTree import Element, ParseError, SubElement, tostring

import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi import FastAPI
from httpx2 import Client, Response
from senly.catalog.launch import PublishedWorkflowWorker
from senly.identity.secrets import SecretVersion
from senly.runtime.admission import SCHEMA_DEBUG_NODE
from senly.runtime.errors import IdempotencyConflict
from senly.runtime.trigger_events import PluginEvent
from sqlalchemy import text
from starlette.testclient import TestClient

from tests.acceptance.published_recovery import ProviderRecovery


def xml(fields: dict[str, str]) -> bytes:
    root = Element("xml")
    for name, value in fields.items():
        SubElement(root, name).text = value
    return tostring(root, encoding="utf-8")


def encrypt_wecom(content: bytes, key: bytes, receiver: str) -> str:
    frame = token_bytes(16) + len(content).to_bytes(4, "big") + content + receiver.encode()
    padder = padding.PKCS7(256).padder()
    padded = padder.update(frame) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(key[:16])).encryptor()
    return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode()


def sign_wecom(encrypted: str, token: str, age: int = 0) -> dict[str, str]:
    timestamp = str(int(datetime.now(UTC).timestamp()) - age)
    nonce = str(uuid4().int)
    material = "".join(sorted((token, timestamp, nonce, encrypted)))
    return {"msg_signature": hashlib.sha1(material.encode()).hexdigest(),
            "timestamp": timestamp, "nonce": nonce}


def assert_wecom_delivery(
    configured_app: Callable[[], FastAPI], client: TestClient, employee_headers: dict[str, str],
    credentials: tuple[SecretVersion, SecretVersion], recovery: ProviderRecovery,
    worker: PublishedWorkflowWorker, *, deployment_only: bool = False,
) -> tuple[UUID | None, Callable[[Client, bool], Response]]:
    endpoint = f"/api/v1/triggers/{recovery.trigger_id}/wecom"
    environment_id = recovery.environment.settings.environment_id
    key = base64.b64decode(credentials[0].value.get_secret_value() + "=")
    token = credentials[1].value.get_secret_value()
    corp_id, agent_id = "ww_simulated", "1000002"

    def encrypt(content: bytes, receiver: str = corp_id) -> str:
        return encrypt_wecom(content, key, receiver)

    def sign(encrypted: str, age: int = 0) -> dict[str, str]:
        return sign_wecom(encrypted, token, age)

    created = datetime(2026, 11, 29, 18, 30, tzinfo=UTC)
    input_fields = {
        "ToUserName": corp_id, "FromUserName": "SIMULATED", "AgentID": agent_id,
        "CreateTime": str(int(created.timestamp())),
    }
    extensions = {
        "text": {"Content": "SIMULATED 日报"},
        "image": {"PicUrl": "https://example.invalid/report", "MediaId": "SIMULATED-image"},
        "voice": {"MediaId": "SIMULATED-voice", "Format": "amr"},
        "video": {"MediaId": "SIMULATED-video", "ThumbMediaId": "SIMULATED-thumb"},
        "location": {"Location_X": "23.134", "Location_Y": "113.358", "Scale": "20",
                     "Label": "SIMULATED 门店", "AppType": "wxwork"},
        "link": {"Title": "SIMULATED 日报", "Description": "SIMULATED 来源",
                 "Url": "https://example.invalid/report"},
    }
    messages = [{**input_fields, **extension, "MsgType": kind, "MsgId": str(9000 + index)}
                for index, (kind, extension) in enumerate(extensions.items(), 1)]

    def post(target: Client, encrypted: str, **query: str) -> Response:
        return target.post(endpoint, content=xml({"ToUserName": corp_id, "AgentID": agent_id,
                                                  "Encrypt": encrypted}),
                           params=query, headers={"Content-Type": "application/xml"})

    def replay(target: Client, new_event: bool) -> Response:
        message = messages[-1]
        if new_event:
            message = {**message, "MsgId": "9900"}
        encrypted = encrypt(xml(message))
        return post(target, encrypted, **sign(encrypted))

    if deployment_only:
        return None, replay

    with TestClient(configured_app()) as configured:
        challenge = b"SIMULATED_403716060"
        wrong_receiver = encrypt(challenge, "ww_other")
        with pytest.raises(PermissionError, match="密文接收方"):
            configured.get(endpoint, params={"echostr": wrong_receiver, **sign(wrong_receiver)})
        first = encrypt(xml(messages[0]))
        with pytest.raises(ValueError, match="地址校验串"):
            configured.get(endpoint, params={"echostr": first, **sign(first)})
        with pytest.raises(PermissionError, match="签名无效"):
            post(configured, first, **{**sign(first), "msg_signature": "0" * 40})
        with pytest.raises(PermissionError, match="有效时间"):
            post(configured, first, **sign(first, age=301))
        for field, value in (("AgentID", "1000003"), ("ToUserName", "ww_other")):
            unmatched = encrypt(xml({**messages[0], field: value}))
            with pytest.raises(PermissionError, match="企业或应用"):
                post(configured, unmatched, **sign(unmatched))
        event = encrypt(xml({**messages[0], "MsgType": "event"}))
        with pytest.raises(ValueError):
            post(configured, event, **sign(event))
        malformed = encrypt(b"<xml><MsgType>")
        with pytest.raises(ParseError):
            post(configured, malformed, **sign(malformed))
        with pytest.raises(ParseError):
            configured.post(endpoint, params=sign(first), content=b"<xml><Encrypt>",
                            headers={"Content-Type": "text/xml"})
        assert not worker.dispatch_once(environment_id, recovery.organization)
    with recovery.receiver("receive") as (configured, receive_pid):
        encrypted = encrypt(challenge)
        checked = configured.get(endpoint, params={"echostr": encrypted, **sign(encrypted)})
        assert checked.status_code == 200 and checked.content == challenge
        assert recovery.snapshot() == []
        for message in messages:
            encrypted = encrypt(xml(message))
            result = post(configured, encrypted, **sign(encrypted))
            assert result.status_code == 200 and result.content == b"", result.text
    received = recovery.snapshot()
    with recovery.receiver("replay") as (rebuilt, replay_pid):
        response = replay(rebuilt, False)
        assert response.status_code == 200 and response.content == b"", response.text
    with TestClient(configured_app()) as rebuilt:
        conflict = encrypt(xml({**messages[-1], "Description": "SIMULATED 内容变化"}))
        with pytest.raises(IdempotencyConflict):
            post(rebuilt, conflict, **sign(conflict))
    with recovery.engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT run_id, body_digest, document
            FROM runtime.trigger_event
            WHERE environment_id=:environment AND organization_id=:organization
              AND trigger_id=:trigger AND external_event_id LIKE 'wecom:%'
            ORDER BY external_event_id
        """), {"environment": environment_id, "organization": recovery.organization,
               "trigger": recovery.trigger_id}).all()
    assert len(rows) == len(messages)
    for source, message in zip(rows, messages, strict=True):
        assert source.body_digest == hashlib.sha256(xml(message)).hexdigest()
        record = PluginEvent.model_validate(source.document["event"])
        assert (record.source_object_id, record.source_object_version, record.payload) == (
            message["MsgId"], message["CreateTime"], {"day": "2026-11-29"},
        )
    recovery.finish(received, (receive_pid, replay_pid))
    for source in rows:
        ref = uuid5(source.run_id, SCHEMA_DEBUG_NODE)
        response = client.get(f"/api/v1/results/{ref}", headers=employee_headers)
        assert response.status_code == 200, response.text
        assert response.json()["content"]["workflow"]["output"] == {"day": "2026-11-29"}
    return rows[-1].run_id, replay
