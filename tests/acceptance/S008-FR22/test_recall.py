from typing import Any
from uuid import uuid4

ALL_GRANTS = {
    "recall.notice.read",
    "recall.notice.write",
    "recall.scope.confirm",
    "recall.task.assign",
    "recall.disposal.record",
}


def test_recall_full_lifecycle_partial_stays_open_until_all_disposed(recall: Any) -> None:
    listing = recall.client.get(
        "/api/v1/recall/notices",
        headers=recall.headers(ALL_GRANTS),
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 3
    target = next(
        item for item in listing.json()["items"] if item["recall_number"] == "QC-202611-008"
    )
    rid = target["recall_id"]

    # 未确认范围禁止分配任务
    blocked_assign = recall.client.post(
        f"/api/v1/recall/notices/{rid}/assign",
        json={
            "assignee_name": "王静",
            "deadline_at": "2026-11-30 18:00",
            "requirement": "仅处理 LOT-260912",
        },
        headers=recall.headers(ALL_GRANTS, key="assign-before-confirm"),
    )
    assert blocked_assign.status_code == 409
    assert blocked_assign.json()["code"] == "RECALL_SCOPE_NOT_CONFIRMED"

    confirmed = recall.client.post(
        f"/api/v1/recall/notices/{rid}/confirm-scope",
        json={"basis": "已核对全部分销批次流向"},
        headers=recall.headers(ALL_GRANTS, key="confirm-scope-1"),
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["scope_confirmed"] is True

    assigned = recall.client.post(
        f"/api/v1/recall/notices/{rid}/assign",
        json={
            "assignee_name": "王静",
            "deadline_at": "2026-11-30 18:00",
            "requirement": "仅处理 LOT-260912，按实盘数量、隔离数量和处置证据分别回传。",
        },
        headers=recall.headers(ALL_GRANTS, key="assign-after-confirm"),
    )
    assert assigned.status_code == 200
    tasks = assigned.json()["tasks"]
    assert len(tasks) == 2

    # 仅处置第 1 家门店 -> 必须保持 PartiallyDisposed，不得关闭整体
    first_disposal = recall.client.post(
        f"/api/v1/recall/tasks/{tasks[0]['task_id']}/disposal",
        json={
            "disposed_qty": 120,
            "quarantined_qty": 120,
            "evidence_note": "已完成封存并取得门店实盘回执",
        },
        headers=recall.headers(ALL_GRANTS, key="dispose-1"),
    )
    assert first_disposal.status_code == 200
    assert first_disposal.json()["status"] == "PartiallyDisposed"
    assert first_disposal.json()["pending_task_count"] == 1
    assert first_disposal.json()["completed_task_count"] == 1

    # 处置第 2 家门店后 -> 全部完成才关闭
    second_disposal = recall.client.post(
        f"/api/v1/recall/tasks/{tasks[1]['task_id']}/disposal",
        json={
            "disposed_qty": 80,
            "quarantined_qty": 80,
            "evidence_note": "已完成封存并回传 WMS 单据",
        },
        headers=recall.headers(ALL_GRANTS, key="dispose-2"),
    )
    assert second_disposal.status_code == 200
    assert second_disposal.json()["status"] == "Completed"
    assert second_disposal.json()["pending_task_count"] == 0


def test_trace_gap_blocks_confirm_until_resolved(recall: Any) -> None:
    listing = recall.client.get(
        "/api/v1/recall/notices",
        headers=recall.headers(ALL_GRANTS),
    )
    gap_notice = next(
        item for item in listing.json()["items"] if item["recall_number"] == "QC-V4-011"
    )
    rid = gap_notice["recall_id"]

    blocked = recall.client.post(
        f"/api/v1/recall/notices/{rid}/confirm-scope",
        json={"basis": "尝试跳过流向缺口确认"},
        headers=recall.headers(ALL_GRANTS, key="confirm-gap-blocked"),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "RECALL_TRACE_GAP_UNRESOLVED"

    resolved = recall.client.post(
        f"/api/v1/recall/notices/{rid}/resolve-gap",
        json={"verification_basis": "已核对在途运单并定位到深圳南山店签收"},
        headers=recall.headers(ALL_GRANTS, key="resolve-gap-1"),
    )
    assert resolved.status_code == 200
    assert resolved.json()["has_trace_gap"] is False

    confirmed = recall.client.post(
        f"/api/v1/recall/notices/{rid}/confirm-scope",
        json={"basis": "缺口已关闭，确认完整范围"},
        headers=recall.headers(ALL_GRANTS, key="confirm-after-resolve"),
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["scope_confirmed"] is True


def test_cross_org_isolation_and_permission_denied(recall: Any) -> None:
    denied = recall.client.get(
        "/api/v1/recall/notices",
        headers=recall.headers(set()),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "RECALL_SCOPE_DENIED"

    other_org = recall.client.get(
        "/api/v1/recall/notices",
        headers=recall.headers(ALL_GRANTS, org_id=uuid4()),
    )
    assert other_org.status_code == 200
    assert other_org.json()["total"] == 0
