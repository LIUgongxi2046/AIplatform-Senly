from typing import Any
from uuid import uuid4

OPERATOR_GRANTS = {
    "membership.campaign.read",
    "membership.campaign.write",
    "membership.outreach.create",
    "membership.outreach.read",
    "membership.consent.write",
}
REVIEW_GRANTS = {"membership.campaign.read", "membership.campaign.review"}


def test_list_and_segment_campaign_reread(membership: Any) -> None:
    listing = membership.client.get(
        "/api/v1/membership/campaigns",
        headers=membership.headers(OPERATOR_GRANTS),
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 3
    first = next(
        item for item in listing.json()["items"] if item["title"] == "11月会员关怀"
    )
    cid = first["campaign_id"]

    segmented = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/segment",
        json={
            "segment_condition": "全部区域活跃会员",
            "target_region": "全部区域",
            "channel": "企业微信",
            "unsubscribe_rule": "已退订及无授权会员不纳入",
        },
        headers=membership.headers(OPERATOR_GRANTS, key="seg-1"),
    )
    assert segmented.status_code == 200, segmented.text
    assert segmented.json()["reachable_count"] == 4
    assert segmented.json()["excluded_count"] == 1

    unavailable = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/generate-copy",
        json={"instruction": "按当前服务用途生成合规文案"},
        headers=membership.headers({"membership.campaign.write"}),
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["code"] == "MODEL_ADAPTER_UNAVAILABLE"
    readback = membership.client.get(
        f"/api/v1/membership/campaigns/{cid}", headers=membership.headers(OPERATOR_GRANTS)
    )
    assert readback.status_code == 200
    assert readback.json() == segmented.json()


def test_content_edit_resets_approval_and_outreach_excludes_revoked_consent(
    membership: Any,
) -> None:
    listing = membership.client.get(
        "/api/v1/membership/campaigns",
        headers=membership.headers(OPERATOR_GRANTS),
    )
    campaign = next(
        item for item in listing.json()["items"] if item["title"] == "11月会员关怀"
    )
    cid = campaign["campaign_id"]

    # 未批准草稿不可触达
    blocked = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/outreach",
        json={"content_version": campaign["content_version"], "simulate_outcome": "delivered"},
        headers=membership.headers(OPERATOR_GRANTS, key="outreach-blocked"),
    )
    assert blocked.status_code == 409, blocked.text

    # 审核通过后修改文案，必须重新进入待审核
    approved = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/review",
        json={"decision": "确认当前记录", "basis": "内容合规", "verified": True},
        headers=membership.headers(REVIEW_GRANTS, key="review-1"),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "Approved"

    edited = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/content",
        json={
            "draft_content": "尊敬的会员，11月门店健康咨询服务已更新预约时间。回复 TD 退订。",
            "content_version": "v1.3",
        },
        headers=membership.headers(OPERATOR_GRANTS, key="edit-content-1"),
    )
    assert edited.status_code == 200
    assert edited.json()["status"] == "PendingReview"
    assert edited.json()["approved_content_version"] is None

    reapproved = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/review",
        json={"decision": "确认当前记录", "basis": "复核 v1.3 文案", "verified": True},
        headers=membership.headers(REVIEW_GRANTS, key="review-2"),
    )
    assert reapproved.status_code == 200
    assert reapproved.json()["status"] == "Approved"

    # 审批后 MEM-001 退订撤权，执行前授权复查必须排除 MEM-001
    revoked = membership.client.post(
        "/api/v1/membership/consents/MEM-001/revoke",
        json={"reason": "会员点击退订", "unsubscribed": True},
        headers=membership.headers(OPERATOR_GRANTS, key="revoke-mem-001"),
    )
    assert revoked.status_code == 200
    assert revoked.json()["consent_active"] is False

    outreach = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/outreach",
        json={"content_version": "v1.3", "simulate_outcome": "delivered"},
        headers=membership.headers(OPERATOR_GRANTS, key="outreach-exec-1"),
    )
    assert outreach.status_code == 201, outreach.text
    body = outreach.json()
    assert body["intended_count"] == 2
    assert body["sent_count"] == 2
    assert body["excluded_count"] == 2
    excluded_ids = {
        r["member_id"] for r in body["recipient_receipts"] if r["status"] == "Excluded"
    }
    assert "MEM-001" in excluded_ids

    # 幂等重放不重复创建
    replay = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/outreach",
        json={"content_version": "v1.3", "simulate_outcome": "delivered"},
        headers=membership.headers(OPERATOR_GRANTS, key="outreach-exec-1"),
    )
    assert replay.status_code == 201
    assert replay.json()["request_id"] == body["request_id"]


def test_partial_failure_and_unknown_receipt_query(membership: Any) -> None:
    created = membership.client.post(
        "/api/v1/membership/campaigns",
        json={
            "title": "冬季流感防护关怀",
            "purpose": "健康宣教服务",
            "crm_grant_ref": "CAMPAIGN-WINTER",
            "segment_condition": "广东区域活跃会员",
            "target_region": "广东",
            "channel": "企业微信",
            "planned_date": "2026-11-28",
            "draft_content": "冬季降温请注意防寒保暖，回复 TD 退订。",
        },
        headers=membership.headers(OPERATOR_GRANTS, key="create-cmp-2"),
    )
    assert created.status_code == 201, created.text
    cid = created.json()["campaign_id"]

    membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/review",
        json={"decision": "确认当前记录", "basis": "批准触达", "verified": True},
        headers=membership.headers(REVIEW_GRANTS, key="review-cmp-2"),
    ).raise_for_status()

    unknown_res = membership.client.post(
        f"/api/v1/membership/campaigns/{cid}/outreach",
        json={"content_version": "v1.0", "simulate_outcome": "unknown"},
        headers=membership.headers(OPERATOR_GRANTS, key="outreach-unknown"),
    )
    assert unknown_res.status_code == 201
    req_id = unknown_res.json()["request_id"]
    assert unknown_res.json()["state"] == "Unknown"

    # 未完成前主状态不能显示已完成
    camp_mid = membership.client.get(
        f"/api/v1/membership/campaigns/{cid}",
        headers=membership.headers(OPERATOR_GRANTS),
    )
    assert camp_mid.json()["status"] == "PartiallyFailed"

    queried = membership.client.post(
        f"/api/v1/membership/outreach/{req_id}/query-receipt",
        headers=membership.headers(OPERATOR_GRANTS, key="query-unknown-1"),
    )
    assert queried.status_code == 200
    assert queried.json()["state"] == "Completed"
    assert queried.json()["unknown_count"] == 0


def test_cross_org_isolation_and_permission_denied(membership: Any) -> None:
    denied = membership.client.get(
        "/api/v1/membership/campaigns",
        headers=membership.headers(set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "MEMBERSHIP_SCOPE_DENIED"

    other_org = membership.client.get(
        "/api/v1/membership/campaigns",
        headers=membership.headers(OPERATOR_GRANTS, org_id=uuid4()),
    )
    assert other_org.status_code == 200
    assert other_org.json()["total"] == 0
