from typing import Any

from tests.acceptance.operations_support import (
    CASE_IDS,
    EMPLOYEE,
    MANAGER,
    OperationsEnvironment,
    recommendation_patch,
)

GRANTS = {
    "inventory.sync",
    "inventory.read",
    "inventory.recommendation.write",
    "inventory.recommendation.read",
}
CASE = CASE_IDS["INV-0248"]


def sync(environment: OperationsEnvironment) -> None:
    response = environment.client.post(
        "/api/v1/inventory/exceptions/sync",
        headers=environment.headers(MANAGER, GRANTS),
    )
    assert response.status_code == 200, response.text


def create_recommendation(
    environment: OperationsEnvironment,
    case_id: str = str(CASE),
    key: str = "recommend-1",
) -> dict[str, Any]:
    response = environment.client.post(
        f"/api/v1/inventory/exceptions/{case_id}/recommendations",
        json={"reason": "按当前库存快照计算"},
        headers=environment.headers(EMPLOYEE, GRANTS, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_sync_registers_source_facts_with_scope_and_status_labels(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    sync(environment)
    assert environment.table_count("inventory_exception") == 5
    listing = environment.client.get(
        "/api/v1/inventory/exceptions?limit=8",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert listing.status_code == 200, listing.text
    page = listing.json()
    assert page["total"] == 5
    assert page["next_cursor"] is None
    by_number = {item["case_number"]: item for item in page["items"]}
    assert by_number["INV-0248"]["current_stock"] == "24"
    assert by_number["INV-0248"]["safety_stock"] == "80"
    assert by_number["INV-0248"]["status"] == "Pending"
    assert by_number["INV-0248"]["status_label"] == "待处理"
    assert by_number["INV-0248"]["next_step"] == "计算处置建议"
    assert by_number["INV-0248"]["can_recommend"] is True
    assert by_number["INV-0248"]["source"] == "WMS / ERP"

    summary = environment.client.get(
        "/api/v1/inventory/exceptions/summary",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert summary.status_code == 200
    counts = summary.json()
    assert counts["total"] == 5
    assert counts["low_stock"] == 3
    assert counts["counts"]["待处理"] == 5

    filtered = environment.client.get(
        "/api/v1/inventory/exceptions?status=Pending&query=%E7%BB%B4%E7%94%9F%E7%B4%A0C",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["product_name"] == "维生素C片"

    paged = environment.client.get(
        "/api/v1/inventory/exceptions?limit=2",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert paged.status_code == 200
    assert len(paged.json()["items"]) == 2
    assert paged.json()["next_cursor"] == "2"
    second = environment.client.get(
        "/api/v1/inventory/exceptions?limit=2&cursor=2",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert second.status_code == 200
    assert len(second.json()["items"]) == 2


def test_recommendation_uses_snapshot_and_rule_then_confirm_binds_version(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    sync(environment)
    detail = environment.client.get(
        f"/api/v1/inventory/exceptions/{CASE}",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert detail.status_code == 200
    assert detail.json()["batch"] == "LOT-261005"
    assert detail.json()["daily_sales"] == "12"

    created = create_recommendation(environment)
    assert created["quantity"] == "56"
    assert created["unit"] == "盒"
    assert created["rule_version"] == "RULE-INV-1.0"
    assert created["snapshot_version"] == "wms-20261107-1024"
    assert "安全库存 80盒 − 当前可用 24盒" in str(created["basis"])
    assert created["status"] == "Pending"
    assert created["can_confirm"] is True
    assert environment.count_audit("createInventoryRecommendation") == 1

    recommendation_id = str(created["recommendation_id"])
    confirmed = environment.client.patch(
        f"/api/v1/inventory/recommendations/{recommendation_id}",
        json=recommendation_patch(),
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="confirm-1", version=str(created["version"])
        ),
    )
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["status"] == "Confirmed"
    assert body["status_label"] == "已确认"
    assert body["quantity"] == "56"
    assert body["confirmed_by"] == str(EMPLOYEE)
    assert body["version"] == "2"
    assert body["can_apply"] is True
    assert environment.count_audit("confirmInventoryRecommendation") == 1

    replay = environment.client.patch(
        f"/api/v1/inventory/recommendations/{recommendation_id}",
        json=recommendation_patch(),
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="confirm-1", version=str(created["version"])
        ),
    )
    assert replay.status_code == 200
    assert replay.json()["recommendation_id"] == recommendation_id
    assert replay.json()["version"] == "2"

    stale = environment.client.patch(
        f"/api/v1/inventory/recommendations/{recommendation_id}",
        json=recommendation_patch(),
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="confirm-2", version=str(created["version"])
        ),
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "RESOURCE_VERSION_CONFLICT"

    read_back = environment.client.get(
        f"/api/v1/inventory/recommendations/{recommendation_id}",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert read_back.status_code == 200
    assert read_back.json()["status"] == "Confirmed"


def test_source_version_change_blocks_old_recommendation(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    sync(environment)
    created = create_recommendation(environment)
    environment.inventory.advance(
        CASE, stock="20", version="wms-20261107-1100"
    )
    blocked = environment.client.patch(
        f"/api/v1/inventory/recommendations/{created['recommendation_id']}",
        json=recommendation_patch(),
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="stale-confirm", version=str(created["version"])
        ),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "RECOMMENDATION_STALE"
    assert environment.table_count("inventory_recommendation") == 1


def test_missing_unit_or_no_shortage_prevents_recommendation(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    sync(environment)
    environment.inventory.advance(CASE_IDS["INV-0246"], unit="")
    missing_unit = environment.client.post(
        f"/api/v1/inventory/exceptions/{CASE_IDS['INV-0246']}/recommendations",
        json={},
        headers=environment.headers(EMPLOYEE, GRANTS, key="missing-unit"),
    )
    assert missing_unit.status_code == 409
    assert missing_unit.json()["code"] == "INVENTORY_UNIT_UNAVAILABLE"

    environment.inventory.advance(
        CASE_IDS["INV-0247"], stock="400", version="wms-20261107-1100"
    )
    no_shortage = environment.client.post(
        f"/api/v1/inventory/exceptions/{CASE_IDS['INV-0247']}/recommendations",
        json={},
        headers=environment.headers(EMPLOYEE, GRANTS, key="no-shortage"),
    )
    assert no_shortage.status_code == 409
    assert no_shortage.json()["code"] == "INVENTORY_SHORTAGE_RESOLVED"
    assert environment.table_count("inventory_recommendation") == 0


def test_inventory_permissions_and_idempotent_recommendation(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    sync(environment)
    denied = environment.client.get(
        "/api/v1/inventory/exceptions",
        headers=environment.headers(EMPLOYEE, set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "OPERATIONS_SCOPE_DENIED"

    created = create_recommendation(environment)
    replay = environment.client.post(
        f"/api/v1/inventory/exceptions/{CASE}/recommendations",
        json={"reason": "按当前库存快照计算"},
        headers=environment.headers(EMPLOYEE, GRANTS, key="recommend-1"),
    )
    assert replay.status_code == 201
    assert replay.json()["recommendation_id"] == created["recommendation_id"]
    assert environment.table_count("inventory_recommendation") == 1
    assert environment.count_audit("createInventoryRecommendation") == 1

    conflict = environment.client.post(
        f"/api/v1/inventory/exceptions/{CASE}/recommendations",
        json={"reason": "其他理由"},
        headers=environment.headers(EMPLOYEE, GRANTS, key="recommend-1"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
