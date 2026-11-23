from typing import Any
from uuid import UUID

READ = {"source_connection.read"}
WRITE_GRANTS = {
    "source_connection.read",
    "source_connection.update",
    "source_connection.validate",
    "source_connection.update_quality_rule",
}


def test_source_listing_summary_and_detail(data: Any) -> None:
    listing = data.client.get(
        "/api/v1/data/sources",
        headers=data.headers(READ),
    )
    assert listing.status_code == 200, listing.text
    payload = listing.json()
    assert payload["total"] == 10
    assert len(payload["items"]) == 10
    by_id = {item["source_id"]: item for item in payload["items"]}
    assert len({UUID(item["resource_id"]) for item in payload["items"]}) == payload["total"]
    assert by_id["SRC-SALES"]["name"] == "门店销售汇总"
    assert by_id["SRC-SALES"]["status_label"] == "正常"
    assert by_id["SRC-SUP"]["status_label"] == "部分失败"
    assert by_id["SRC-INV"]["key_fields"] == ["store_id", "product_id", "batch"]

    filtered = data.client.get(
        "/api/v1/data/sources",
        params={"status": "PARTIAL_FAILED"},
        headers=data.headers(READ),
    )
    assert filtered.status_code == 200, filtered.text
    assert [item["source_id"] for item in filtered.json()["items"]] == ["SRC-SUP"]

    searched = data.client.get(
        "/api/v1/data/sources",
        params={"query": "库存"},
        headers=data.headers(READ),
    )
    assert searched.status_code == 200, searched.text
    assert [item["source_id"] for item in searched.json()["items"]] == ["SRC-INV"]

    summary = data.client.get(
        "/api/v1/data/sources/summary",
        headers=data.headers(READ),
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()["total"] == 10
    assert summary.json()["counts"]["NORMAL"] == 9
    assert summary.json()["counts"]["PARTIAL_FAILED"] == 1

    detail = data.client.get(
        "/api/v1/data/sources/SRC-INV",
        headers=data.headers(READ),
    )
    assert detail.status_code == 200, detail.text
    view = detail.json()
    assert view["source_id"] == "SRC-INV"
    assert view["resource_id"] == by_id["SRC-INV"]["resource_id"]
    assert view["can_configure"] is True
    assert view["kind_label"] == "REST API"

    missing = data.client.get(
        "/api/v1/data/sources/SRC-UNKNOWN",
        headers=data.headers(READ),
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "DATA_RESOURCE_UNAVAILABLE"


def test_source_denied_without_grant(data: Any) -> None:
    denied = data.client.get(
        "/api/v1/data/sources",
        headers=data.headers({"data_sync.read"}),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "DATA_SCOPE_DENIED"


def test_source_update_requires_version_and_rejects_stale(data: Any) -> None:
    body = {
        "name": "门店库存明细",
        "kind": "REST_API",
        "license": "ERP 内部数据授权",
        "api_id": "connector/SRC-ERP-INV",
        "credential_ref": "VAULT-DATA-SRC-ERP-INV",
        "owner_name": "陈嘉宁",
        "scope": "广东 12 家门店",
        "frequency": "每小时",
    }
    without_version = data.client.patch(
        "/api/v1/data/sources/SRC-INV",
        json=body,
        headers=data.headers(WRITE_GRANTS, key="FR28-SRC-NOVERSION"),
    )
    assert without_version.status_code == 428
    assert without_version.json()["code"] == "DATA_VERSION_REQUIRED"

    current = data.client.get(
        "/api/v1/data/sources/SRC-INV",
        headers=data.headers(READ),
    ).json()
    updated = data.client.patch(
        "/api/v1/data/sources/SRC-INV",
        json=body,
        headers=data.headers(
            WRITE_GRANTS, key="FR28-SRC-001", version=current["version"]
        ),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == "2"
    assert updated.json()["frequency"] == "每小时"
    assert updated.json()["resource_id"] == current["resource_id"]

    stale = data.client.patch(
        "/api/v1/data/sources/SRC-INV",
        json=body,
        headers=data.headers(
            WRITE_GRANTS, key="FR28-SRC-002", version=current["version"]
        ),
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "DATA_VERSION_CONFLICT"


def test_source_validate_idempotency(data: Any) -> None:
    validated = data.client.post(
        "/api/v1/data/sources/SRC-INV/validate",
        json={},
        headers=data.headers(WRITE_GRANTS, key="FR28-VALIDATE-001"),
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["validation_state"] == "PASSED"
    assert validated.json()["validation_label"] == "配置校验通过"

    replay = data.client.post(
        "/api/v1/data/sources/SRC-INV/validate",
        json={},
        headers=data.headers(WRITE_GRANTS, key="FR28-VALIDATE-001"),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["source_id"] == validated.json()["source_id"]


def test_quality_rule_read_and_save(data: Any) -> None:
    rule = data.client.get(
        "/api/v1/data/sources/SRC-INV/quality-rule",
        headers=data.headers(READ),
    )
    assert rule.status_code == 200, rule.text
    view = rule.json()
    assert view["source_id"] == "SRC-INV"
    assert view["watermark_field"] == "snapshot_at"
    assert view["maximum_age_seconds"] == 600

    body = {
        "frequency": "每 5 分钟",
        "watermark_field": "snapshot_at",
        "key_fields": "store_id+product_id+batch",
        "null_ratio_limit": "0",
        "duplicate_ratio_limit": "0",
        "maximum_age_seconds": 300,
        "deletion_policy": "依据源系统删除事件同步",
    }
    without_version = data.client.post(
        "/api/v1/data/sources/SRC-INV/quality-rule",
        json=body,
        headers=data.headers(
            {"source_connection.update_quality_rule", "source_connection.read"},
            key="FR28-QR-NOVERSION",
        ),
    )
    assert without_version.status_code == 428

    saved = data.client.post(
        "/api/v1/data/sources/SRC-INV/quality-rule",
        json=body,
        headers=data.headers(
            {"source_connection.update_quality_rule", "source_connection.read"},
            key="FR28-QR-001",
            version=view["version"],
        ),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["maximum_age_seconds"] == 300
    assert saved.json()["maximum_age_label"] == "5 分钟"
