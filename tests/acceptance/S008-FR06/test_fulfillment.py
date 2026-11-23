from typing import Any

from sqlalchemy import text

from tests.acceptance.fulfillment_support import (
    EMPLOYEE,
    FULFILLMENT_GRANTS,
    FulfillmentEnvironment,
    prepare_approved_approval,
    register_fulfillment,
    submit_document,
)


def prepare_fulfillment(environment: FulfillmentEnvironment) -> dict[str, Any]:
    approval = prepare_approved_approval(environment)
    submitted = submit_document(environment, approval)
    return register_fulfillment(environment, submitted)


def ingest(
    environment: FulfillmentEnvironment,
    fulfillment: dict[str, Any],
    *,
    key: str,
    source_event_id: str,
    source_version: int,
    kind: str,
    shipped_quantity: str | None = None,
    received_quantity: str | None = None,
    occurred_at: str = "2026-11-08T09:00:00Z",
    detail: str = "SIMULATED-WMS 来源事件",
    quality_state: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "source_event_id": source_event_id,
        "source_version": source_version,
        "kind": kind,
        "occurred_at": occurred_at,
        "detail": detail,
        "source_system": "SIMULATED-WMS",
        "payload": {"source_event_id": source_event_id},
    }
    if shipped_quantity is not None:
        body["shipped_quantity"] = shipped_quantity
    if received_quantity is not None:
        body["received_quantity"] = received_quantity
    if quality_state is not None:
        body["quality_state"] = quality_state
    response = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{fulfillment['fulfillment_id']}/events",
        json=body,
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key=key),
    )
    assert response.status_code == 200, response.text
    return response.json()


