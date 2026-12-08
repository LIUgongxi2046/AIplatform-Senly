from uuid import NAMESPACE_URL, UUID, uuid5

from senly.contracts.governance_upgrade_models import OntologyPack
from senly.ontology.governance import pack_digest


def inventory_exception_pack() -> OntologyPack:
    pack_id = "starter-pharma-inventory"
    namespace = uuid5(NAMESPACE_URL, f"https://senly.dev/ontology/{pack_id}")
    scope = {"environment_id": str(UUID(int=0)), "organization_id": str(UUID(int=0))}
    batch = [
        ("batch_id", "uuid", "-", True, False, "PUBLIC"),
        ("product_code", "string", "-", False, False, "PUBLIC"),
        ("expires_on", "date", "-", False, True, "PUBLIC"),
        ("available_qty", "decimal", "盒", False, False, "ORG_SCOPED"),
        ("unit_cost", "decimal", "CNY/盒", False, False, "CONFIDENTIAL"),
    ]
    models = (
        ("StockBatch", "库存批次", batch),
        ("Product", "药品商品", [("product_id", "uuid", "-", True, False, "PUBLIC")]),
        ("Store", "零售门店", [("store_id", "uuid", "-", True, False, "ORG_SCOPED")]),
        ("Warehouse", "配送仓库", [("warehouse_id", "uuid", "-", True, False, "ORG_SCOPED")]),
        ("StockException", "库存异常", [("exception_id", "uuid", "-", True, False, "ORG_SCOPED")]),
        ("StockHold", "库存冻结", [("hold_id", "uuid", "-", True, False, "ORG_SCOPED")]),
        ("TransferOrder", "调拨单据", [("transfer_id", "uuid", "-", True, False, "ORG_SCOPED")]),
    )
    identities = {code: str(uuid5(namespace, code)) for code, _, _ in models}
    objects = [{
        **scope, "object_type_id": identities[code], "code": code, "name": name,
        "mode": "StrongTyped", "revision": "v1", "version": "1", "status": "Published",
        "implements_interfaces": ["ITraceableBatch"] if code == "StockBatch" else [],
        "properties": [{
            "field_name": field, "data_type": kind, "unit": unit, "is_primary_key": key,
            "is_temporal": temporal, "sensitivity_level": sensitivity,
            "source_column": f"inventory.{code}.{field}",
        } for field, kind, unit, key, temporal, sensitivity in properties],
    } for code, name, properties in models]
    links = [{
        **scope, "link_type_id": str(uuid5(namespace, code)), "code": code,
        "source_object_type_id": identities[source], "target_object_type_id": identities[target],
        "cardinality": "ONE_TO_MANY", "version": "1", "status": "Published",
    } for code, source, target in (
        ("StoreStockBatch", "Store", "StockBatch"),
        ("WarehouseStockBatch", "Warehouse", "StockBatch"),
        ("ProductStockBatch", "Product", "StockBatch"),
        ("BatchException", "StockBatch", "StockException"),
        ("ExceptionHold", "StockException", "StockHold"),
        ("ExceptionTransfer", "StockException", "TransferOrder"),
    )]
    document = {
        "pack_id": pack_id, "version": "1.0.0", "schema_standard": "senly-ontology-v2",
        "contains_credentials": False, "object_types": objects, "link_types": links,
        "interfaces": [{
            "environment_id": scope["environment_id"],
            "interface_id": str(uuid5(namespace, "ITraceableBatch")),
            "code": "ITraceableBatch", "name": "可追溯批次", "version": "1",
            "required_fields": objects[0]["properties"][:1],
        }],
        "action_types": [{
            **scope, "action_type_id": str(uuid5(namespace, "HoldStockBatch")),
            "code": "HoldStockBatch", "target_object_type_id": identities["StockBatch"],
            "input_schema": {"type": "object", "additionalProperties": False,
                             "properties": {"reason": {"type": "string", "minLength": 1}},
                             "required": ["reason"]},
            "requires_approval": True, "version": "1", "status": "Published",
        }],
    }
    return OntologyPack.model_validate(document | {"package_digest": pack_digest(document)})
