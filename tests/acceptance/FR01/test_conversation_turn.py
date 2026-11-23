from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text

from tests.acceptance.FR01.conftest import Fr01Environment


def create_thread(fr01: Fr01Environment) -> dict[str, object]:
    response = fr01.client.post(
        "/api/v1/conversation/threads",
        json={"title": "门店制度查询", "capability": "知识查询"},
        headers=fr01.headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_turn_records_question_citation_answer_and_same_transaction_audit(
    fr01: Fr01Environment,
) -> None:
    thread = create_thread(fr01)
    headers = fr01.headers()
    body = {
        "question": "门店经营日报需要由谁复核？",
        "capability": "知识查询",
        "top_k": 5,
        "document_id": str(fr01.document_id),
        "expected_thread_version": "1",
    }
    response = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json=body,
        headers=headers,
    )
    assert response.status_code == 201, response.text
    turn = response.json()
    assert turn["thread"]["message_count"] == 2
    assert turn["thread"]["version"] == "2"
    assert turn["user_message"]["text"] == body["question"]
    assert turn["assistant_message"]["role"] == "Assistant"
    assert turn["assistant_message"]["status"] == "Completed"
    assert turn["assistant_message"]["verified"] is True
    assert "运营主管" in turn["assistant_message"]["text"]
    citation = turn["assistant_message"]["citations"][0]
    assert citation["doc_id"] == str(fr01.document_id)
    assert citation["doc_version"] == "2"
    assert citation["locator_label"] == "第三章 · 经营日报 · 第 12—14 行"
    assert turn["retrieval"]["status"] == "Completed"
    assert [step["name"] for step in turn["retrieval"]["steps"]] == [
        "问题归一化",
        "授权范围过滤",
        "词法召回与排序",
        "引用复核",
        "有依据回答",
    ]

    reference = fr01.client.get(
        f"/api/v1/conversation/references/{citation['reference_id']}",
        headers=fr01.headers(),
    )
    assert reference.status_code == 200, reference.text
    assert "次日经营日报由运营主管复核" in reference.json()["body"]
    assert reference.json()["doc_version"] == "2"

    repeated = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json=body,
        headers=headers,
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json() == turn
    changed = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json={**body, "question": "另一个问题"},
        headers=headers,
    )
    assert changed.status_code == 409, changed.text

    feedback = fr01.client.post(
        "/api/v1/conversation/feedback",
        json={
            "message_id": turn["assistant_message"]["message_id"],
            "decision": "Adopted",
            "reason": "运营主管已核对引用",
        },
        headers=fr01.headers(),
    )
    assert feedback.status_code == 201, feedback.text
    assert feedback.json()["status"] == "Open"
    assert feedback.json()["decision"] == "Adopted"

    history = fr01.client.get(
        f"/api/v1/conversation/threads/{thread['thread_id']}",
        headers=fr01.headers(),
    )
    assert history.status_code == 200, history.text
    assert len(history.json()["messages"]) == 2
    assert history.json()["messages"][0]["ordinal"] == 0
    assert history.json()["messages"][1]["ordinal"] == 1

    with fr01.engine.connect() as connection:
        audit_count = connection.scalar(
            text(
                "SELECT count(*) FROM governance.audit_event WHERE resource_id=:thread"
            ),
            {"thread": thread["thread_id"]},
        )
        assert audit_count == 2
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM conversation.command WHERE operation IN "
                    "('create-thread','create-turn','feedback')"
                )
            )
            == 3
        )


def test_thread_list_is_principal_scoped_and_rejects_out_of_scope_records(
    fr01: Fr01Environment,
) -> None:
    first = create_thread(fr01)
    page = fr01.client.get("/api/v1/conversation/threads", headers=fr01.headers())
    assert page.status_code == 200, page.text
    assert [item["thread_id"] for item in page.json()["items"]] == [first["thread_id"]]
    missing = fr01.client.get(
        f"/api/v1/conversation/threads/{uuid4()}",
        headers=fr01.headers(),
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "CONVERSATION_THREAD_UNAVAILABLE"


def test_conversation_summary_counts_current_principal_records(
    fr01: Fr01Environment,
) -> None:
    thread = create_thread(fr01)
    turn = fr01.client.post(
        f"/api/v1/conversation/threads/{thread['thread_id']}/turns",
        json={
            "question": "经营日报由谁复核？",
            "capability": "知识查询",
            "top_k": 5,
            "document_id": str(fr01.document_id),
        },
        headers=fr01.headers(),
    )
    assert turn.status_code == 201, turn.text
    summary = fr01.client.get(
        "/api/v1/conversation/summary", headers=fr01.headers()
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["threads"] == 1
    assert body["messages"] == 2
    assert body["retrievals"] == 1
    assert datetime.fromisoformat(body["as_of"].replace("Z", "+00:00")) <= datetime.now(UTC)
