from typing import Any
from uuid import UUID

DEVELOPER = UUID("11111111-1111-4111-8111-111111111111")
OTHER = UUID("33333333-3333-4333-8333-333333333333")


def metric_payload(**changes: Any) -> dict[str, Any]:
    document = {
        "name": "净销售额",
        "identifier": "net_sales",
        "formula": "sales_received - completed_refunds",
        "dimensions": "组织、门店、商品、日期",
        "unit": "元",
        "currency": "CNY",
        "time_boundary": "营业日 00:00—23:59",
        "timezone": "Asia/Shanghai",
        "owner_id": str(DEVELOPER),
        "owner_name": "SIMULATED数据负责人",
        "source_ref": "SRC-ERP-SALES",
        "source_version": "v1.6",
        "calculation_scope": "销售额 − 退款额，按业务日期归属",
    }
    document.update(changes)
    return document


def mapping_payload(**changes: Any) -> dict[str, Any]:
    document = {
        "name": "门店",
        "identifier": "Store",
        "source_id": "MDM.store_id",
        "unified_id": "Store",
        "unit_rule": "实体",
        "constraint_text": "每个门店归属一个组织",
        "valid_from": "2026-11-01T00:00:00Z",
        "valid_until": None,
        "source_ref": "SRC-MDM",
        "source_version": "v2.1",
        "owner_id": str(DEVELOPER),
        "owner_name": "SIMULATED数据负责人",
    }
    document.update(changes)
    return document


def test_create_publish_and_directory(env: Any) -> None:
    create = env.client.post(
        "/api/v1/semantics/metrics",
        json=metric_payload(),
        headers=env.headers({"metric.create"}, key="metric-1"),
    )
    assert create.status_code == 201, create.text
    metric = create.json()
    assert metric["status"] == "Draft"
    assert metric["identifier"] == "net_sales"
    assert env.count_audit("semantics.metric.created") == 1

    publish = env.client.post(
        f"/api/v1/semantics/metrics/{metric['metric_id']}/publish",
        json={"reason": "数据口径已核验"},
        headers=env.headers({"metric.publish"}, key="publish-1"),
    )
    assert publish.status_code == 200, publish.text
    assert publish.json()["status"] == "Published"

    directory = env.client.get(
        "/api/v1/semantics/directory?limit=50",
        headers=env.headers({"metric.read"}),
    )
    assert directory.status_code == 200, directory.text
    items = directory.json()["items"]
    assert any(item["kind"] == "metric" and item["identifier"] == "net_sales" for item in items)


def test_object_mapping_in_directory(env: Any) -> None:
    created = env.client.post(
        "/api/v1/semantics/object-mappings",
        json=mapping_payload(),
        headers=env.headers({"object_mapping.create"}, key="mapping-1"),
    )
    assert created.status_code == 201, created.text

    directory = env.client.get(
        "/api/v1/semantics/directory?limit=50",
        headers=env.headers({"metric.read"}),
    )
    items = directory.json()["items"]
    assert any(item["kind"] == "object" and item["identifier"] == "Store" for item in items)


def test_permission_denied(env: Any) -> None:
    denied = env.client.post(
        "/api/v1/semantics/metrics",
        json=metric_payload(),
        headers=env.headers(set(), actor=OTHER, key="denied-1"),
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "SEMANTICS_SCOPE_DENIED"


def test_duplicate_identifier_conflict(env: Any) -> None:
    first = env.client.post(
        "/api/v1/semantics/metrics",
        json=metric_payload(),
        headers=env.headers({"metric.create"}, key="metric-dup-1"),
    )
    assert first.status_code == 201, first.text
    second = env.client.post(
        "/api/v1/semantics/metrics",
        json=metric_payload(),
        headers=env.headers({"metric.create"}, key="metric-dup-2"),
    )
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "SEMANTICS_IDENTIFIER_CONFLICT"


def test_publishing_replacement_preserves_previous_metric_definition(env: Any) -> None:
    path = "/api/v1/semantics/metrics"
    created = env.client.post(path, json=metric_payload(), headers=env.headers({"metric.create"}, key="v1"))
    assert created.status_code == 201, created.text
    original = f"{path}/{created.json()['metric_id']}"
    published = env.client.post(f"{original}/publish", json={"reason": "第一版指标口径已核验"},
                                headers=env.headers({"metric.publish"}, key="publish-v1"))
    assert published.status_code == 200, published.text
    revision_headers = env.headers({"metric.update_draft"}, key="draft-v2")
    revision_headers["If-Match"] = published.headers["ETag"]
    draft = env.client.post(f"{original}/revisions", json=metric_payload(name="门店净销售额"),
                            headers=revision_headers)
    assert draft.status_code == 201, draft.text
    assert draft.json()["version"] == "2"
    assert draft.json()["status"] == "Draft"
    read = env.headers({"metric.read"})
    listed = env.client.get(path, params={"status": "Published"}, headers=read).json()["items"]
    assert [item["metric_id"] for item in listed] == [created.json()["metric_id"]]
    replacement = env.client.post(f"{path}/{draft.json()['metric_id']}/publish",
                                  json={"reason": "新修订已经独立核验"},
                                  headers=env.headers({"metric.publish"}, key="publish-v2"))
    assert replacement.status_code == 200, replacement.text
    listed = env.client.get(path, params={"status": "Published"}, headers=read).json()["items"]
    assert [item["metric_id"] for item in listed] == [draft.json()["metric_id"]]
    historical = env.client.get(original, headers=read).json()
    assert historical["name"] == "净销售额" and historical["formula"] == metric_payload()["formula"]
    assert historical["status"] == "Disabled"
