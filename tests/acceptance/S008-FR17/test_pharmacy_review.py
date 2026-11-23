from typing import Any
from uuid import UUID

PHARMACIST = UUID("11111111-1111-4111-8111-111111111111")
OTHER = UUID("33333333-3333-4333-8333-333333333333")


def seed_material_and_task(env: Any) -> tuple[str, str]:
    material = env.client.post(
        "/api/v1/pharmacy/materials",
        json={
            "material_name": "商品说明书审核资料",
            "material_version": "DOC-v6.1",
            "kind": "商品说明书审核资料",
            "scope": "内部专业资料核查",
            "source": "商品资料库",
            "document_ref": "K-DOC-v6.1",
            "pharmacist_id": str(PHARMACIST),
            "pharmacist_name": "SIMULATED药师",
        },
        headers=env.headers({"pharmacy_material.create"}, key="material-1"),
    )
    assert material.status_code == 201, material.text
    material_id = material.json()["material_id"]

    task = env.client.post(
        "/api/v1/pharmacy/tasks",
        json={
            "task_number": "DOC-1107-0132",
            "subject": "商品说明书版本核查",
            "purpose": "资料查询",
            "material_id": material_id,
            "pharmacist_id": str(PHARMACIST),
            "pharmacist_name": "SIMULATED药师",
        },
        headers=env.headers({"pharmacy_task.create"}, key="task-1"),
    )
    assert task.status_code == 201, task.text
    return material_id, task.json()["task_id"]


def test_list_and_query_material(env: Any) -> None:
    material_id, task_id = seed_material_and_task(env)
    listing = env.client.get(
        "/api/v1/pharmacy/tasks?limit=50",
        headers=env.headers({"pharmacy_task.read"}),
    )
    assert listing.status_code == 200, listing.text
    assert any(item["task_id"] == task_id for item in listing.json()["items"])

    query = env.client.post(
        "/api/v1/pharmacy/queries",
        json={
            "material_kind": "商品说明书审核资料",
            "purpose": "资料版本核查",
            "query_text": "核对当前资料版本、适用范围与核查记录",
        },
        headers=env.headers({"pharmacy_material.read"}),
    )
    assert query.status_code == 200, query.text
    result = query.json()
    assert result["material"]["material_id"] == material_id
    assert result["material"]["material_version"] == "DOC-v6.1"


def test_review_confirm_updates_task(env: Any) -> None:
    material_id, task_id = seed_material_and_task(env)
    review = env.client.post(
        "/api/v1/pharmacy/reviews",
        json={
            "material_id": material_id,
            "conclusion": "资料版本一致",
            "decision": "确认当前记录",
            "basis": "已核对当前对象、资料版本与授权范围",
            "verified": True,
        },
        headers=env.headers({"pharmacy_review.create"}, key="review-1"),
    )
    assert review.status_code == 201, review.text
    assert review.json()["conclusion"] == "资料版本一致"
    assert env.count_audit("pharmacy.review.created") == 1

    task = env.client.get(
        f"/api/v1/pharmacy/tasks/{task_id}",
        headers=env.headers({"pharmacy_task.read"}),
    )
    assert task.json()["status"] == "已完成"


def test_review_transfer_requires_position(env: Any) -> None:
    material_id, _ = seed_material_and_task(env)
    missing = env.client.post(
        "/api/v1/pharmacy/reviews",
        json={
            "material_id": material_id,
            "conclusion": "转交专业岗位",
            "decision": "确认当前记录",
            "basis": "需要质量管理岗位复核",
            "verified": True,
            "transfer_position": None,
        },
        headers=env.headers({"pharmacy_review.create"}, key="review-transfer"),
    )
    assert missing.status_code == 422, missing.text


def test_permission_denied(env: Any) -> None:
    denied = env.client.get(
        "/api/v1/pharmacy/tasks?limit=50",
        headers=env.headers(set(), actor=OTHER),
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "PHARMACY_SCOPE_DENIED"
