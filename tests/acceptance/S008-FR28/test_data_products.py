from typing import Any
from uuid import uuid4


def product_definition(source: dict[str, Any], ref: str) -> dict[str, Any]:
    return {
        "name": "SIMULATED 库存经营数据",
        "source_ids": [source["resource_id"]],
        "transform_bindings": [],
        "output_schema_ref": "urn:senly:lld:data:1.0.0#/$defs/DataProductDefinition",
        "identity_mapping_bindings": [],
        "unit_mapping_bindings": [],
        "quality_policy": {
            "watermark_field": source["watermark_field"], "key_fields": source["key_fields"],
            "required_fields": source["key_fields"], "null_ratio_limit": "0.01",
            "duplicate_ratio_limit": "0.01", "maximum_age_seconds": 3600,
            "deletion_policy_ref": ref, "failure_policy_ref": ref,
            "quality_rules": [{"rule_id": ref, "revision": "1", "scope_ref": ref,
                               "expression_ref": ref, "threshold_source": "SIMULATED 原质量要求",
                               "severity": "BLOCKING", "owner_id": ref,
                               "action": "RESTRICT_CONSUMPTION",
                               "evidence_ref": ref}],
        },
        "acl_policy_ref": ref, "retention_policy_ref": ref, "owner_id": ref,
    }


def test_product_revision_binds_current_source_and_preserves_original(data: Any) -> None:
    grants = {"source_connection.read", "data_product.read", "data_product.create",
              "data_product.update_draft", "data_product.sync"}
    client = data.client
    source = client.get("/api/v1/data/sources/SRC-INV", headers=data.headers(grants)).json()
    ref = str(uuid4())
    definition = product_definition(source, ref)
    key = data.headers(grants, key="SIMULATED-FR28-product")
    created = client.post("/api/v1/data-products", json={"definition": definition}, headers=key)
    assert created.status_code == 201, created.text
    product = created.json()
    path = f"/api/v1/data-products/{product['resource_id']}"
    assert client.get(path, headers=data.headers(grants)).json() == product
    assert client.post("/api/v1/data-products", json={"definition": definition}, headers=key).json() == product

    sync_body = {"revision": "1", "mode": "INCREMENTAL", "cursor_ref": None, "range_ref": None,
                 "backfill_approval_ref": None, "reason": "读取库存源批次已核验检查点",
                 "source_versions": [{"source_id": source["resource_id"], "source_version": "v1.4",
                                      "order_policy_ref": ref}]}
    sync_headers = data.headers(grants, key="SIMULATED-FR28-product-sync")
    synced = client.post(f"{path}/sync", json=sync_body, headers=sync_headers)
    assert synced.status_code == 202, synced.text
    product = synced.json()
    assert product["version"] == "2" and product["last_sync_ref"]
    assert client.get(path, headers=data.headers(grants)).json() == product
    stale_sync = {**sync_body, "source_versions": [{**sync_body["source_versions"][0],
                                                    "source_version": "v0.1"}]}
    rejected_sync = client.post(f"{path}/sync", json=stale_sync,
                                headers=data.headers(grants, key="SIMULATED-FR28-product-stale"))
    assert rejected_sync.status_code == 409, rejected_sync.text

    patch_headers = data.headers(grants, key="SIMULATED-FR28-product-revision")
    patch_headers["If-Match"] = '"2"'
    new_definition = {**definition, "name": "SIMULATED 库存经营数据修订"}
    revised = client.patch(path, json={"definition": new_definition}, headers=patch_headers)
    assert revised.status_code == 200, revised.text
    assert revised.json()["revision"] == "2"
    assert client.get(f"{path}?revision=1", headers=data.headers(grants)).json() == product
    page = client.get("/api/v1/data-products", params={"source_id": source["resource_id"]},
                      headers=data.headers(grants)).json()
    assert [row["revision"] for row in page["items"]] == ["2"]

    unavailable = client.post("/api/v1/data-products", json={
        "definition": {**definition, "source_ids": [str(uuid4())]},
    }, headers=data.headers(grants, key="SIMULATED-FR28-product-unknown-source"))
    assert unavailable.status_code == 404, unavailable.text
