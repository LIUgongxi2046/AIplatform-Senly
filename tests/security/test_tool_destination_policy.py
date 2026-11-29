import asyncio

import pytest
from fastapi import FastAPI
from senly.tooling.service import ApplicationTransport, ToolingFailure, _fill_path


def test_external_tool_requires_approved_address_and_read_method() -> None:
    approved = "https://approved.example.invalid/api/stock"
    transport = ApplicationTransport(FastAPI(), (approved,))
    assert str(transport.require_destination("GET", f"{approved}?sku=123")) == (
        f"{approved}?sku=123"
    )
    for method, url in (
        ("GET", "https://unapproved.example.invalid/api/stock"),
        ("GET", "https://approved.example.invalid/api/other"),
        ("POST", approved),
    ):
        with pytest.raises(ToolingFailure) as denied:
            transport.require_destination(method, url)
        assert denied.value.code == "TOOL_DESTINATION_DENIED"


def test_internal_tool_routes_existing_request_to_application() -> None:
    app = FastAPI()

    @app.get("/api/items/{item_id}")
    def get_item(item_id: str) -> dict[str, str]:
        return {"item": item_id}

    transport = ApplicationTransport(app)
    path = _fill_path("/api/items/{item_id}", {"item_id": "门店登记"})
    assert asyncio.run(transport.request("GET", path, {}, None)) == (200, {"item": "门店登记"})


def test_missing_external_approval_stops_at_transport() -> None:
    transport = ApplicationTransport(FastAPI())
    with pytest.raises(ToolingFailure) as denied:
        asyncio.run(transport.request("GET", "https://unapproved.example.invalid/", {}, None))
    assert denied.value.status_code == 403


def test_mcp_destination_approvals_are_specific_to_protocol() -> None:
    approved = "https://approved.example.invalid/rpc"
    transport = ApplicationTransport(FastAPI(), approved_external_mcp_urls=(approved,))
    assert str(transport.require_destination("POST", approved, mcp=True)) == approved
    assert str(transport.require_destination(
        "POST", "http://tooling.internal/api/v1/mcp/store", mcp=True,
    )) == "/api/v1/mcp/store"
    with pytest.raises(ToolingFailure) as denied:
        transport.require_destination("GET", approved)
    assert denied.value.status_code == 403
