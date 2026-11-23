from pathlib import Path

from senly.contracts.resource_api import ResourceApi

ROOT = Path(__file__).resolve().parents[2]


def test_asset_delivery_collection_and_receipt_have_independent_resource_paths() -> None:
    api = ResourceApi.model_validate_json(
        (ROOT / "services/platform/openapi/assets.resources.json").read_text()
    )
    resource = next(item for item in api.resources if item.name == "asset-deliveries")
    assert resource.view_schema.endswith("#/$defs/AssetDeliveryReceipt")
    assert resource.page_schema.endswith("#/$defs/AssetDeliveryReceiptPage")
    assert resource.create_schema is None
    assert resource.patch_schema is None
    assert {command.name for command in resource.commands} == {"receive"}
    paths = api.to_openapi()["paths"]
    collection = paths["/api/v1/asset-deliveries"]["get"]
    assert collection["operationId"] == "listAssetDeliveries"
    assert collection["x-permission"] == "asset_delivery.read"
    assert {parameter["name"] for parameter in collection["parameters"] if "name" in parameter} >= {
        "origin_resource_id",
        "artifact_id",
        "receiver_id",
        "run_id",
    }
    detail = paths["/api/v1/asset-deliveries/{id}"]["get"]
    assert detail["operationId"] == "getAssetDelivery"
    receive = paths["/api/v1/asset-deliveries/{id}/receive"]["post"]
    assert receive["operationId"] == "receiveAssetDelivery"
    assert receive["x-permission"] == "asset_delivery.receive"
    assert "200" in receive["responses"]
