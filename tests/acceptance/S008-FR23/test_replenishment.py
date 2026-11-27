from typing import Any
from uuid import uuid4

ALL_GRANTS = {
    "replenishment.plan.read",
    "replenishment.plan.write",
    "replenishment.plan.adopt",
}


def test_fr16_inactive_forecast_guard(replenishment: Any) -> None:
    profile = replenishment.client.get(
        "/api/v1/replenishment/forecast-profile",
        headers=replenishment.headers(ALL_GRANTS),
    )
    assert profile.status_code == 200, profile.text
    assert profile.json()["service_status"] == "INACTIVE"

    invoked = replenishment.client.post(
        "/api/v1/forecast/invoke",
        headers=replenishment.headers(ALL_GRANTS),
    )
    assert invoked.status_code == 409, invoked.text
    assert invoked.json()["code"] == "FORECAST_SERVICE_INACTIVE"

    blocked_plan = replenishment.client.post(
        "/api/v1/replenishment/plans",
        json={
            "case_number": "INV-TEST-16",
            "sku": "SKU-016",
            "product_name": "感冒灵颗粒",
            "store_id": "STORE-01",
            "store_name": "测试门店",
            "unit": "盒",
            "unit_price_cny": "15.00",
            "lead_time_days": 2,
            "daily_sales": "5",
            "current_stock": 2,
            "in_transit_stock": 0,
            "safety_stock": 10,
            "pack_size": 1,
            "min_order_qty": 1,
            "budget_limit_cny": "1000.00",
            "use_independent_forecast_service": True,
        },
        headers=replenishment.headers(ALL_GRANTS, key="fr16-block"),
    )
    assert blocked_plan.status_code == 409
    assert blocked_plan.json()["code"] == "FORECAST_SERVICE_INACTIVE"


def test_confirm_and_adopt_replenishment_plan(replenishment: Any) -> None:
    listing = replenishment.client.get(
        "/api/v1/replenishment/plans",
        headers=replenishment.headers(ALL_GRANTS),
    )
    assert listing.status_code == 200
    plan = next(
        item for item in listing.json()["items"] if item["case_number"] == "INV-0248"
    )
    pid = plan["plan_id"]

    # 超预算调整必须拒绝
    over_budget = replenishment.client.patch(
        f"/api/v1/replenishment/plans/{pid}",
        json={
            "recommended_qty": 100,
            "adjustment_reason": "超出预算测试",
            "expected_snapshot_version": 1,
        },
        headers=replenishment.headers(ALL_GRANTS, key="confirm-over-budget"),
    )
    assert over_budget.status_code == 409
    assert over_budget.json()["code"] == "REPLENISHMENT_INFEASIBLE"

    confirmed = replenishment.client.patch(
        f"/api/v1/replenishment/plans/{pid}",
        json={
            "recommended_qty": 60,
            "adjustment_reason": "补足安全库存与两天交期消耗",
            "expected_snapshot_version": 1,
        },
        headers=replenishment.headers(ALL_GRANTS, key="confirm-valid"),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "Confirmed"
    assert confirmed.json()["estimated_cost_cny"] == "1440.00"

    adopted = replenishment.client.post(
        f"/api/v1/replenishment/plans/{pid}/adopt",
        json={"expected_snapshot_version": 1, "note": "采纳并交 FR04 审批"},
        headers=replenishment.headers(ALL_GRANTS, key="adopt-1"),
    )
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()["status"] == "Adopted"
    assert adopted.json()["adopted_approval_id"] is not None

    # 幂等重放不重复触发
    replay = replenishment.client.post(
        f"/api/v1/replenishment/plans/{pid}/adopt",
        json={"expected_snapshot_version": 1, "note": "采纳并交 FR04 审批"},
        headers=replenishment.headers(ALL_GRANTS, key="adopt-1"),
    )
    assert replay.status_code == 200
    assert replay.json()["adopted_approval_id"] == adopted.json()["adopted_approval_id"]


def test_snapshot_change_blocks_old_adoption(replenishment: Any) -> None:
    created = replenishment.client.post(
        "/api/v1/replenishment/plans",
        json={
            "case_number": "INV-SNAP-01",
            "sku": "SKU-SNAP",
            "product_name": "布洛芬缓释胶囊",
            "store_id": "STORE-02",
            "store_name": "越秀店",
            "unit": "盒",
            "unit_price_cny": "20.00",
            "lead_time_days": 3,
            "daily_sales": "10",
            "current_stock": 5,
            "in_transit_stock": 0,
            "safety_stock": 20,
            "pack_size": 5,
            "min_order_qty": 10,
            "budget_limit_cny": "2000.00",
        },
        headers=replenishment.headers(ALL_GRANTS, key="create-snap-1"),
    )
    assert created.status_code == 201
    pid = created.json()["plan_id"]

    replenishment.client.patch(
        f"/api/v1/replenishment/plans/{pid}",
        json={
            "recommended_qty": 45,
            "adjustment_reason": "按初始快照确认",
            "expected_snapshot_version": 1,
        },
        headers=replenishment.headers(ALL_GRANTS, key="confirm-snap-1"),
    ).raise_for_status()

    refreshed = replenishment.client.post(
        f"/api/v1/replenishment/plans/{pid}/refresh-snapshot",
        json={"current_stock": 35, "in_transit_stock": 10, "lead_time_days": 3},
        headers=replenishment.headers(ALL_GRANTS, key="refresh-snap-1"),
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["stock_snapshot_version"] == 2
    assert refreshed.json()["status"] == "Superseded"

    # 旧快照参数禁止采纳
    stale_adopt = replenishment.client.post(
        f"/api/v1/replenishment/plans/{pid}/adopt",
        json={"expected_snapshot_version": 1, "note": "用旧快照采纳"},
        headers=replenishment.headers(ALL_GRANTS, key="adopt-stale"),
    )
    assert stale_adopt.status_code == 409
    assert stale_adopt.json()["code"] == "REPLENISHMENT_SNAPSHOT_CHANGED"


def test_cross_org_isolation_and_permission_denied(replenishment: Any) -> None:
    denied = replenishment.client.get(
        "/api/v1/replenishment/plans",
        headers=replenishment.headers(set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "REPLENISHMENT_SCOPE_DENIED"

    other_org = replenishment.client.get(
        "/api/v1/replenishment/plans",
        headers=replenishment.headers(ALL_GRANTS, org_id=uuid4()),
    )
    assert other_org.status_code == 200
    assert other_org.json()["total"] == 0
