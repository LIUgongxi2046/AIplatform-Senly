from typing import Any
from uuid import UUID

from tests.acceptance.operations_support import (
    CASE_IDS,
    EMPLOYEE,
    MANAGER,
    OTHER,
    OperationsEnvironment,
    approval_payload,
    recommendation_patch,
)

GRANTS = {
    "inventory.sync",
    "inventory.read",
    "inventory.recommendation.write",
    "inventory.recommendation.read",
    "inventory.approval.create",
    "inventory.approval.read",
    "inventory.approval.decide",
    "inventory.approval.cancel",
}
CASE = CASE_IDS["INV-0248"]


def prepare(environment: OperationsEnvironment) -> dict[str, Any]:
    synced = environment.client.post(
        "/api/v1/inventory/exceptions/sync",
        headers=environment.headers(MANAGER, GRANTS),
    )
    assert synced.status_code == 200, synced.text
    created = environment.client.post(
        f"/api/v1/inventory/exceptions/{CASE}/recommendations",
        json={"reason": "按当前库存快照计算"},
        headers=environment.headers(EMPLOYEE, GRANTS, key="recommend"),
    )
    assert created.status_code == 201, created.text
    recommendation = created.json()
    confirmed = environment.client.patch(
        f"/api/v1/inventory/recommendations/{recommendation['recommendation_id']}",
        json=recommendation_patch(),
        headers=environment.headers(
            EMPLOYEE,
            GRANTS,
            key="confirm",
            version=str(recommendation["version"]),
        ),
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def create_approval(
    environment: OperationsEnvironment,
    recommendation: dict[str, Any],
    *,
    key: str = "approval-1",
    **changes: object,
) -> dict[str, Any]:
    response = environment.client.post(
        "/api/v1/inventory/approvals",
        json=approval_payload(
            str(recommendation["recommendation_id"]),
            str(recommendation["version"]),
            **changes,
        ),
        headers=environment.headers(EMPLOYEE, GRANTS, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def decide(
    environment: OperationsEnvironment,
    approval: dict[str, Any],
    *,
    key: str = "decide-1",
    decision: str = "approve",
    authority_ref: str = "AUTH-1107-0248",
    actor: UUID = MANAGER,
) -> dict[str, Any]:
    response = environment.client.post(
        f"/api/v1/inventory/approvals/{approval['approval_id']}/decisions",
        json={
            "decision": decision,
            "reason": "核对批准数量、金额与有效期后决定",
            "authority_ref": authority_ref,
        },
        headers=environment.headers(
            actor,
            GRANTS,
            key=key,
            version=str(approval["version"]),
        ),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_approval_binds_parameters_validity_and_original_decision(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    recommendation = prepare(environment)
    created = create_approval(environment, recommendation)
    assert created["quantity"] == "56"
    assert created["unit"] == "盒"
    assert created["amount"] == "672"
    assert created["unit_price"] == "12"
    assert created["status"] == "Pending"
    assert created["status_label"] == "待审批"
    assert created["recommendation_revision"] == "1"
    assert created["parameter_digest"] != ""
    assert created["timeliness"] == "AwaitingDecision"
    assert created["approved_quantity"] is None
    assert created["external_ref"] == "APVX-0001"
    assert "中心仓可用库存" in str(created["resource_check"])
    assert environment.count_audit("createInventoryApproval") == 1

    detail = environment.client.get(
        f"/api/v1/inventory/approvals/{created['approval_id']}",
        headers=environment.headers(MANAGER, GRANTS),
    )
    assert detail.status_code == 200
    assert detail.json()["parameter_digest"] == created["parameter_digest"]
    assert detail.json()["original_flow"] == "ERP 门店补货审批"

    approved = decide(environment, created)
    assert approved["status"] == "Approved"
    assert approved["status_label"] == "已批准"
    assert approved["decision"] == "approve"
    assert approved["approved_quantity"] == "56"
    assert approved["authority_ref"] == "AUTH-1107-0248"
    assert approved["version"] == "2"
    assert environment.count_audit("decideInventoryApproval") == 1

    replay = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/decisions",
        json={
            "decision": "approve",
            "reason": "核对批准数量、金额与有效期后决定",
            "authority_ref": "AUTH-1107-0248",
        },
        headers=environment.headers(
            MANAGER, GRANTS, key="decide-1", version=str(created["version"])
        ),
    )
    assert replay.status_code == 200
    assert replay.json()["status"] == "Approved"
    assert environment.count_audit("decideInventoryApproval") == 1

    second = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/decisions",
        json={
            "decision": "reject",
            "reason": "重复决定",
            "authority_ref": "AUTH-1107-9999",
        },
        headers=environment.headers(
            MANAGER, GRANTS, key="decide-2", version=str(approved["version"])
        ),
    )
    assert second.status_code == 409
    assert second.json()["code"] == "APPROVAL_STATE_BLOCKED"

    exception = environment.client.get(
        f"/api/v1/inventory/exceptions/{CASE}",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert exception.status_code == 200
    assert exception.json()["status"] == "Approved"


def test_expired_approval_blocks_decision_and_exposes_recovery(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    recommendation = prepare(environment)
    created = create_approval(environment, recommendation)
    environment.expire(str(created["approval_id"]))

    timeliness = environment.client.get(
        f"/api/v1/inventory/approvals/{created['approval_id']}/timeliness",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert timeliness.status_code == 200, timeliness.text
    document = timeliness.json()
    assert document["state"] == "Expired"
    assert document["label"] == "审批已超过有效期"
    assert document["recovery_route"] == "I05"
    assert document["can_resubmit"] is True
    assert document["approved_quantity"] is None
    assert document["current_stock"] == "24"

    blocked = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/decisions",
        json={
            "decision": "approve",
            "reason": "过期后尝试决定",
            "authority_ref": "AUTH-EXPIRED",
        },
        headers=environment.headers(
            MANAGER, GRANTS, key="expired-decide", version=str(created["version"])
        ),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "APPROVAL_EXPIRED"
    assert environment.count_audit("decideInventoryApproval") == 0


def test_parameter_change_blocks_decision_and_reports_recovery(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    recommendation = prepare(environment)
    created = create_approval(environment, recommendation)
    environment.inventory.advance(CASE, stock="20", version="wms-20261107-1100")

    timeliness = environment.client.get(
        f"/api/v1/inventory/approvals/{created['approval_id']}/timeliness",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert timeliness.status_code == 200
    assert timeliness.json()["state"] == "ParametersChanged"
    assert timeliness.json()["current_digest"] != timeliness.json()["parameter_digest"]
    assert timeliness.json()["current_stock"] == "20"

    blocked = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/decisions",
        json={
            "decision": "approve",
            "reason": "参数变化后尝试决定",
            "authority_ref": "AUTH-CHANGED",
        },
        headers=environment.headers(
            MANAGER, GRANTS, key="changed-decide", version=str(created["version"])
        ),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "APPROVAL_PARAMETERS_CHANGED"

    refreshed = environment.client.post(
        f"/api/v1/inventory/exceptions/{CASE}/recommendations",
        json={"reason": "库存变化后重新计算"},
        headers=environment.headers(EMPLOYEE, GRANTS, key="recompute"),
    )
    assert refreshed.status_code == 201, refreshed.text
    assert refreshed.json()["snapshot_version"] == "wms-20261107-1100"
    assert refreshed.json()["quantity"] == "60"
    assert refreshed.json()["revision"] == "2"


def test_decision_requires_independent_permission(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    recommendation = prepare(environment)
    created = create_approval(environment, recommendation)
    read_only = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/decisions",
        json={
            "decision": "approve",
            "reason": "无决定权限",
            "authority_ref": "AUTH-NONE",
        },
        headers=environment.headers(
            EMPLOYEE,
            {"inventory.approval.read"},
            key="no-decide",
            version=str(created["version"]),
        ),
    )
    assert read_only.status_code == 403
    assert read_only.json()["code"] == "OPERATIONS_SCOPE_DENIED"
    assert environment.count_audit("decideInventoryApproval") == 0


def test_only_applicant_cancels_pending_approval(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    recommendation = prepare(environment)
    created = create_approval(environment, recommendation)
    denial = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/cancel",
        json={"reason": "非申请人取消"},
        headers=environment.headers(
            OTHER, GRANTS, key="cancel-other", version=str(created["version"])
        ),
    )
    assert denial.status_code == 403
    assert denial.json()["code"] == "APPROVAL_CANCEL_DENIED"

    cancelled = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/cancel",
        json={"reason": "门店需求调整，取消本次申请"},
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="cancel-own", version=str(created["version"])
        ),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "Cancelled"
    assert cancelled.json()["timeliness"] == "Cancelled"
    assert cancelled.json()["can_resubmit"] is False

    exception = environment.client.get(
        f"/api/v1/inventory/exceptions/{CASE}",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert exception.status_code == 200
    assert exception.json()["status"] == "Pending"

    replay = environment.client.post(
        f"/api/v1/inventory/approvals/{created['approval_id']}/cancel",
        json={"reason": "门店需求调整，取消本次申请"},
        headers=environment.headers(
            EMPLOYEE, GRANTS, key="cancel-own", version=str(created["version"])
        ),
    )
    assert replay.status_code == 200
    assert replay.json()["status"] == "Cancelled"
    assert environment.count_audit("cancelInventoryApproval") == 1