def receive(
    environment: FulfillmentEnvironment,
    fulfillment: dict[str, Any],
    *,
    key: str,
    quantity: str,
    version: str,
    quality_state: str | None = None,
    reason: str = "门店按批次核对实收数量",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "received_quantity": quantity,
        "reason": reason,
        "verified": True,
        "expected_version": version,
    }
    if quality_state is not None:
        body["quality_state"] = quality_state
        body["quality_note"] = "外观与温控记录已核对"
    response = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{fulfillment['fulfillment_id']}/receipts",
        json=body,
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_register_fulfillment_keeps_one_record_per_document(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    submitted = submit_document(environment, approval)
    fulfillment = register_fulfillment(environment, submitted)

    assert fulfillment["fulfillment_number"] == submitted["document"]["document_number"]
    assert fulfillment["document_number"] == submitted["document"]["document_number"]
    assert fulfillment["request_id"] == submitted["request_id"]
    assert fulfillment["status"] == "Pending"
    assert fulfillment["status_label"] == "待执行"
    assert fulfillment["ordered_quantity"] == "56"
    assert fulfillment["received_quantity"] == "0"
    assert fulfillment["can_receive"] is True
    assert fulfillment["events"][0]["kind"] == "registered"

    repeated = environment.client.post(
        "/api/v1/fulfillment/fulfillments",
        json={
            "document_number": submitted["document"]["document_number"],
            "warehouse": "广州中心仓",
            "ordered_quantity": "56",
            "expected_arrival": "2026-11-18T10:00:00Z",
            "responsible_id": str(environment.operations.environment_id),
            "responsible_name": "SIMULATED管理",
            "source_system": "SIMULATED-WMS",
        },
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="fulfillment-2"),
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["fulfillment_id"] == fulfillment["fulfillment_id"]
    assert environment.table_count("fulfillment_record") == 1
    assert environment.count_audit("registerFulfillment") == 1

    listed = environment.client.get(
        "/api/v1/fulfillment/fulfillments?limit=8",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["fulfillment_id"] == fulfillment["fulfillment_id"]

    detail = environment.client.get(
        f"/api/v1/fulfillment/fulfillments/{fulfillment['fulfillment_id']}",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["source_system"] == "SIMULATED-WMS"


def test_partial_receipt_stays_open_until_source_completion(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    fulfillment = prepare_fulfillment(environment)

    shipped = ingest(
        environment,
        fulfillment,
        key="event-shipped",
        source_event_id="EVT-SHIPPED-1",
        source_version=1,
        kind="shipped",
        shipped_quantity="56",
        detail="广州中心仓已完成出库并交付运输",
    )
    assert shipped["status"] == "Shipped"
    assert shipped["shipped_quantity"] == "56"

    partial = receive(
        environment,
        shipped,
        key="receipt-1",
        quantity="30",
        version=shipped["version"],
    )
    assert partial["status"] == "PartiallyReceived"
    assert partial["received_quantity"] == "30"
    assert partial["open_difference_count"] == 1
    difference = partial["differences"][0]
    assert difference["kind"] == "Quantity"
    assert difference["quantity"] == "26"
    assert difference["status_label"] == "待处理"

    incomplete = ingest(
        environment,
        partial,
        key="event-completed-early",
        source_event_id="EVT-COMPLETE-1",
        source_version=2,
        kind="completed",
        detail="原系统请求完成，但门店仍有未签收数量",
    )
    assert incomplete["status"] == "PartiallyReceived"
    assert incomplete["events"][-1]["applied"] is False
    assert "未满足全部签收与差异处理条件" in incomplete["events"][-1]["ignore_reason"]

    complete_receipt = receive(
        environment,
        incomplete,
        key="receipt-2",
        quantity="56",
        version=incomplete["version"],
    )
    assert complete_receipt["status"] == "Received"
    assert complete_receipt["received_quantity"] == "56"
    assert complete_receipt["open_difference_count"] == 1

    completed = ingest(
        environment,
        complete_receipt,
        key="event-completed-after-open-difference",
        source_event_id="EVT-COMPLETE-2",
        source_version=3,
        kind="completed",
        detail="原系统完成签收确认",
    )
    assert completed["status"] == "Received"
    assert completed["events"][-1]["applied"] is False

    with environment.engine.connect() as connection:
        document_state = connection.execute(
            text(
                "SELECT state FROM fulfillment.source_document "
                "WHERE environment_id=:environment AND document_number=:number"
            ),
            {
                "environment": str(environment.environment_id),
                "number": fulfillment["document_number"],
            },
        ).scalar_one()
    assert document_state == "Received"


def test_out_of_order_and_duplicate_events_do_not_overwrite_current_fact(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    fulfillment = prepare_fulfillment(environment)

    first = ingest(
        environment,
        fulfillment,
        key="event-1",
        source_event_id="EVT-SHIPPED-1",
        source_version=3,
        kind="shipped",
        shipped_quantity="56",
        detail="运输节点已出库",
    )
    second = ingest(
        environment,
        first,
        key="event-2",
        source_event_id="EVT-RECEIVED-1",
        source_version=4,
        kind="received",
        received_quantity="30",
        detail="门店签收 30 盒",
    )
    assert second["received_quantity"] == "30"

    stale = ingest(
        environment,
        second,
        key="event-stale",
        source_event_id="EVT-SHIPPED-STALE",
        source_version=2,
        kind="shipped",
        shipped_quantity="10",
        detail="迟到的旧发运事件",
    )
    assert stale["received_quantity"] == "30"
    assert stale["source_version"] == "4"
    assert stale["events"][-1]["source_event_id"] == "EVT-SHIPPED-STALE"
    assert stale["events"][-1]["applied"] is False
    assert "不晚于当前" in stale["events"][-1]["ignore_reason"]

    duplicated = ingest(
        environment,
        stale,
        key="event-duplicate",
        source_event_id="EVT-RECEIVED-1",
        source_version=4,
        kind="received",
        received_quantity="30",
        detail="重复投递的签收事件",
    )
    assert duplicated["received_quantity"] == "30"
    assert duplicated["source_version"] == "4"
    assert environment.table_count("fulfillment_event") == 4
    assert environment.count_audit("ignoreFulfillmentEvent") == 1
    assert environment.count_audit("ingestFulfillmentEvent") == 2

    latest = ingest(
        environment,
        duplicated,
        key="event-3",
        source_event_id="EVT-RECEIVED-2",
        source_version=5,
        kind="received",
        received_quantity="56",
        detail="门店补齐剩余签收数量",
    )
    assert latest["received_quantity"] == "56"
    assert latest["status"] == "Received"


def test_receipt_rejects_version_conflict_and_regression(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    fulfillment = prepare_fulfillment(environment)
    shipped = ingest(
        environment,
        fulfillment,
        key="event-shipped",
        source_event_id="EVT-SHIPPED-1",
        source_version=1,
        kind="shipped",
        shipped_quantity="56",
    )
    partial = receive(
        environment,
        shipped,
        key="receipt-1",
        quantity="20",
        version=shipped["version"],
    )

    conflict = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{partial['fulfillment_id']}/receipts",
        json={
            "received_quantity": "30",
            "reason": "旧版本页面重复提交",
            "verified": True,
            "expected_version": shipped["version"],
        },
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="receipt-conflict"),
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["code"] == "RESOURCE_VERSION_CONFLICT"

    regression = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{partial['fulfillment_id']}/receipts",
        json={
            "received_quantity": "10",
            "reason": "错误填写较少数量",
            "verified": True,
            "expected_version": partial["version"],
        },
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="receipt-regression"),
    )
    assert regression.status_code == 409, regression.text
    assert regression.json()["code"] == "RECEIPT_NOT_MONOTONIC"

    unverified = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{partial['fulfillment_id']}/receipts",
        json={
            "received_quantity": "30",
            "reason": "未核对直接提交",
            "verified": False,
            "expected_version": partial["version"],
        },
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="receipt-unverified"),
    )
    assert unverified.status_code == 422, unverified.text
    assert unverified.json()["code"] == "VERIFICATION_REQUIRED"


def test_difference_and_partial_completion_keep_responsibility(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    fulfillment = prepare_fulfillment(environment)
    shipped = ingest(
        environment,
        fulfillment,
        key="event-shipped",
        source_event_id="EVT-SHIPPED-1",
        source_version=1,
        kind="shipped",
        shipped_quantity="56",
    )
    partial = receive(
        environment,
        shipped,
        key="receipt-partial",
        quantity="30",
        version=shipped["version"],
        quality_state="Damaged",
        reason="外包装破损，已移交质量岗位复核",
    )
    assert partial["quality_state"] == "Damaged"
    kinds = [item["kind"] for item in partial["differences"]]
    assert "Quantity" in kinds
    assert "Quality" in kinds

    difference_response = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{partial['fulfillment_id']}/differences",
        json={
            "kind": "Cancel",
            "quantity": "0",
            "unit": "盒",
            "reason": "门店申请撤销剩余未发运数量",
            "verified": True,
            "expected_version": partial["version"],
        },
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="difference-cancel"),
    )
    assert difference_response.status_code == 201, difference_response.text
    updated = difference_response.json()
    assert updated["cancel_requested"] is True
    cancel = [item for item in updated["differences"] if item["kind"] == "Cancel"][0]
    assert cancel["responsible_name"] == "SIMULATED管理"
    assert cancel["status_label"] == "待处理"
    assert cancel["source_flow"] == "WMS 履约撤销申请"

    page = environment.client.get(
        "/api/v1/fulfillment/partial-completions?limit=8",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert page.status_code == 200, page.text
    assert page.json()["items"][0]["fulfillment_id"] == partial["fulfillment_id"]
    assert any("待接收 26 盒" in item for item in page.json()["pending_items"])
    assert any("待处理差异" in item for item in page.json()["pending_items"])

    recorded = environment.client.post(
        f"/api/v1/fulfillment/partial-completions/{partial['fulfillment_id']}/records",
        json={"reason": "已核对未完成范围并保留责任人", "verified": True},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="partial-1"),
    )
    assert recorded.status_code == 201, recorded.text
    assert environment.table_count("completion_review") == 1

    repeated = environment.client.post(
        f"/api/v1/fulfillment/partial-completions/{partial['fulfillment_id']}/records",
        json={"reason": "已核对未完成范围并保留责任人", "verified": True},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="partial-1"),
    )
    assert repeated.status_code == 201, repeated.text
    assert environment.table_count("completion_review") == 1
    assert environment.count_audit("recordPartialCompletion") == 1


