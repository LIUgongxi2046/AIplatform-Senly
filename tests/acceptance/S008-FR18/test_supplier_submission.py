from typing import Any
from uuid import UUID

QUALITY = UUID("11111111-1111-4111-8111-111111111111")
OTHER = UUID("33333333-3333-4333-8333-333333333333")


def seed_supplier_and_material(env: Any) -> tuple[str, str]:
    profile = env.client.post(
        "/api/v1/suppliers/profiles",
        json={
            "supplier_name": "华南医药供应有限公司",
            "archive_number": "SUP-00246",
            "material_count": 12,
            "qualification_expiry": "2027-06-30",
        },
        headers=env.headers({"supplier_profile.create"}, key="profile-1"),
    )
    assert profile.status_code == 201, profile.text
    supplier_id = profile.json()["supplier_id"]

    material = env.client.post(
        "/api/v1/suppliers/materials",
        json={
            "supplier_id": supplier_id,
            "material_type": "经营资质",
            "material_version": "v2.3",
            "expiry": "2027-06-30",
            "check_result": "一致",
            "source_location": "经营资质.pdf 第 2 页",
            "extracted_value": "2027-06-30",
            "audited_value": "2027-06-30",
        },
        headers=env.headers({"supplier_material.create"}, key="material-1"),
    )
    assert material.status_code == 201, material.text
    return supplier_id, material.json()["material_id"]


def test_list_profiles_and_materials(env: Any) -> None:
    supplier_id, material_id = seed_supplier_and_material(env)
    listing = env.client.get(
        "/api/v1/suppliers/profiles?limit=50",
        headers=env.headers({"supplier_profile.read"}),
    )
    assert listing.status_code == 200, listing.text
    assert any(item["supplier_id"] == supplier_id for item in listing.json()["items"])

    materials = env.client.get(
        f"/api/v1/suppliers/materials?supplier_id={supplier_id}",
        headers=env.headers({"supplier_material.read"}),
    )
    assert materials.status_code == 200, materials.text
    assert any(item["material_id"] == material_id for item in materials.json()["items"])


def test_review_then_submit(env: Any) -> None:
    supplier_id, material_id = seed_supplier_and_material(env)
    review = env.client.post(
        "/api/v1/suppliers/reviews",
        json={
            "material_id": material_id,
            "decision": "确认当前记录",
            "basis": "已核对当前版本、主体、有效期与采购范围",
        },
        headers=env.headers({"supplier_review.create"}, key="review-1"),
    )
    assert review.status_code == 201, review.text
    assert env.count_audit("suppliers.review.created") == 1

    submission = env.client.post(
        "/api/v1/suppliers/submissions",
        json={
            "supplier_id": supplier_id,
            "material_id": material_id,
            "scope": "确认当前提交范围",
            "condition": "材料版本与有效期已核对",
        },
        headers=env.headers({"supplier_submission.create"}, key="submission-1"),
    )
    assert submission.status_code == 201, submission.text
    body = submission.json()
    assert body["status"] == "已提交"
    assert body["original_application"].startswith("SRM-")
    assert body["request_number"].startswith("REQ-")


def test_submit_without_review_blocked(env: Any) -> None:
    supplier_id, material_id = seed_supplier_and_material(env)
    submission = env.client.post(
        "/api/v1/suppliers/submissions",
        json={
            "supplier_id": supplier_id,
            "material_id": material_id,
            "scope": "确认当前提交范围",
            "condition": "材料版本与有效期已核对",
        },
        headers=env.headers({"supplier_submission.create"}, key="submission-blocked"),
    )
    assert submission.status_code == 409, submission.text
    assert submission.json()["code"] == "SUPPLIERS_STATE_CONFLICT"


