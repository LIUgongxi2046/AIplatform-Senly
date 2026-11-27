from typing import Any
from uuid import uuid4

ALL_GRANTS = {
    "followup.task.read",
    "followup.task.write",
    "followup.task.review",
    "followup.task.outreach",
    "followup.consent.write",
}


def test_followup_lifecycle_requires_review_and_result_confirmation(followup: Any) -> None:
    listing = followup.client.get(
        "/api/v1/followup/tasks",
        headers=followup.headers(ALL_GRANTS),
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 3
    task = next(
        item for item in listing.json()["items"] if item["followup_number"] == "FU-1107-0048"
    )
    fid = task["followup_id"]

    # 未经专业复核禁止触达
    blocked = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/outreach",
        json={"note": "未复核直接触达"},
        headers=followup.headers(ALL_GRANTS, key="outreach-blocked"),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "FOLLOWUP_REVIEW_REQUIRED"

    facts = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/facts",
        json={
            "facts_summary": "近 30 天规律服药，收缩压 128mmHg，无明显头晕水肿。",
            "pending_checks": ["核对近两周夜间血压波动"],
            "use_model": False,
        },
        headers=followup.headers(ALL_GRANTS, key="facts-1"),
    )
    assert facts.status_code == 200
    assert facts.json()["draft_version"] == 2

    reviewed = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/review",
        json={
            "channel": "电话",
            "decision": "通过",
            "basis": "已核对授权范围、病历摘要与待核查项",
            "verified": True,
        },
        headers=followup.headers(ALL_GRANTS, key="review-1"),
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "PendingContact"

    # 触达后不自动关闭，必须等待专业确认服务结果
    outreach = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/outreach",
        json={"note": "拨打随访电话"},
        headers=followup.headers(ALL_GRANTS, key="outreach-1"),
    )
    assert outreach.status_code == 200
    assert outreach.json()["status"] == "ContactedPendingResult"
    assert outreach.json()["channel_receipt_state"] == "Unknown"

    completed = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/result",
        json={"outcome": "Connected", "detail": "已完成电话随访并记录用药指导回执"},
        headers=followup.headers(ALL_GRANTS, key="result-1"),
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "Completed"
    assert completed.json()["channel_receipt_state"] == "Received"

    revoked = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/revoke-consent",
        json={"reason": "会员撤回本次服务授权"},
        headers=followup.headers(ALL_GRANTS, key="revoke-after-result"),
    )
    assert revoked.status_code == 200
    replay = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/result",
        json={"outcome": "Connected", "detail": "已完成电话随访并记录用药指导回执"},
        headers=followup.headers(ALL_GRANTS, key="result-1"),
    )
    assert replay.status_code == 403
    assert replay.json()["code"] == "FOLLOWUP_CONSENT_REVOKED"


def test_consent_revocation_immediately_blocks_read_and_outreach(followup: Any) -> None:
    listing = followup.client.get(
        "/api/v1/followup/tasks",
        headers=followup.headers(ALL_GRANTS),
    )
    task = next(
        item for item in listing.json()["items"] if item["followup_number"] == "FU-1107-0047"
    )
    fid = task["followup_id"]

    revoked = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/revoke-consent",
        json={"reason": "会员撤回健康信息随访授权"},
        headers=followup.headers(ALL_GRANTS, key="revoke-fu-1"),
    )
    assert revoked.status_code == 200
    assert revoked.json()["consent_active"] is False
    assert revoked.json()["status"] == "ConsentRevoked"

    read_detail = followup.client.get(
        f"/api/v1/followup/tasks/{fid}",
        headers=followup.headers(ALL_GRANTS),
    )
    assert read_detail.status_code == 403
    assert read_detail.json()["code"] == "FOLLOWUP_CONSENT_REVOKED"

    outreach = followup.client.post(
        f"/api/v1/followup/tasks/{fid}/outreach",
        json={"note": "撤权后尝试触达"},
        headers=followup.headers(ALL_GRANTS, key="outreach-after-revoke"),
    )
    assert outreach.status_code == 403
    assert outreach.json()["code"] == "FOLLOWUP_CONSENT_REVOKED"


def test_cross_org_isolation_and_permission_denied(followup: Any) -> None:
    denied = followup.client.get(
        "/api/v1/followup/tasks",
        headers=followup.headers(set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "FOLLOWUP_SCOPE_DENIED"

    other_org = followup.client.get(
        "/api/v1/followup/tasks",
        headers=followup.headers(ALL_GRANTS, org_id=uuid4()),
    )
    assert other_org.status_code == 200
    assert other_org.json()["total"] == 0