def test_fulfillment_actions_reject_missing_authority(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    fulfillment = prepare_fulfillment(environment)

    denied_list = environment.client.get(
        "/api/v1/fulfillment/fulfillments",
        headers=environment.headers(
            EMPLOYEE, FULFILLMENT_GRANTS - {"fulfillment.record.read"}
        ),
    )
    assert denied_list.status_code == 403, denied_list.text
    assert denied_list.json()["code"] == "FULFILLMENT_SCOPE_DENIED"

    denied_event = environment.client.post(
        f"/api/v1/fulfillment/fulfillments/{fulfillment['fulfillment_id']}/events",
        json={
            "source_event_id": "EVT-DENIED-1",
            "source_version": 1,
            "kind": "shipped",
            "shipped_quantity": "56",
            "occurred_at": "2026-11-08T09:00:00Z",
            "detail": "无权提交的来源事件",
            "source_system": "SIMULATED-WMS",
        },
        headers=environment.headers(
            EMPLOYEE, FULFILLMENT_GRANTS - {"fulfillment.record.ingest"}, key="denied-event"
        ),
    )
    assert denied_event.status_code == 403, denied_event.text
    assert environment.table_count("fulfillment_event") == 1

    denied_partial = environment.client.get(
        "/api/v1/fulfillment/partial-completions",
        headers=environment.headers(
            EMPLOYEE, FULFILLMENT_GRANTS - {"fulfillment.partial.read"}
        ),
    )
    assert denied_partial.status_code == 403, denied_partial.text
