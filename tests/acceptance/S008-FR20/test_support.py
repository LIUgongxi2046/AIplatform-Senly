import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

READ_GRANTS = {"support.ticket.read"}
REPLY_GRANTS = {"support.ticket.read", "support.reply.write", "support.reply.read"}
CONFIRM_GRANTS = {
    "support.ticket.read",
    "support.reply.write",
    "support.reply.read",
    "support.reply.confirm",
}


def first_ticket_id(support: Any) -> str:
    listing = support.client.get(
        "/api/v1/support/tickets",
        headers=support.headers(READ_GRANTS),
    )
    assert listing.status_code == 200, listing.text
    return listing.json()["items"][0]["ticket_id"]


def table_count(support: Any, name: str) -> int:
    with support.engine.connect() as connection:
        return int(
            connection.execute(
                text(
                    f"SELECT count(*) FROM support.{name} "
                    "WHERE environment_id=:environment AND organization_id=:organization"
                ),
                {
                    "environment": str(support.environment_id),
                    "organization": str(support.organization_id),
                },
            ).scalar_one()
        )


def reply_payload() -> dict[str, Any]:
    return {
        "content": "您订单的最近物流节点为今天 09:18 到达东莞转运中心。我们已转交物流服务核查。",
        "basis": "结合 OMS-20261107-1428 核对物流节点、金额和承诺窗口。",
        "facts": [
            {"label": "最近物流节点", "value": "今天 09:18 到达东莞转运中心"},
            {"label": "签收记录", "value": "当前没有新的签收记录"},
        ],
    }


def create_reply(support: Any, key: str = "reply-1") -> dict[str, Any]:
    ticket_id = first_ticket_id(support)
    response = support.client.post(
        f"/api/v1/support/tickets/{ticket_id}/replies",
        json=reply_payload(),
        headers=support.headers(REPLY_GRANTS, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def refresh_order_facts(support: Any, ticket_id: str) -> None:
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    with support.engine.begin() as connection:
        row = connection.execute(
            text(
                "SELECT order_facts FROM support.ticket "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND ticket_id=:ticket"
            ),
            {
                "environment": str(support.environment_id),
                "organization": str(support.organization_id),
                "ticket": ticket_id,
            },
        ).one()
        facts = dict(row[0])
        facts["valid_until"] = future
        connection.execute(
            text(
                "UPDATE support.ticket SET order_facts=:facts "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND ticket_id=:ticket"
            ),
            {
                "environment": str(support.environment_id),
                "organization": str(support.organization_id),
                "ticket": ticket_id,
                "facts": json.dumps(facts),
            },
        )


def ticket_id_by_number(support: Any, number: str) -> str:
    with support.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT ticket_id FROM support.ticket "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND ticket_number=:number"
            ),
            {
                "environment": str(support.environment_id),
                "organization": str(support.organization_id),
                "number": number,
            },
        ).one()
        return str(row[0])


def test_list_tickets_returns_ticket_directory(support: Any) -> None:
    response = support.client.get(
        "/api/v1/support/tickets",
        headers=support.headers(READ_GRANTS),
    )
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["total"] == 3
    numbers = {item["ticket_number"] for item in document["items"]}
    assert numbers == {"CS-1107-0068", "CS-1107-0067", "CS-1107-0066"}
    first = next(item for item in document["items"] if item["ticket_number"] == "CS-1107-0068")
    assert first["subject"] == "订单配送进度查询"
    assert first["status"] == "Processing"
    assert first["status_label"] == "处理中"
    assert first["assignee_name"] == "SIMULATED客服"
    assert first["channel"] == "企业微信"


def test_list_tickets_filters_by_status(support: Any) -> None:
    filtered = support.client.get(
        "/api/v1/support/tickets?status=PendingReply",
        headers=support.headers(READ_GRANTS),
    )
    assert filtered.status_code == 200, filtered.text
    document = filtered.json()
    assert document["total"] == 1
    assert document["items"][0]["ticket_number"] == "CS-1107-0067"


def test_get_ticket_returns_order_facts_and_events(support: Any) -> None:
    identifier = ticket_id_by_number(support, "CS-1107-0068")
    response = support.client.get(
        f"/api/v1/support/tickets/{identifier}",
        headers=support.headers(READ_GRANTS),
    )
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["ticket_number"] == "CS-1107-0068"
    assert document["order_facts_version"] == "OMS-20261107-1428"
    assert {fact["label"] for fact in document["order_facts"]} == {
        "最近物流节点",
        "承诺送达窗口",
        "签收记录",
    }
    assert [event["kind"] for event in document["events"]] == ["ticket.created"]
    assert document["latest_reply"] is None
    assert document["can_reply"] is True


def test_create_reply_saves_draft_and_is_idempotent(support: Any) -> None:
    reply = create_reply(support)
    assert reply["state"] == "Draft"
    assert reply["state_label"] == "草稿"
    assert reply["content"] == reply_payload()["content"]
    assert len(reply["facts"]) == 2
    assert reply["decision"] is None
    assert table_count(support, "reply") == 1

    ticket_id = first_ticket_id(support)
    replay = support.client.post(
        f"/api/v1/support/tickets/{ticket_id}/replies",
        json=reply_payload(),
        headers=support.headers(REPLY_GRANTS, key="reply-1"),
    )
    assert replay.status_code == 201
    assert replay.json()["reply_id"] == reply["reply_id"]
    assert table_count(support, "reply") == 1

    read_back = support.client.get(
        f"/api/v1/support/replies/{reply['reply_id']}",
        headers=support.headers({"support.reply.read"}),
    )
    assert read_back.status_code == 200
    assert read_back.json()["reply_number"] == reply["reply_number"]


