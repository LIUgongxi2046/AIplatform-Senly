from typing import Any
from uuid import uuid4

from tests.acceptance.operations_support import (
    EMPLOYEE,
    MANAGER,
    STORE_A,
    OperationsEnvironment,
    issue_payload,
    metric_payload,
)

GRANTS = {"metric.read", "analysis.issue.create", "analysis.issue.read"}


def query(environment: OperationsEnvironment, **changes: object) -> dict[str, Any]:
    response = environment.client.post(
        "/api/v1/metrics/query",
        json=metric_payload(**changes),
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_metric_query_returns_deterministic_values_and_source_versions(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    result = query(environment)
    assert result["metric_version"] == "v1.6"
    assert result["mapping_version"] == "map-2026.11"
    assert result["source_version"] == "erp-sales-20261107-1025"
    assert result["quality_state"] == "Verified"
    assert result["conclusion_allowed"] is True
    assert result["can_create_issue"] is True
    values = {item["code"]: item for item in result["metrics"]}
    assert values["net_sales"]["value"] == "281740"
    assert values["net_sales"]["formula"] == "销售实收金额 − 已完成退款金额"
    assert values["orders"]["value"] == "3811"
    assert values["average_order_value"]["numerator"] == "281740"
    assert values["average_order_value"]["denominator"] == "3811"
    assert values["average_order_value"]["value"] == "73.93"
    assert len(result["ranking"]) == 4
    assert result["ranking"][0]["store_name"] == "广州天河体育西店"
    assert len(result["stores"]) == 4
    assert len(result["trend"]) == 7
    assert environment.metrics.calls == 1


def test_metric_detail_reads_the_same_query_and_definition(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    result = query(environment)
    detail = environment.client.get(
        f"/api/v1/metrics/net_sales?query={result['query_id']}",
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert detail.status_code == 200, detail.text
    document = detail.json()
    assert document["query_id"] == result["query_id"]
    assert document["metric_code"] == "net_sales"
    assert document["metric_version"] == "v1.6"
    assert document["formula"] == "销售实收金额 − 已完成退款金额"
    assert document["quality_label"] == "已核查"
    assert [item["store_name"] for item in document["values"]] == [
        "广州天河体育西店",
        "广州越秀中山店",
        "佛山禅城祖庙店",
        "东莞南城鸿福店",
    ]
    assert len(document["trend"]) == 7


def test_issue_creation_binds_evidence_owner_deadline_and_is_idempotent(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    result = query(environment)
    payload = issue_payload(str(result["query_id"]))
    created = environment.client.post(
        "/api/v1/analysis/issues",
        json=payload,
        headers=environment.headers(EMPLOYEE, GRANTS, key="issue-1"),
    )
    assert created.status_code == 201, created.text
    issue = created.json()
    assert issue["status"] == "PendingVerification"
    assert issue["status_label"] == "待验证"
    assert issue["owner_id"] == str(MANAGER)
    assert issue["due_date"] == "2026-12-08"
    assert issue["evidence_ref"] == "REPORT-1107-0842"
    assert issue["verification_materials"] == [
        "销售结算",
        "退款完成时点",
        "库存缺货快照",
    ]
    assert issue["version"] == "1"
    assert environment.count_audit("createAnalysisIssue") == 1

    replay = environment.client.post(
        "/api/v1/analysis/issues",
        json=payload,
        headers=environment.headers(EMPLOYEE, GRANTS, key="issue-1"),
    )
    assert replay.status_code == 201
    assert replay.json()["issue_id"] == issue["issue_id"]
    assert environment.table_count("analysis_issue") == 1
    assert environment.count_audit("createAnalysisIssue") == 1

    conflict = environment.client.post(
        "/api/v1/analysis/issues",
        json=issue_payload(str(result["query_id"]), priority="低"),
        headers=environment.headers(EMPLOYEE, GRANTS, key="issue-1"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    read_back = environment.client.get(
        f"/api/v1/analysis/issues/{issue['issue_id']}",
        headers=environment.headers(EMPLOYEE, {"analysis.issue.read"}),
    )
    assert read_back.status_code == 200
    assert read_back.json()["hypothesis"] == payload["hypothesis"]


def test_stale_watermark_blocks_conclusion_and_issue(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    result = query(environment, from_date="2026-10-01")
    assert result["quality_state"] == "Stale"
    assert result["quality_label"] == "数据过期"
    assert result["conclusion_allowed"] is False
    assert result["can_create_issue"] is False
    assert result["missing_reason"] == "所选周期超过已核查数据水位"
    blocked = environment.client.post(
        "/api/v1/analysis/issues",
        json=issue_payload(str(result["query_id"])),
        headers=environment.headers(EMPLOYEE, GRANTS, key="stale-issue"),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "METRIC_CONCLUSION_BLOCKED"
    assert environment.table_count("analysis_issue") == 0


def test_unauthorized_store_is_rejected_without_leaking_values(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    environment.metrics.unauthorized_stores = {str(STORE_A)}
    denied = environment.client.post(
        "/api/v1/metrics/query",
        json=metric_payload(),
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "METRIC_SCOPE_DENIED"
    assert "281740" not in denied.text
    assert environment.table_count("metric_query") == 0

    unknown_store = environment.client.post(
        "/api/v1/metrics/query",
        json=metric_payload(store_ids=[str(uuid4())]),
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert unknown_store.status_code == 403
    assert unknown_store.json()["code"] == "METRIC_SCOPE_DENIED"

    missing_grant = environment.client.post(
        "/api/v1/metrics/query",
        json=metric_payload(),
        headers=environment.headers(EMPLOYEE, set()),
    )
    assert missing_grant.status_code == 403


def test_issue_requires_matching_metric_version(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    result = query(environment)
    mismatched = environment.client.post(
        "/api/v1/analysis/issues",
        json=issue_payload(str(result["query_id"]), metric_version="v1.5"),
        headers=environment.headers(EMPLOYEE, GRANTS, key="version-mismatch"),
    )
    assert mismatched.status_code == 422
    assert mismatched.json()["code"] == "METRIC_VERSION_MISMATCH"
    assert environment.table_count("analysis_issue") == 0


def test_list_issues_and_explain_metric_report(
    operations_environment: OperationsEnvironment,
) -> None:
    environment = operations_environment
    result = query(environment)
    explain_ok = environment.client.post(
        "/api/v1/metrics/explain",
        json={"query_id": result["query_id"], "metric_code": "net_sales"},
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert explain_ok.status_code == 200, explain_ok.text
    explained = explain_ok.json()
    assert explained["metric_code"] == "net_sales"
    assert explained["model_call_id"] == "call-sim-metric-001"
    assert "281740" in explained["summary"]
    assert environment.count_audit("explainMetricReport") == 1

    created = environment.client.post(
        "/api/v1/analysis/issues",
        json=issue_payload(str(result["query_id"])),
        headers=environment.headers(EMPLOYEE, GRANTS, key="issue-list-1"),
    )
    assert created.status_code == 201
    listed = environment.client.get(
        "/api/v1/analysis/issues?metric_code=net_sales&status=PendingVerification",
        headers=environment.headers(EMPLOYEE, {"analysis.issue.read"}),
    )
    assert listed.status_code == 200, listed.text
    page = listed.json()
    assert page["total"] == 1
    assert page["items"][0]["issue_id"] == created.json()["issue_id"]

    stale_result = query(environment, from_date="2026-10-01")
    explain_blocked = environment.client.post(
        "/api/v1/metrics/explain",
        json={"query_id": stale_result["query_id"], "metric_code": "net_sales"},
        headers=environment.headers(EMPLOYEE, GRANTS),
    )
    assert explain_blocked.status_code == 409
    assert explain_blocked.json()["code"] == "METRIC_CONCLUSION_BLOCKED"
