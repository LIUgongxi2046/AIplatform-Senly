from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import uuid4

TOOL_METRICS = "TOOL-METRICS"
MCP_SERVICE_ID = "00000000-0000-0000-0000-000000000007"
READ = {
    "tool.read",
    "tool.write",
    "tool.verify",
    "tool.invoke",
    "api.read",
    "api.write",
    "mcp.read",
    "mcp.write",
    "mcp.invoke",
    "tool.execute",
}


def test_tool_directory_and_detail(tooling: Any) -> None:
    listing = tooling.client.get(
        "/api/v1/tooling/tools",
        headers=tooling.headers(READ),
    )
    assert listing.status_code == 200, listing.text
    payload = listing.json()
    assert payload["total"] == len(payload["items"]) == 12
    assert payload["metrics"]["boundary_cases"] == 6
    assert any(item["tool_id"] == TOOL_METRICS for item in payload["items"])

    filtered = tooling.client.get(
        "/api/v1/tooling/tools",
        params={"category": "库存供应链", "status": "正常", "query": "库存"},
        headers=tooling.headers(READ),
    )
    assert filtered.status_code == 200, filtered.text
    assert [item["tool_id"] for item in filtered.json()["items"]] == ["TOOL-INVENTORY"]

    detail = tooling.client.get(
        f"/api/v1/tooling/tools/{TOOL_METRICS}",
        headers=tooling.headers(READ),
    )
    assert detail.status_code == 200, detail.text
    view = detail.json()
    assert view["tool_id"] == TOOL_METRICS
    assert view["can_edit"] is True
    assert view["can_invoke"] is True
    assert view["published_fields"][0]["name"] == "store_id"
    assert view["policy"]["write_mode"] == "read_only"

    missing = tooling.client.get(
        "/api/v1/tooling/tools/TOOL-UNKNOWN",
        headers=tooling.headers(READ),
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "TOOL_UNAVAILABLE"

    denied = tooling.client.get(
        "/api/v1/tooling/tools",
        headers=tooling.headers({"api.read"}),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "TOOLING_SCOPE_DENIED"
    assert tooling.count_audit("tool.registered") == 1


def test_read_only_mcp_keeps_writes_outside_service_scope(tooling: Any) -> None:
    headers = tooling.headers(READ)
    service = f"/api/v1/tooling/mcp/services/{MCP_SERVICE_ID}"
    discovery = tooling.client.post(f"{service}/discover", headers=headers)
    assert discovery.status_code == 200, discovery.text
    known_tools = {
        item["name"] for item in discovery.json()["capabilities"] if item["kind"] == "Tool"
    }
    assert {"create_replenishment_draft", "queryStoreInventory"} <= known_tools

    before = tooling.count_calls()
    audit_before = tooling.count_audit("mcp.write_scope.denied")
    denied = tooling.client.post(
        f"{service}/calls",
        json={"tool": "create_replenishment_draft", "arguments": {}},
        headers=headers,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "MCP_WRITE_SCOPE_DENIED"
    direct = tooling.client.post(
        "/api/v1/mcp/store",
        json={
            "jsonrpc": "2.0",
            "id": "FR09-READ-ONLY-WRITE",
            "method": "tools/call",
            "params": {"name": "create_replenishment_draft", "arguments": {}},
        },
        headers=headers,
    )
    assert direct.status_code == 200, direct.text
    assert direct.json()["error"]["data"]["code"] == "MCP_WRITE_SCOPE_DENIED"
    assert tooling.count_calls() == before
    assert tooling.count_audit("mcp.write_scope.denied") == audit_before + 2

    allowed = tooling.client.post(
        f"{service}/calls",
        json={"tool": "queryStoreInventory", "arguments": {"store_id": "GZ-TH-0248"}},
        headers=headers,
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["outcome"] == "Succeeded"


def test_tool_registration_idempotency_and_stale_version(tooling: Any) -> None:
    body = {
        "name": "SIMULATED回执查询",
        "category": "库存供应链",
        "system": "SIMULATED WMS",
        "protocol": "REST",
        "operation": "readSimulatedReceipt",
        "mode": "Read",
        "scope": "receipt:read",
        "resource_scope": "广东授权门店",
        "credential_ref": "WMS-READ",
        "input_schema": {
            "type": "object",
            "properties": {"receipt_id": {"type": "string", "minLength": 1}},
            "required": ["receipt_id"],
            "additionalProperties": False,
        },
        "api_id": None,
    }
    key = "FR09-REGISTER-001"
    created = tooling.client.post(
        "/api/v1/tooling/tools",
        json=body,
        headers=tooling.headers(READ, key=key),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["status"] == "Draft"
    assert view["revision"] == "1"
    assert created.headers["ETag"] == '"1"'

    replay = tooling.client.post(
        "/api/v1/tooling/tools",
        json=body,
        headers=tooling.headers(READ, key=key),
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["tool_id"] == view["tool_id"]

    conflict = tooling.client.post(
        "/api/v1/tooling/tools",
        json={**body, "name": "内容已经变化"},
        headers=tooling.headers(READ, key=key),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    changed = tooling.client.patch(
        f"/api/v1/tooling/tools/{view['tool_id']}",
        json={
            "input_schema": {
                "type": "object",
                "properties": {
                    "receipt_id": {"type": "string", "minLength": 1},
                    "source_version": {"type": "string"},
                },
                "required": ["receipt_id"],
                "additionalProperties": False,
            },
            "change_note": "新增来源版本字段",
        },
        headers=tooling.headers(READ, key="FR09-SCHEMA-001", version="1"),
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["revision"] == "2"
    assert (
        changed.json()["draft_schema"]["properties"]["source_version"]["type"]
        == "string"
    )

    stale = tooling.client.patch(
        f"/api/v1/tooling/tools/{view['tool_id']}",
        json={
            "input_schema": {"type": "object", "properties": {}},
            "change_note": "过期版本保存",
        },
        headers=tooling.headers(READ, key="FR09-SCHEMA-002", version="1"),
    )
    assert stale.status_code == 412
    assert stale.json()["code"] == "TOOL_VERSION_STALE"
    assert tooling.count_audit("tool.schema.draft_saved") == 1
    assert tooling.count_audit("tool.registered") == 2


def test_tool_call_reuses_original_result_and_rejects_changed_source(tooling: Any) -> None:
    path = f"/api/v1/tooling/tools/{TOOL_METRICS}/calls"
    body = {
        "arguments": {"store_id": "GZ-TH-0248", "report_date": "2026-11-07"},
        "source_version": "SIMULATED-ERP-SALES-20261107",
        "request_revision": 1,
        "idempotency_key": str(uuid4()),
    }
    before_calls = tooling.count_calls()
    before_sends = tooling.count_audit("tool.call.succeeded")
    headers = tooling.headers(READ)
    clients = 4
    barrier = Barrier(clients, timeout=15)

    def invoke() -> Any:
        barrier.wait()
        return tooling.client.post(path, json=body, headers=headers)

    with ThreadPoolExecutor(max_workers=clients) as executor:
        requests = [executor.submit(invoke) for _ in range(clients)]
        responses = [request.result(timeout=30) for request in requests]
    assert all(response.status_code == 200 for response in responses)
    call_ids = {response.json()["call_id"] for response in responses}
    assert len(call_ids) == 1

    replay = tooling.client.post(path, json=body, headers=headers)
    assert replay.status_code == 200
    original = replay.json()
    assert original["call_id"] in call_ids
    assert original["outcome"] == "Succeeded"
    assert original["response"]["source_version"] == body["source_version"]
    assert original["reused"] is True

    changed = tooling.client.post(
        path, json={**body, "source_version": "SIMULATED-ERP-SALES-20261108"}, headers=headers,
    )
    assert changed.status_code == 409
    assert changed.json()["code"] == "IDEMPOTENCY_CONFLICT"
    changed_confirmation = tooling.client.post(
        path, json={**body, "confirmation": True}, headers=headers,
    )
    assert changed_confirmation.status_code == 409
    assert changed_confirmation.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert tooling.count_calls() == before_calls + 1
    assert tooling.count_audit("tool.call.succeeded") == before_sends + 1