def test_confirm_reply_deferred_stays_draft(support: Any) -> None:
    reply = create_reply(support, key="reply-deferred")
    confirmed = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/confirm",
        json={"decision": "deferred", "reason": "等待物流服务核查结果", "verified": False},
        headers=support.headers(CONFIRM_GRANTS, key="confirm-deferred"),
    )
    assert confirmed.status_code == 200, confirmed.text
    document = confirmed.json()
    assert document["state"] == "Draft"
    assert document["decision"] == "deferred"
    assert document["decision_label"] == "暂缓等待事实"
    assert document["review_reason"] == "等待物流服务核查结果"


def test_confirm_reply_approved_blocks_on_stale_facts(support: Any) -> None:
    reply = create_reply(support, key="reply-stale")
    confirmed = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/confirm",
        json={"decision": "approved", "reason": "已逐项核对原订单", "verified": True},
        headers=support.headers(CONFIRM_GRANTS, key="confirm-stale"),
    )
    assert confirmed.status_code == 409
    assert confirmed.json()["code"] == "ORDER_FACTS_STALE"


def test_confirm_reply_approved_sends_when_facts_fresh(support: Any) -> None:
    ticket_id = first_ticket_id(support)
    refresh_order_facts(support, ticket_id)
    reply = create_reply(support, key="reply-approved")
    confirmed = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/confirm",
        json={"decision": "approved", "reason": "已核对原订单、政策与授权范围", "verified": True},
        headers=support.headers(CONFIRM_GRANTS, key="confirm-approved"),
    )
    assert confirmed.status_code == 200, confirmed.text
    document = confirmed.json()
    assert document["state"] == "Sent"
    assert document["state_label"] == "已发送"
    assert document["decision"] == "approved"
    assert document["channel_request_id"] is not None
    assert document["receipt_state"] == "Unknown"
    assert document["receipt_label"] == "回执未知"

    result = support.client.get(
        f"/api/v1/support/replies/{reply['reply_id']}/result",
        headers=support.headers({"support.reply.read"}),
    )
    assert result.status_code == 200
    assert result.json()["channel_request_id"] == document["channel_request_id"]


def test_confirm_reply_blocks_reconfirm(support: Any) -> None:
    ticket_id = first_ticket_id(support)
    refresh_order_facts(support, ticket_id)
    reply = create_reply(support, key="reply-reconfirm")
    first = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/confirm",
        json={"decision": "approved", "reason": "已逐项核对原订单", "verified": True},
        headers=support.headers(CONFIRM_GRANTS, key="confirm-reconfirm-1"),
    )
    assert first.status_code == 200

    second = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/confirm",
        json={"decision": "approved", "reason": "已逐项核对原订单", "verified": True},
        headers=support.headers(CONFIRM_GRANTS, key="confirm-reconfirm-2"),
    )
    assert second.status_code == 409
    assert second.json()["code"] == "REPLY_ALREADY_CONFIRMED"


def test_missing_grant_is_denied(support: Any) -> None:
    denied = support.client.get(
        "/api/v1/support/tickets",
        headers=support.headers(set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "SUPPORT_SCOPE_DENIED"


def test_refresh_facts_and_query_receipt_without_closing_ticket(support: Any) -> None:
    ticket_id = first_ticket_id(support)
    refreshed = support.client.post(
        f"/api/v1/support/tickets/{ticket_id}/refresh-facts",
        json={"source_version": "OMS-20261125-0900", "valid_hours": 12},
        headers=support.headers(REPLY_GRANTS, key="refresh-facts-1"),
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["order_facts_version"] == "OMS-20261125-0900"

    reply = create_reply(support, key="reply-for-receipt")
    confirmed = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/confirm",
        json={"decision": "approved", "reason": "已核对最新订单快照", "verified": True},
        headers=support.headers(CONFIRM_GRANTS, key="confirm-for-receipt"),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["receipt_state"] == "Unknown"

    queried = support.client.post(
        f"/api/v1/support/replies/{reply['reply_id']}/query-receipt",
        headers=support.headers(REPLY_GRANTS, key="query-receipt-1"),
    )
    assert queried.status_code == 200, queried.text
    assert queried.json()["receipt_state"] == "Received"
    assert queried.json()["channel_request_id"] == confirmed.json()["channel_request_id"]
    readback = support.client.get(
        f"/api/v1/support/replies/{reply['reply_id']}/result",
        headers=support.headers(REPLY_GRANTS),
    )
    assert readback.status_code == 200, readback.text
    assert readback.json() == queried.json()

    ticket_after = support.client.get(
        f"/api/v1/support/tickets/{ticket_id}",
        headers=support.headers(READ_GRANTS),
    )
    assert ticket_after.status_code == 200
    assert ticket_after.json()["status"] == "Pending"
    assert ticket_after.json()["status"] != "Completed"
