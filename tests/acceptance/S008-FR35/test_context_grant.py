from datetime import UTC, datetime, timedelta
from typing import Any

DEVICE_SESSION = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"

READ = {
    "context_grant.read",
    "context_grant.write",
    "context_grant.revoke",
    "context.policy.read",
    "context.policy.write",
    "context.target.read",
    "context.terms.read",
    "context.voice.read",
    "context.draft.write",
}


def grant_body(target_id: str, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "device_session_id": DEVICE_SESSION,
        "types": ["window"],
        "targets": [target_id],
        "purpose": "核对补货参数并保存申请草稿",
        "expires_at": "2026-12-31T23:59:59+00:00",
    }
    body.update(overrides)
    return body


def test_context_grant_lifecycle_idempotency_and_revoke(context: Any) -> None:
    target_id = context.target_id()
    created = context.client.post(
        "/api/v1/context-grants",
        json=grant_body(target_id),
        headers=context.headers(READ, key="FR35-GRANT-001"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["state"] == "Active"
    assert view["state_label"] == "采集中"
    assert view["principal_id"] == "11111111-1111-4111-8111-111111111111"
    assert view["processing_region"] == "华南一区"

    replay = context.client.post(
        "/api/v1/context-grants",
        json=grant_body(target_id),
        headers=context.headers(READ, key="FR35-GRANT-001"),
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["context_grant_id"] == view["context_grant_id"]

    conflict = context.client.post(
        "/api/v1/context-grants",
        json=grant_body(target_id, purpose="内容已经变化"),
        headers=context.headers(READ, key="FR35-GRANT-001"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    detail = context.client.get(
        f"/api/v1/context-grants/{view['context_grant_id']}",
        headers=context.headers(READ),
    )
    assert detail.status_code == 200, detail.text

    listing = context.client.get(
        "/api/v1/context-grants",
        headers=context.headers(READ),
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1

    revoked = context.client.post(
        f"/api/v1/context-grants/{view['context_grant_id']}/revoke",
        json={"expected_version": "1", "reason": "停止采集"},
        headers=context.headers(READ, key="FR35-REVOKE-001"),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["state"] == "Revoked"
    assert revoked.json()["state_label"] == "已撤销"
    assert revoked.json()["capture_stopped_receipt_ref"] is not None
    assert context.count_audit("context.grant.revoked") == 1


def test_context_grant_expired_and_denied(context: Any) -> None:
    target_id = context.target_id()
    expired = context.client.post(
        "/api/v1/context-grants",
        json=grant_body(
            target_id,
            expires_at=(datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        ),
        headers=context.headers(READ, key="FR35-GRANT-EXPIRED"),
    )
    assert expired.status_code == 422
    assert expired.json()["code"] == "CONTEXT_GRANT_EXPIRED"

    denied = context.client.get(
        "/api/v1/context-grants",
        headers=context.headers({"context.policy.read"}),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "CONTEXT_SCOPE_DENIED"


def test_data_processing_policy_defaults_and_save(context: Any) -> None:
    defaults = context.client.get(
        "/api/v1/context/data-processing-policy",
        headers=context.headers(READ),
    )
    assert defaults.status_code == 200, defaults.text
    assert defaults.json()["processing_region"] == "华南一区"
    assert defaults.json()["effective_version"] == "POLICY-v1.8"

    saved = context.client.post(
        "/api/v1/context/data-processing-policy",
        json={
            "processing_region": "企业自有区域",
            "provider": "企业统一模型网关",
            "task_retention": "90 天",
            "audit_retention": "365 天",
            "personal_memory": "仅本人主动保存",
            "export_permission": "仅管理员",
            "effective_version": "POLICY-v1.9",
            "frozen_retention": "进行中的质量处置与财务争议保留至结案后 365 天",
            "export_record": "下载申请、原始范围和接收岗位分别留档",
            "region_policy_version": "DATA-REGION-CN-SOUTH-v2.2",
        },
        headers=context.headers(READ, key="FR35-POLICY-001"),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["processing_region"] == "企业自有区域"
    assert saved.json()["export_permission"] == "仅管理员"
    assert context.count_audit("context.policy.saved") == 1


def test_context_terms_and_voice_draft(context: Any) -> None:
    terms = context.client.get(
        "/api/v1/context/terms",
        headers=context.headers(READ),
    )
    assert terms.status_code == 200, terms.text
    assert terms.json()["version_label"] == "待发布"

    voice = context.client.get(
        "/api/v1/context/voice-sessions",
        headers=context.headers(READ),
    )
    assert voice.status_code == 200, voice.text
    assert voice.json()["total"] == 0

    target_id = context.target_id()
    unverified = context.client.post(
        "/api/v1/context/drafts",
        json={
            "device_session_id": DEVICE_SESSION,
            "target_ref": target_id,
            "purpose": "核对补货参数并保存申请草稿",
            "transcript": "体育西店补货维生素C片五十六盒",
            "key_fields": {"商品": "维生素C片", "门店": "体育西店", "数量": "56"},
            "verified": False,
        },
        headers=context.headers(READ, key="FR35-DRAFT-UNVERIFIED"),
    )
    assert unverified.status_code == 422
    assert unverified.json()["code"] == "CONTEXT_DRAFT_UNVERIFIED"

    draft = context.client.post(
        "/api/v1/context/drafts",
        json={
            "device_session_id": DEVICE_SESSION,
            "target_ref": target_id,
            "purpose": "核对补货参数并保存申请草稿",
            "transcript": "体育西店补货维生素C片五十六盒",
            "key_fields": {"商品": "维生素C片", "门店": "体育西店", "数量": "56"},
            "verified": True,
        },
        headers=context.headers(READ, key="FR35-DRAFT-001"),
    )
    assert draft.status_code == 201, draft.text
    view = draft.json()
    assert view["grant_id"] is not None
    assert view["verified"] is True
    assert view["key_fields"]["数量"] == "56"
    assert context.count_audit("context.draft.confirmed") == 1

    voice = context.client.get(
        "/api/v1/context/voice-sessions",
        headers=context.headers(READ),
    )
    assert voice.status_code == 200, voice.text
    assert voice.json()["total"] == 1
    assert voice.json()["items"][0]["transcript"] == "体育西店补货维生素C片五十六盒"
