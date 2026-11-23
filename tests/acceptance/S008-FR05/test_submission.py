from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import text

from tests.acceptance.fulfillment_support import (
    EMPLOYEE,
    FULFILLMENT_GRANTS,
    FulfillmentEnvironment,
    prepare_approved_approval,
    submission_payload,
    submit_document,
)


def test_preflight_and_submit_keep_one_business_document(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    preflight = environment.client.get(
        "/api/v1/fulfillment/submissions?case_number=INV-0248",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert preflight.status_code == 200, preflight.text
    assert preflight.json()["state"] == "Prepared"
    assert preflight.json()["can_submit"] is True
    assert all(check["passed"] for check in preflight.json()["checks"])
    assert preflight.json()["request_id"] is None

    first = submit_document(environment, approval, key="submit-1")
    assert first["state"] == "Accepted", first
    assert first["document"]["document_number"].startswith("DO-")
    assert first["attempt_count"] == 1
    assert first["checks"][0]["name"] == "审批状态"

    same_key = environment.client.post(
        "/api/v1/fulfillment/submissions",
        json=submission_payload(approval),
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="submit-1"),
    )
    assert same_key.status_code == 201, same_key.text
    assert same_key.json()["request_id"] == first["request_id"]
    assert same_key.json()["duplicate"] is False
    assert environment.source.submit_calls == 1

    other_key = submit_document(environment, approval, key="submit-2")
    assert other_key["request_id"] == first["request_id"]
    assert other_key["duplicate"] is True
    assert other_key["document"]["document_number"] == first["document"]["document_number"]
    assert environment.source.submit_calls == 1
    assert environment.table_count("source_document") == 1
    assert environment.table_count("source_request") == 1
    assert environment.count_audit("submitBusinessDocument") == 1
    assert environment.count_audit("businessDocumentAccepted") == 1


def test_execution_record_and_receipt_evidence_are_readable(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    submitted = submit_document(environment, approval)
    request_id = submitted["request_id"]

    execution = environment.client.get(
        f"/api/v1/fulfillment/submissions/{request_id}/execution",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert execution.status_code == 200, execution.text
    document = execution.json()
    assert [event["kind"] for event in document["events"]] == [
        "request.submitting",
        "request.accepted",
    ]
    assert document["request"]["document"]["state"] == "PendingOutbound"
    assert document["receipt"]["passed_count"] == 7
    assert document["receipt"]["total_count"] == 7
    assert document["receipt"]["integrity_state"] == "Complete"

    evidence = environment.client.get(
        f"/api/v1/fulfillment/submissions/{request_id}/evidence",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert evidence.status_code == 200, evidence.text
    body = evidence.json()
    assert body["request_number"] == submitted["request_number"]
    assert body["output_summary"].startswith("单据 DO-")
    assert all(check["passed"] for check in body["checks"])


def test_same_key_during_source_send_reads_original_and_keeps_final_receipt(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)

    def send() -> dict[str, Any]:
        return submit_document(environment, approval, key="original-send-key")

    environment.source.release_submit.clear()
    with ThreadPoolExecutor(max_workers=2) as pool:
        original = pool.submit(send)
        try:
            assert environment.source.submit_started.wait(timeout=10)
            repeated = pool.submit(send).result(timeout=10)
            assert repeated["state"] == "Submitting"
            assert repeated["document"] is None
            assert environment.source.submit_calls == 1
        finally:
            environment.source.release_submit.set()
        confirmed = original.result(timeout=20)

    assert confirmed["request_id"] == repeated["request_id"]
    assert confirmed["state"] == "Accepted"
    assert confirmed["latest_receipt"]["request_id"] == repeated["request_id"]
    assert send() == confirmed
    assert environment.source.submit_calls == 1
    assert environment.table_count("source_document") == 1
    assert environment.table_count("receipt_evidence") == 1


def test_unknown_result_only_queries_original_request(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    environment.source.fail_unknown = True
    unknown = submit_document(environment, approval, key="submit-unknown")
    assert unknown["state"] == "Unknown", unknown
    assert unknown["document"] is None

    repeated = submit_document(environment, approval, key="submit-unknown-2")
    assert repeated["state"] == "Unknown"
    assert repeated["duplicate"] is True
    assert environment.source.submit_calls == 1

    still_unknown = environment.client.post(
        f"/api/v1/fulfillment/submissions/{unknown['request_id']}/query",
        json={"reason": "按原业务键查询原请求"},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="query-1"),
    )
    assert still_unknown.status_code == 200, still_unknown.text
    assert still_unknown.json()["state"] == "Unknown"
    assert environment.source.submit_calls == 1

    environment.source.resolve_unknown = True
    resolved = environment.client.post(
        f"/api/v1/fulfillment/submissions/{unknown['request_id']}/query",
        json={"reason": "再次按原业务键查询原请求"},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="query-2"),
    )
    assert resolved.status_code == 200, resolved.text
    saved = resolved.json()
    assert saved["state"] == "Accepted"
    assert saved["request_id"] == unknown["request_id"]
    document = saved["document"]
    assert document["document_number"].startswith("DO-QUERY-")
    assert document["source_system"] == "SIMULATED-ERP"
    evidence = environment.client.get(
        f"/api/v1/fulfillment/submissions/{unknown['request_id']}/evidence",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert evidence.status_code == 200, evidence.text
    receipt = evidence.json()
    assert receipt == saved["latest_receipt"]
    assert receipt["request_id"] == unknown["request_id"]
    assert receipt["document_id"] == document["document_id"]
    assert receipt["source_event_id"] == document["source_event_id"]
    assert receipt["evidence_ref"] == document["source_event_id"]
    assert receipt["result_at"] == document["issued_at"]
    assert receipt["integrity_state"] == "Complete"
    repeated_query = environment.client.post(
        f"/api/v1/fulfillment/submissions/{unknown['request_id']}/query",
        json={"reason": "再次按原业务键查询原请求"},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="query-2"),
    )
    assert repeated_query.status_code == 200
    assert repeated_query.json() == saved
    for key, duplicate in (("submit-unknown", False), ("submit-unknown-2", True)):
        replayed_submission = submit_document(environment, approval, key=key)
        assert replayed_submission == {**saved, "duplicate": duplicate}
    early_query = environment.client.post(
        f"/api/v1/fulfillment/submissions/{unknown['request_id']}/query",
        json={"reason": "按原业务键查询原请求"},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="query-1"),
    )
    assert early_query.status_code == 200
    assert early_query.json() == saved
    assert environment.source.submit_calls == 1
    assert environment.source.query_calls == 2
    assert environment.table_count("receipt_evidence") == 1
    assert environment.count_audit("queryBusinessDocument") == 2


def test_concurrent_original_lookup_persists_one_receipt(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    environment.source.fail_unknown = True
    original = submit_document(environment, approval)
    assert original["state"] == "Unknown"
    environment.source.resolve_unknown = True
    def lookup() -> dict[str, Any]:
        response = environment.client.post(
            f"/api/v1/fulfillment/submissions/{original['request_id']}/query",
            json={"reason": "核查同一原请求的源单据"},
            headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="concurrent-query"),
        )
        assert response.status_code == 200, response.text
        return response.json()

    environment.source.release_query.clear()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(lookup)
        try:
            assert environment.source.query_started.wait(timeout=10)
            repeated = pool.submit(lookup).result(timeout=10)
            assert repeated["request_id"] == original["request_id"]
            assert repeated["state"] == "Unknown"
            assert repeated["latest_receipt"] is None
            changed = environment.client.post(
                f"/api/v1/fulfillment/submissions/{original['request_id']}/query",
                json={"reason": "在同一查询键更改原核查依据"},
                headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="concurrent-query"),
            )
            assert changed.status_code == 409
            assert changed.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
            assert environment.source.query_calls == 1
        finally:
            environment.source.release_query.set()
        result = first.result(timeout=20)
    assert result["state"] == "Accepted"
    assert lookup() == result
    assert environment.source.query_calls == 1
    assert result["latest_receipt"]["request_id"] == original["request_id"]
    assert environment.table_count("receipt_evidence") == 1
    assert environment.table_count("source_document") == 1
    assert environment.source.submit_calls == 1
    assert environment.count_audit("queryBusinessDocument") == 1


def test_rejection_and_permission_denial_are_visible(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    environment.source.reject = True
    rejected = submit_document(environment, approval, key="submit-reject")
    assert rejected["state"] == "Rejected", rejected
    assert rejected["document"] is None
    assert rejected["last_error_code"] == "INVENTORY_INSUFFICIENT"
    assert environment.count_audit("businessDocumentRejected") == 1

    query = environment.client.post(
        f"/api/v1/fulfillment/submissions/{rejected['request_id']}/query",
        json={"reason": "回读原系统已确认的拒绝"},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="query-rejected"),
    )
    assert query.status_code == 200, query.text
    assert query.json() == rejected
    assert environment.source.query_calls == 0

    denied = environment.client.post(
        "/api/v1/fulfillment/submissions",
        json=submission_payload(approval),
        headers=environment.headers(
            EMPLOYEE,
            FULFILLMENT_GRANTS - {"fulfillment.submission.submit"},
            key="submit-denied",
        ),
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "FULFILLMENT_SCOPE_DENIED"


def test_expired_approval_blocks_submission(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    environment.operations.expire(str(approval["approval_id"]))

    preflight = environment.client.get(
        "/api/v1/fulfillment/submissions?case_number=INV-0248",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert preflight.status_code == 200, preflight.text
    assert preflight.json()["can_submit"] is False
    assert any(
        check["name"] == "审批有效期" and check["passed"] is False
        for check in preflight.json()["checks"]
    )

    response = environment.client.post(
        "/api/v1/fulfillment/submissions",
        json=submission_payload(approval),
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="submit-expired"),
    )
    assert response.status_code == 409, response.text
    assert environment.table_count("source_request") == 0
    assert environment.source.submit_calls == 0


def test_duplicate_check_and_business_acceptance_are_recorded(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    submitted = submit_document(environment, approval)
    request_id = submitted["request_id"]

    objects = environment.client.get(
        "/api/v1/fulfillment/business-objects?limit=8",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert objects.status_code == 200, objects.text
    assert objects.json()["total"] == 1
    assert objects.json()["items"][0]["idempotency_key"] == submitted["idempotency_key"]

    detail = environment.client.get(
        f"/api/v1/fulfillment/duplicate-checks/{request_id}",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["same_key_count"] == 1
    assert detail.json()["write_attempts"] == 1
    assert detail.json()["duplicate"] is False

    first_record = environment.client.post(
        f"/api/v1/fulfillment/duplicate-checks/{request_id}/records",
        json={"reason": "核对幂等键与既有单据", "verified": True},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="check-1"),
    )
    assert first_record.status_code == 201, first_record.text
    assert len(first_record.json()["records"]) == 1
    repeated = environment.client.post(
        f"/api/v1/fulfillment/duplicate-checks/{request_id}/records",
        json={"reason": "核对幂等键与既有单据", "verified": True},
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="check-1"),
    )
    assert repeated.status_code == 201, repeated.text
    assert len(repeated.json()["records"]) == 1
    assert environment.table_count("recovery_record") == 1

    acceptance = environment.client.get(
        "/api/v1/fulfillment/business-acceptances?run_ref=RUN-1107-0841",
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS),
    )
    assert acceptance.status_code == 200, acceptance.text
    assert acceptance.json()["request"]["request_id"] == request_id
    assert acceptance.json()["can_confirm"] is True
    assert acceptance.json()["execution_state"] is None
    assert acceptance.json()["execution_label"] == "尚未取得"

    confirmed = environment.client.post(
        "/api/v1/fulfillment/business-acceptances",
        json={
            "run_ref": "RUN-1107-0841",
            "request_id": request_id,
            "decision": "Accepted",
            "reason": "原系统与接收人记录一致",
            "verified": True,
        },
        headers=environment.headers(EMPLOYEE, FULFILLMENT_GRANTS, key="accept-1"),
    )
    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()["acceptance"]["decision"] == "Accepted"
    assert confirmed.json()["can_confirm"] is False
    assert environment.count_audit("confirmBusinessAcceptance") == 1


def test_audit_records_are_appended_for_write_paths(
    fulfillment_environment: FulfillmentEnvironment,
) -> None:
    environment = fulfillment_environment
    approval = prepare_approved_approval(environment)
    submitted = submit_document(environment, approval)
    events: list[dict[str, Any]] = []
    with environment.engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT event_type,outcome FROM governance.audit_event "
                "WHERE environment_id=:environment AND object_ref=:reference "
                "ORDER BY event_type"
            ),
            {
                "environment": str(environment.environment_id),
                "reference": f"fulfillment_request/{submitted['request_id']}",
            },
        ).mappings()
        events = [dict(row) for row in rows]
    assert {event["event_type"] for event in events} == {"submitBusinessDocument"}
    assert environment.count_audit("businessDocumentAccepted") == 1
