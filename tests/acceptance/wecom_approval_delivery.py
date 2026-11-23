import base64
import hashlib
from datetime import UTC, datetime
from xml.etree.ElementTree import Element, SubElement, tostring

from httpx2 import Client, Response
from senly.identity.secrets import SecretVersion
from senly.runtime.trigger_events import PluginEvent
from sqlalchemy import text

from tests.acceptance.published_deployment import ProviderDelivery
from tests.acceptance.published_recovery import ProviderRecovery
from tests.acceptance.wecom_delivery import encrypt_wecom, sign_wecom, xml

WECOM_APPROVAL_CORP = "ww_simulated"
WECOM_APPROVAL_APP = 1000003
WECOM_APPROVAL_TEMPLATE = "SIMULATED_template_receipts"


def approval_delivery(
    credentials: tuple[SecretVersion, SecretVersion], recovery: ProviderRecovery,
) -> ProviderDelivery:
    endpoint = f"/api/v1/triggers/{recovery.trigger_id}/wecom"
    key = base64.b64decode(credentials[0].value.get_secret_value() + "=")
    token = credentials[1].value.get_secret_value()
    approval_number = "20261129001234"
    created = datetime(2026, 11, 29, 18, 30, tzinfo=UTC)
    submitted = datetime(2026, 11, 28, 18, 30, tzinfo=UTC)
    parent = {
        "ToUserName": WECOM_APPROVAL_CORP, "FromUserName": "sys",
        "MsgType": "event", "Event": "sys_approval_change", "AgentID": str(WECOM_APPROVAL_APP),
        "CreateTime": str(int(created.timestamp())),
    }
    fields = {
        "SpNo": approval_number, "SpName": "SIMULATED 审批单",
        "SpStatus": "2", "StatuChangeEvent": "2", "TemplateId": WECOM_APPROVAL_TEMPLATE,
        "ApplyTime": str(int(submitted.timestamp())),
    }
    decisions = (fields, {**fields, "SpNo": "20261129001235", "SpStatus": "3",
                          "StatuChangeEvent": "3"})

    def body(info: dict[str, str], **envelope: str) -> bytes:
        root = Element("xml")
        for name, field in {**parent, **envelope}.items():
            SubElement(root, name).text = field
        approval = SubElement(root, "ApprovalInfo")
        for name, field in info.items():
            SubElement(approval, name).text = field
        return tostring(root, encoding="utf-8")

    def post(
        client: Client, document: bytes, *, receiver: str = WECOM_APPROVAL_CORP, valid: bool = True,
    ) -> Response:
        encrypted = encrypt_wecom(document, key, receiver)
        query = sign_wecom(encrypted, token)
        if not valid:
            query["msg_signature"] = "0" * 40
        return client.post(endpoint, content=xml({"Encrypt": encrypted}), params=query,
                           headers={"Content-Type": "application/xml"})

    def send(client: Client) -> tuple[Response, ...]:
        replies = tuple(post(client, body(decision)) for decision in decisions)
        for reply in replies:
            assert reply.status_code == 200 and reply.content == b"", reply.text
        return replies

    def verify(client: Client) -> None:
        original = recovery.snapshot()
        challenge = b"SIMULATED_APPROVAL_CHECK"
        encrypted = encrypt_wecom(challenge, key, WECOM_APPROVAL_CORP)
        registered = client.get(endpoint, params={"echostr": encrypted,
                                                  **sign_wecom(encrypted, token)})
        assert registered.status_code == 200 and registered.content == challenge
        for status, change in (("1", "2"), ("1", "3"), ("4", "6"), ("2", "10"), ("6", "8")):
            ignored = post(client, body({**fields, "SpStatus": status, "StatuChangeEvent": change}))
            assert ignored.status_code == 200 and ignored.content == b"", ignored.text
        rejected = (
            post(client, body(fields), valid=False),
            post(client, body(fields), receiver="ww_other"),
            post(client, body(fields, ToUserName="ww_other")),
            post(client, body(fields, AgentID="1000002")),
            post(client, body({**fields, "TemplateId": "SIMULATED_other_template"})),
        )
        assert [reply.status_code for reply in rejected] == [403] * 5
        malformed = post(client, body(fields, Event="open_approval_change"))
        assert malformed.status_code == 422, malformed.text
        assert recovery.snapshot() == original
        if original:
            changed = post(client, body(fields, CreateTime=str(int(created.timestamp()) + 1)))
            assert changed.status_code == 409, changed.text
            received: dict[str, str] = {}
            with recovery.engine.connect() as connection:
                statement = text("""
                    SELECT body_digest, document FROM runtime.trigger_event
                    WHERE environment_id=:environment AND organization_id=:organization
                      AND trigger_id=:trigger AND event_id=:event
                """)
                for accepted in original:
                    source = connection.execute(statement, {
                        "environment": recovery.environment.settings.environment_id,
                        "organization": recovery.organization, "trigger": recovery.trigger_id,
                        "event": accepted.event_id,
                    }).one()
                    event = PluginEvent.model_validate(source.document["event"])
                    assert event.source_object_version == parent["CreateTime"]
                    assert event.payload == {"day": "2026-11-29"}
                    received[event.source_object_id] = source.body_digest
            assert received == {decision["SpNo"]: hashlib.sha256(body(decision)).hexdigest()
                                for decision in decisions}

    return ProviderDelivery(recovery, send, verify, replay=send)
