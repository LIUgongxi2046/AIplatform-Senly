from typing import Any

READ = {"source_connection.read", "data_lineage.read", "data_table.read"}
WRITE = {
    "source_connection.read",
    "data_lineage.read",
    "data_lineage.export",
    "data_table.read",
    "data_table.write",
}


def test_source_dependencies(data: Any) -> None:
    view = data.client.get(
        "/api/v1/data/sources/SRC-INV/dependencies",
        headers=data.headers(READ),
    )
    assert view.status_code == 200, view.text
    payload = view.json()
    assert payload["source"]["source_id"] == "SRC-INV"
    assert [item["consumer_id"] for item in payload["consumers"]] == ["OBJ-STORE"]
    assert payload["consumers"][0]["name"] == "门店对象"

    with_change = data.client.get(
        "/api/v1/data/sources/SRC-SUP/dependencies",
        headers=data.headers(READ),
    )
    assert with_change.status_code == 200, with_change.text
    changes = with_change.json()["changes"]
    assert len(changes) == 1
    assert changes[0]["field"] == "license_expiry"
    assert changes[0]["status"] == "已完成兼容"


def test_lineage_and_export(data: Any) -> None:
    lineage = data.client.get(
        "/api/v1/data/lineage",
        headers=data.headers(READ),
    )
    assert lineage.status_code == 200, lineage.text
    payload = lineage.json()
    source_nodes = [n for n in payload["nodes"] if n["kind"] == "数据来源"]
    assert len(source_nodes) == 10
    consumer_nodes = [n for n in payload["nodes"] if n["kind"] != "数据来源"]
    assert len(consumer_nodes) == 2
    assert any(e["source"] == "SRC-INV" and e["target"] == "OBJ-STORE" for e in payload["edges"])
    assert len(payload["instances"]) == 1
    assert payload["instances"][0]["subject"] == "SRC-SALES"

    exported = data.client.get(
        "/api/v1/data/lineage/export",
        headers=data.headers(WRITE),
    )
    assert exported.status_code == 200, exported.text
    assert exported.json()["nodes"] == payload["nodes"]


def test_tables_and_records(data: Any) -> None:
    listing = data.client.get(
        "/api/v1/data/tables",
        headers=data.headers(READ),
    )
    assert listing.status_code == 200, listing.text
    assert len(listing.json()["items"]) == 1
    table = listing.json()["items"][0]
    assert table["table_id"] == "DB-STORE-REPORT"
    assert table["name"] == "门店日报"
    assert table["record_count"] == 3
    assert table["field_count"] == 5
    assert table["primary_key"] == "report_id"
    assert table["row_policy"] == "record.organization = user.organization"

    detail = data.client.get(
        "/api/v1/data/tables/DB-STORE-REPORT",
        headers=data.headers(READ),
    )
    assert detail.status_code == 200, detail.text
    assert [f["name"] for f in detail.json()["fields"]] == [
        "report_id",
        "store_id",
        "report_date",
        "net_sales",
        "status",
    ]

    records = data.client.get(
        "/api/v1/data/tables/DB-STORE-REPORT/records",
        headers=data.headers(READ),
    )
    assert records.status_code == 200, records.text
    page = records.json()
    assert page["total"] == 3
    assert page["items"][0]["record_id"] == "REP-2400"
    assert page["items"][0]["values"]["store_id"] == "GZ-TH-0248"


def test_record_update_requires_version_and_unknown_field(data: Any) -> None:
    read_grants = {"data_table.read"}
    current = data.client.get(
        "/api/v1/data/tables/DB-STORE-REPORT/records",
        headers=data.headers(read_grants),
    ).json()["items"][0]

    unknown = data.client.patch(
        "/api/v1/data/tables/DB-STORE-REPORT/records/REP-2400",
        json={"values": {"not_a_field": "x"}, "status": "待复核"},
        headers=data.headers(
            {"data_table.read", "data_table.write"},
            key="FR28-REC-UNKNOWN",
            version=current["version"],
        ),
    )
    assert unknown.status_code == 422
    assert "未登记字段" in unknown.json()["message"]

    updated = data.client.patch(
        "/api/v1/data/tables/DB-STORE-REPORT/records/REP-2400",
        json={"values": {"net_sales": "86420"}, "status": "已复核"},
        headers=data.headers(
            {"data_table.read", "data_table.write"},
            key="FR28-REC-001",
            version=current["version"],
        ),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "已复核"
    assert updated.json()["version"] == "2"


def test_structure_candidate(data: Any) -> None:
    body = {
        "primary_key": "report_id",
        "row_policy": "record.organization = user.organization",
        "field_definitions": "report_id:string\nstore_id:string\nnet_sales:number",
    }
    created = data.client.post(
        "/api/v1/data/tables/DB-STORE-REPORT/structure-candidates",
        json=body,
        headers=data.headers(
            {"data_table.read", "data_table.write"}, key="FR28-CAND-001"
        ),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["table_id"] == "DB-STORE-REPORT"
    assert view["primary_key"] == "report_id"

    replay = data.client.post(
        "/api/v1/data/tables/DB-STORE-REPORT/structure-candidates",
        json=body,
        headers=data.headers(
            {"data_table.read", "data_table.write"}, key="FR28-CAND-001"
        ),
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["candidate_id"] == view["candidate_id"]
