from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text

from tests.acceptance.FR01.conftest import Fr01Environment
from tests.acceptance.FR01.test_conversation_turn import create_thread


def test_no_evidence_remains_unanswered_and_feedback_is_visible(
    fr01: Fr01Environment,
) -> None:
    thread = create_thread(fr01)
    turn = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json={
            "question": "量子纠缠实验的校准步骤是什么？",
            "capability": "知识查询",
            "top_k": 5,
        },
        headers=fr01.headers(),
    )
    assert turn.status_code == 201, turn.text
    body = turn.json()
    assert body["retrieval"]["status"] == "NoEvidence"
    assert body["retrieval"]["evidence_sufficient"] is False
    assert body["retrieval"]["citations"] == []
    assert body["assistant_message"]["status"] == "NoEvidence"
    assert body["assistant_message"]["verified"] is False
    assert "没有找到" in body["assistant_message"]["text"]

    feedback = fr01.client.post(
        "/api/v1/conversation/feedback",
        json={
            "message_id": body["assistant_message"]["message_id"],
            "decision": "NotAdopted",
            "reason": "没有取得当前有效资料",
        },
        headers=fr01.headers(),
    )
    assert feedback.status_code == 201, feedback.text
    assert feedback.json()["decision"] == "NotAdopted"


def test_handoff_reaches_receiver_and_preserves_receipt_and_audit(
    fr01: Fr01Environment,
) -> None:
    thread = create_thread(fr01)
    turn = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json={
            "question": "门店经营日报需要由谁复核？",
            "capability": "知识查询",
            "top_k": 5,
            "document_id": str(fr01.document_id),
        },
        headers=fr01.headers(),
    )
    assert turn.status_code == 201, turn.text
    retrieval_id = turn.json()["retrieval"]["retrieval_id"]
    recipients = fr01.client.get(
        "/api/v1/conversation/handoff-recipients", headers=fr01.headers()
    )
    assert recipients.status_code == 200, recipients.text
    assert [
        item["principal_id"] for item in recipients.json()["items"]
    ] == [str(fr01.receiver_id)]

    denied = fr01.client.post(
        "/api/v1/conversation/handoffs",
        json={
            "retrieval_id": retrieval_id,
            "receiver_id": str(uuid4()),
            "receiver_role": "内容负责人",
            "deadline_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
            "reason": "需要内容负责人复核资料版本",
        },
        headers=fr01.headers(),
    )
    assert denied.status_code == 403
    with fr01.engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT count(*) FROM conversation.handoff")) == 0
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM governance.audit_event WHERE "
                    "event_type='conversation.handoff.created'"
                )
            )
            == 0
        )

    request_body = {
        "retrieval_id": retrieval_id,
        "receiver_id": str(fr01.receiver_id),
        "receiver_role": "内容负责人",
        "deadline_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        "reason": "需要内容负责人复核资料版本",
    }
    headers = fr01.headers()
    created = fr01.client.post(
        "/api/v1/conversation/handoffs",
        json=request_body,
        headers=headers,
    )
    assert created.status_code == 201, created.text
    handoff = created.json()
    assert handoff["status"] == "AwaitingReceipt"
    assert handoff["receiver_id"] == str(fr01.receiver_id)
    assert handoff["receiver_name"] == "模拟接收岗位"
    repeated = fr01.client.post(
        "/api/v1/conversation/handoffs",
        json=request_body,
        headers=headers,
    )
    assert repeated.status_code == 201
    assert repeated.json() == handoff

    sender_list = fr01.client.get(
        "/api/v1/conversation/handoffs?view=sender",
        headers=fr01.headers(),
    )
    assert sender_list.status_code == 200, sender_list.text
    assert [item["handoff_id"] for item in sender_list.json()["items"]] == [
        handoff["handoff_id"]
    ]
    receiver_list = fr01.client.get(
        "/api/v1/conversation/handoffs?view=recipient",
        headers=fr01.receiver_headers(),
    )
    assert receiver_list.status_code == 200, receiver_list.text
    assert receiver_list.json()["items"][0]["handoff_id"] == handoff["handoff_id"]

    accept_body = {"expected_version": "1", "reason": "已接收并开始核对"}
    wrong_version = fr01.client.post(
        f"/api/v1/conversation/handoffs/{handoff['handoff_id']}/accept",
        json={**accept_body, "expected_version": "2"},
        headers=fr01.receiver_headers(),
    )
    assert wrong_version.status_code == 409
    accepted = fr01.client.post(
        f"/api/v1/conversation/handoffs/{handoff['handoff_id']}/accept",
        json=accept_body,
        headers=fr01.receiver_headers(),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "Accepted"
    assert accepted.json()["accepted_at"] is not None
    assert accepted.json()["version"] == "2"
    repeated_accept = fr01.client.post(
        f"/api/v1/conversation/handoffs/{handoff['handoff_id']}/accept",
        json={**accept_body, "expected_version": "2"},
        headers=fr01.receiver_headers(),
    )
    assert repeated_accept.status_code == 409
    assert repeated_accept.json()["code"] == "CONVERSATION_HANDOFF_TERMINAL"

    completed = fr01.client.post(
        f"/api/v1/conversation/handoffs/{handoff['handoff_id']}/complete",
        json={"expected_version": "2", "reason": "接收人已核对资料版本"},
        headers=fr01.headers(),
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "Completed"
    assert completed.json()["version"] == "3"

    search = fr01.client.get(
        "/api/v1/conversation/search?q=经营日报",
        headers=fr01.headers(),
    )
    assert search.status_code == 200, search.text
    kinds = {item["kind"] for item in search.json()["items"]}
    assert "Knowledge" in kinds
    assert "Retrieval" in kinds
    with fr01.engine.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM governance.audit_event WHERE resource_id=:handoff"
                ),
                {"handoff": handoff["handoff_id"]},
            )
            == 3
        )
