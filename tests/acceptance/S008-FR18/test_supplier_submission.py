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