def test_permission_denied(env: Any) -> None:
    denied = env.client.get(
        "/api/v1/suppliers/profiles?limit=50",
        headers=env.headers(set(), actor=OTHER),
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "SUPPLIERS_SCOPE_DENIED"


def test_expired_material_blocked_and_material_update_resets_status(env: Any) -> None:
    supplier_id, material_id = seed_supplier_and_material(env)
    review = env.client.post(
        "/api/v1/suppliers/reviews",
        json={
            "material_id": material_id,
            "decision": "确认当前记录",
            "basis": "首版资质有效",
        },
        headers=env.headers({"supplier_review.create"}, key="review-valid-1"),
    )
    assert review.status_code == 201, review.text

    submission = env.client.post(
        "/api/v1/suppliers/submissions",
        json={
            "supplier_id": supplier_id,
            "material_id": material_id,
            "scope": "确认当前提交范围",
            "condition": "首版有效",
        },
        headers=env.headers({"supplier_submission.create"}, key="sub-valid-1"),
    )
    assert submission.status_code == 201, submission.text
    sub_id = submission.json()["submission_id"]
    read_sub = env.client.get(
        f"/api/v1/suppliers/submissions/{sub_id}",
        headers=env.headers({"supplier_submission.read"}),
    )
    assert read_sub.status_code == 200, read_sub.text
    assert read_sub.json()["supplier_name"] == "华南医药供应有限公司"
    assert read_sub.json()["material_version"] == "v2.3"
    assert read_sub.json() == submission.json()

    # 上传新材料版本后，供应商档案状态应重置为待复核，过期证照禁止确认
    expired_material = env.client.post(
        "/api/v1/suppliers/materials",
        json={
            "supplier_id": supplier_id,
            "material_type": "经营资质",
            "material_version": "v2.4",
            "expiry": "2024-01-01",
            "check_result": "证件已过期",
            "source_location": "经营资质-v2.4.pdf 第 1 页",
            "extracted_value": "2024-01-01",
            "audited_value": "2024-01-01",
        },
        headers=env.headers({"supplier_material.create"}, key="material-expired"),
    )
    assert expired_material.status_code == 201, expired_material.text
    expired_id = expired_material.json()["material_id"]
    profile_after = env.client.get(
        f"/api/v1/suppliers/profiles/{supplier_id}",
        headers=env.headers({"supplier_profile.read"}),
    )
    assert profile_after.status_code == 200
    assert profile_after.json()["status"] == "待复核"

    stale_submission = env.client.post(
        "/api/v1/suppliers/submissions",
        json={
            "supplier_id": supplier_id,
            "material_id": material_id,
            "scope": "确认当前提交范围",
            "condition": "旧版证照已经被替换",
        },
        headers=env.headers({"supplier_submission.create"}, key="stale-material-submit"),
    )
    assert stale_submission.status_code == 409, stale_submission.text
    assert stale_submission.json()["code"] == "SUPPLIERS_STATE_CONFLICT"
    preserved = env.client.get(
        f"/api/v1/suppliers/submissions/{sub_id}",
        headers=env.headers({"supplier_submission.read"}),
    )
    assert preserved.status_code == 200, preserved.text
    assert preserved.json() == read_sub.json()

    blocked_confirm = env.client.post(
        "/api/v1/suppliers/reviews",
        json={
            "material_id": expired_id,
            "decision": "确认当前记录",
            "basis": "尝试确认过期证照",
        },
        headers=env.headers({"supplier_review.create"}, key="review-expired-block"),
    )
    assert blocked_confirm.status_code == 409, blocked_confirm.text
    assert blocked_confirm.json()["code"] == "SUPPLIERS_MATERIAL_EXPIRED"

    returned_review = env.client.post(
        "/api/v1/suppliers/reviews",
        json={
            "material_id": expired_id,
            "decision": "退回补充材料",
            "basis": "证照已于 2024-01-01 过期，请供应商补传最新证照",
        },
        headers=env.headers({"supplier_review.create"}, key="review-expired-return"),
    )
    assert returned_review.status_code == 201, returned_review.text
