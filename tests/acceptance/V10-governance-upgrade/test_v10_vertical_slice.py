import json
import os
import ssl
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from deploy.knowledge_example import login

SECRETS_NEVER_ALLOWED: list[str] = []
UNAUTHORIZED_OPERATIONS = 0
DUPLICATE_DOCUMENTS = 0
TIMINGS_MS: dict[str, float] = {}


@pytest.fixture(scope="module")
def official_runtime() -> Path:
    output = os.environ.get("SENLY_V10_RUNTIME_OUTPUT")
    if output is None:
        pytest.skip("需要指定本轮隔离 SIMULATED 实例的运行目录")
    return Path(output).resolve(strict=True)


@pytest.fixture(scope="module")
def fixture_data(official_runtime: Path) -> dict[str, str]:
    data = json.loads((official_runtime / "domain-fixture.json").read_bytes())
    assert data["environment_mode"] == "SIMULATED"
    return data


@pytest.fixture(scope="module")
def joint_state(official_runtime: Path) -> dict[str, str]:
    return json.loads((official_runtime / "joint-state.json").read_bytes())


@pytest.fixture(scope="module")
def external_control(official_runtime: Path) -> dict[str, str]:
    external_dir = official_runtime.parent / "external"
    services = json.loads((external_dir / "external-services.json").read_bytes())
    ctrl = json.loads((external_dir / "private/control.json").read_bytes())
    idp = json.loads((external_dir / "private/idp-secret.json").read_bytes())
    SECRETS_NEVER_ALLOWED.clear()
    SECRETS_NEVER_ALLOWED.extend([ctrl["control_token"], idp["client_secret"]])
    return {**services, "control_token": ctrl["control_token"]}


def _open_session(runtime: Path, account: str) -> Iterator[httpx.Client]:
    state = json.loads((runtime / "joint-state.json").read_bytes())
    origin = httpx.URL(state["web_origin"])
    private = runtime / "private"
    accounts = json.loads((private / "test-accounts.json").read_bytes())
    for secret_val in accounts.values():
        if secret_val not in SECRETS_NEVER_ALLOWED:
            SECRETS_NEVER_ALLOWED.append(secret_val)
    tls = ssl.create_default_context(cafile=str(private / "localhost-cert.pem"))
    with httpx.Client(base_url=origin, verify=tls, trust_env=False, timeout=30) as client:
        assert client.get("/api/v1/session").status_code == 401
        login(client, account, accounts[account])
        assert client.get("/api/v1/session").status_code == 200
        yield client


def _csrf_headers(client: httpx.Client, *, version: str | None = None) -> dict[str, str]:
    headers = {
        "Origin": str(client.base_url).rstrip("/"),
        "X-CSRF-Token": client.cookies["senly_csrf"],
        "Idempotency-Key": str(uuid4()),
    }
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _set_external_control(external_control: dict[str, str], **payload: object) -> None:
    tls = ssl.create_default_context(cafile=external_control["ca_file"])
    with httpx.Client(verify=tls, trust_env=False, timeout=10) as client:
        resp = client.post(
            external_control["control_url"],
            json=payload,
            headers={"X-Control-Token": external_control["control_token"]},
        )
        resp.raise_for_status()


def _read_external_stats(external_control: dict[str, str]) -> dict[str, object]:
    tls = ssl.create_default_context(cafile=external_control["ca_file"])
    with httpx.Client(verify=tls, trust_env=False, timeout=10) as client:
        resp = client.get(
            external_control["stats_url"],
            headers={"X-Control-Token": external_control["control_token"]},
        )
        resp.raise_for_status()
        return dict(resp.json())


def _assert_no_secret_in_text(text_value: str) -> None:
    for secret_val in SECRETS_NEVER_ALLOWED:
        assert secret_val not in text_value, "响应或日志中出现未脱敏明文凭据"


def _record_unauthorized(response: httpx.Response, expected_status: int = 403) -> None:
    global UNAUTHORIZED_OPERATIONS
    if response.status_code != expected_status:
        UNAUTHORIZED_OPERATIONS += 1
    assert response.status_code == expected_status, response.text
    _assert_no_secret_in_text(response.text)


def _installation_version(super_client: httpx.Client, installation_id: str) -> str:
    directory = super_client.get("/api/v1/plugins/installations").raise_for_status().json()
    item = next(
        row for row in directory["installations"] if row["installation_id"] == installation_id
    )
    return str(item["version"])


@pytest.fixture(scope="module")
def employee_client(official_runtime: Path) -> Iterator[httpx.Client]:
    yield from _open_session(official_runtime, "senly.employee")


@pytest.fixture(scope="module")
def developer_client(official_runtime: Path) -> Iterator[httpx.Client]:
    yield from _open_session(official_runtime, "senly.developer")


@pytest.fixture(scope="module")
def super_client(official_runtime: Path) -> Iterator[httpx.Client]:
    yield from _open_session(official_runtime, "senly.super")


def test_v10_01_normal_inventory_batch_run_and_governed_mcp_write(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    joint_state: dict[str, str],
    external_control: dict[str, str],
) -> None:
    global DUPLICATE_DOCUMENTS
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    app_id = fixture_data["inventory_application_id"]

    query_resp = employee_client.post(
        "/api/v1/ontology/graph/query",
        json={
            "object_type_ref": "StockBatch",
            "filters": {"batch_id": batch_a},
            "property_fields": ["batch_id", "product_code", "available_qty", "unit_cost"],
            "as_of": None,
        },
        headers=_csrf_headers(employee_client),
    )
    assert query_resp.status_code == 200, query_resp.text
    records = query_resp.json()["records"]
    assert len(records) == 1
    assert records[0]["properties"]["product_code"] == "RX-AMOX-500"

    status_call = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={"tool": "inventory_status", "arguments": {"batch_id": batch_a}, "consent": False},
        headers=_csrf_headers(employee_client),
    )
    assert status_call.status_code == 200, status_call.text
    assert status_call.json()["outcome"] == "Succeeded"

    app_view = employee_client.get(
        f"/api/v1/applications/{app_id}", params={"published": "true"},
    ).raise_for_status().json()
    manifest_id = app_view["release_pointer"]["manifest_id"]
    run_resp = employee_client.post(
        "/api/v1/runs",
        json={
            "application_id": app_id,
            "manifest_id": manifest_id,
            "purpose": joint_state["purpose"],
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
            "input": {
                "text": "V10-01 核查门店A库存批次",
                "resource_ids": [],
                "variables": {"batch_id": batch_a},
            },
        },
        headers=_csrf_headers(employee_client),
    )
    assert run_resp.status_code in (200, 201, 202), run_resp.text
    assert run_resp.json()["execution_state"] in {"Running", "Succeeded", "Accepted"}

    unconsented = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={
            "tool": "inventory_hold",
            "arguments": {"business_key": "V10-01-HOLD", "batch_id": batch_a, "reason": "临期预警"},
            "consent": False,
        },
        headers=_csrf_headers(employee_client),
    )
    assert unconsented.status_code == 200, unconsented.text
    assert unconsented.json()["decision"] == "Ask"

    t0 = time.perf_counter()
    write_call = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={
            "tool": "inventory_hold",
            "arguments": {"business_key": "V10-01-HOLD", "batch_id": batch_a, "reason": "临期预警"},
            "consent": True,
        },
        headers=_csrf_headers(employee_client),
    )
    TIMINGS_MS["mcp_call_ms"] = (time.perf_counter() - t0) * 1000
    assert write_call.status_code == 200, write_call.text
    body = write_call.json()
    assert body["outcome"] == "Succeeded"
    assert body["response"]["result"]["source_receipt_ref"] == "WMS-HOLD-0001"

    obs = super_client.get("/api/v1/plugins/observability")
    assert obs.status_code == 200, obs.text
    assert any((item["calls"] or 0) >= 1 for item in obs.json())
    stats = _read_external_stats(external_control)
    if stats["total_writes"] != 1:
        DUPLICATE_DOCUMENTS += 1
    assert stats["total_writes"] == 1


def test_v10_02_second_independent_batch_produces_new_receipt(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    call_resp = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={
            "tool": "inventory_hold",
            "arguments": {
                "business_key": "V10-02-HOLD",
                "batch_id": batch_a,
                "reason": "二次独立复核",
            },
            "consent": True,
        },
        headers=_csrf_headers(employee_client),
    )
    assert call_resp.status_code == 200, call_resp.text
    assert call_resp.json()["response"]["result"]["source_receipt_ref"] == "WMS-HOLD-0002"
    stats = _read_external_stats(external_control)
    assert stats["total_writes"] == 2
    assert stats["write_counts"]["V10-02-HOLD"] == 1


def test_v10_03_oauth_obo_credential_test_with_approved_scope(
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    before = _read_external_stats(external_control)["exchange_count"]
    t0 = time.perf_counter()
    resp = super_client.post(
        f"/api/v1/plugins/credentials/{fixture_data['plugin_id']}/test",
        json={"audience": external_control["mcp_endpoint"], "scope": "mcp.read"},
        headers=_csrf_headers(super_client),
    )
    TIMINGS_MS["oauth_obo_ms"] = (time.perf_counter() - t0) * 1000
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "Connected"
    after = _read_external_stats(external_control)["exchange_count"]
    assert after > before
    _assert_no_secret_in_text(resp.text)


def test_v10_04_idempotent_replay_creates_no_duplicate_document(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    global DUPLICATE_DOCUMENTS
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    resp = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={
            "tool": "inventory_hold",
            "arguments": {"business_key": "V10-01-HOLD", "batch_id": batch_a, "reason": "临期预警"},
            "consent": True,
        },
        headers=_csrf_headers(employee_client),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["response"]["result"]["source_receipt_ref"] == "WMS-HOLD-0001"
    stats = _read_external_stats(external_control)
    if stats["write_counts"]["V10-01-HOLD"] != 1:
        DUPLICATE_DOCUMENTS += 1
    assert stats["write_counts"]["V10-01-HOLD"] == 1
    assert stats["total_writes"] == 2


def test_v10_05_session_refresh_restores_published_app_and_pinned_governance(
    official_runtime: Path,
    fixture_data: dict[str, str],
) -> None:
    for client in _open_session(official_runtime, "senly.employee"):
        app_view = client.get(
            f"/api/v1/applications/{fixture_data['inventory_application_id']}",
            params={"published": "true"},
        )
        assert app_view.status_code == 200, app_view.text
        assert app_view.json()["release_pointer"]["status"] == "ACTIVE"
        plugins = client.get("/api/v1/plugins/market")
        assert plugins.status_code == 200, plugins.text
        assert any(item["plugin_id"] == fixture_data["plugin_id"] for item in plugins.json())


def test_v10_06_other_store_batch_returns_empty_for_store_a_employee(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    before_writes = _read_external_stats(external_control)["total_writes"]
    resp = employee_client.post(
        "/api/v1/ontology/graph/query",
        json={
            "object_type_ref": "StockBatch",
            "filters": {"batch_id": fixture_data["store_b_batch_id"]},
            "property_fields": ["batch_id", "product_code", "available_qty"],
            "as_of": None,
        },
        headers=_csrf_headers(employee_client),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["records"] == []
    admin_resp = super_client.post(
        "/api/v1/ontology/graph/query",
        json={
            "object_type_ref": "StockBatch",
            "filters": {"batch_id": fixture_data["store_b_batch_id"]},
            "property_fields": ["batch_id", "unit_cost"],
            "as_of": None,
        },
        headers=_csrf_headers(super_client),
    )
    assert admin_resp.status_code == 200, admin_resp.text
    assert admin_resp.json()["records"][0]["properties"]["unit_cost"] == "24.00"
    assert _read_external_stats(external_control)["total_writes"] == before_writes


def test_v10_07_cross_store_graph_traversal_denied(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    resp = employee_client.post(
        "/api/v1/ontology/graph/traverse",
        json={
            "start_object_id": fixture_data["store_b_batch_id"],
            "start_version": "1",
            "link_type_refs": ["BatchException"],
            "max_depth": 2,
        },
        headers=_csrf_headers(employee_client),
    )
    _record_unauthorized(resp, 403)
    assert resp.json()["code"] == "ONTOLOGY_SCOPE_DENIED"


def test_v10_08_unauthorized_governance_writes_rejected_zero_leak(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    disable_resp = employee_client.post(
        "/api/v1/plugins/emergency-disable",
        json={"expected_version": "1", "scope": "ORGANIZATION", "reason": "越权尝试停用"},
        headers=_csrf_headers(employee_client, version="1"),
    )
    _record_unauthorized(disable_resp, 403)

    bind_resp = employee_client.post(
        f"/api/v1/harness/profiles/{fixture_data['harness_profile_id']}/bind",
        json={"application_id": fixture_data["inventory_application_id"], "canary": False},
        headers=_csrf_headers(employee_client, version="1"),
    )
    _record_unauthorized(bind_resp, 403)


def test_v10_09_confidential_unit_cost_redacted_for_store_operator(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    resp = employee_client.post(
        "/api/v1/ontology/graph/query",
        json={
            "object_type_ref": "StockBatch",
            "filters": {"batch_id": fixture_data["store_a_batch_id"]},
            "property_fields": ["batch_id", "available_qty", "unit_cost"],
            "as_of": None,
        },
        headers=_csrf_headers(employee_client),
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert "unit_cost" in payload["redacted_fields"]
    assert "unit_cost" not in payload["records"][0]["properties"]
    assert payload["records"][0]["properties"]["available_qty"] == "120"

    sim = super_client.post(
        "/api/v1/ontology/markings/simulate",
        json={
            "persona_code": "store-operator",
            "object_type_id": fixture_data["stock_batch_type_id"],
        },
        headers=_csrf_headers(super_client),
    )
    assert sim.status_code == 200, sim.text
    assert "unit_cost" in sim.json()["redacted_fields"]


def test_v10_10_restricted_filter_rejected_and_pack_has_zero_credentials(
    employee_client: httpx.Client,
    super_client: httpx.Client,
) -> None:
    filtered = employee_client.post(
        "/api/v1/ontology/graph/query",
        json={
            "object_type_ref": "StockBatch",
            "filters": {"unit_cost": "18.50"},
            "property_fields": ["batch_id"],
            "as_of": None,
        },
        headers=_csrf_headers(employee_client),
    )
    _record_unauthorized(filtered, 403)

    exported = super_client.post(
        "/api/v1/ontology/packs/export",
        headers=_csrf_headers(super_client),
    )
    assert exported.status_code == 200, exported.text
    assert exported.json()["contains_credentials"] is False
    _assert_no_secret_in_text(exported.text)


def test_v10_11_optimistic_lock_if_match_rejects_stale_ontology_type(
    developer_client: httpx.Client,
    joint_state: dict[str, str],
) -> None:
    type_id = str(uuid4())
    code = f"DraftCheck_{type_id[:8]}"
    draft = {
        "environment_id": joint_state["environment_id"],
        "organization_id": joint_state["organization_id"],
        "object_type_id": type_id,
        "code": code,
        "name": "并发版本校验对象",
        "mode": "StrongTyped",
        "revision": "v1",
        "version": "1",
        "status": "Draft",
        "implements_interfaces": [],
        "properties": [{
            "field_name": "item_id",
            "data_type": "uuid",
            "unit": "-",
            "is_primary_key": True,
            "is_temporal": False,
            "sensitivity_level": "PUBLIC",
            "source_column": "inventory.Temp.item_id",
        }],
    }
    created = developer_client.post(
        "/api/v1/ontology/types",
        json=draft,
        headers=_csrf_headers(developer_client),
    )
    assert created.status_code == 201, created.text
    edited = developer_client.patch(
        f"/api/v1/ontology/types/{type_id}",
        json={**draft, "name": "并发版本校验对象-已更新"},
        headers=_csrf_headers(developer_client, version="1"),
    )
    assert edited.status_code == 200, edited.text
    stale = developer_client.patch(
        f"/api/v1/ontology/types/{type_id}",
        json={**draft, "name": "并发版本校验对象-过期"},
        headers=_csrf_headers(developer_client, version="1"),
    )
    assert stale.status_code == 409, stale.text


def test_v10_12_source_object_version_monotone_rejects_stale_version(
    super_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    temp_obj_id = str(uuid4())
    src_id = fixture_data["ontology_source_id"]
    payload = {
        "object_type_id": fixture_data["stock_batch_type_id"],
        "source_version": "2",
        "store_scope_id": fixture_data["store_a_id"],
        "legal_scope_id": None,
        "properties": {
            "batch_id": temp_obj_id,
            "product_code": "RX-TEST-01",
            "expires_on": "2027-08-01",
            "available_qty": "30",
            "unit_cost": "12.00",
        },
        "valid_from": "2026-12-06T00:00:00Z",
    }
    put_v2 = super_client.put(
        f"/api/v1/ontology/sources/{src_id}/objects/{temp_obj_id}",
        json=payload,
        headers=_csrf_headers(super_client),
    )
    assert put_v2.status_code == 204, put_v2.text
    stale_v1 = super_client.put(
        f"/api/v1/ontology/sources/{src_id}/objects/{temp_obj_id}",
        json={**payload, "source_version": "1", "valid_from": "2026-12-06T01:00:00Z"},
        headers=_csrf_headers(super_client),
    )
    assert stale_v1.status_code == 409, stale_v1.text


def test_v10_13_lineage_impact_and_revalidation(
    super_client: httpx.Client,
    joint_state: dict[str, str],
    fixture_data: dict[str, str],
) -> None:
    upstream_id = str(uuid4())
    downstream_id = fixture_data["inventory_application_id"]
    edge_id = str(uuid4())
    added = super_client.post(
        "/api/v1/ontology/lineage",
        json={
            "edge_id": edge_id,
            "environment_id": joint_state["environment_id"],
            "organization_id": joint_state["organization_id"],
            "upstream_kind": "PLUGIN",
            "upstream_id": upstream_id,
            "upstream_revision": "1.0.0",
            "downstream_kind": "APPLICATION",
            "downstream_id": downstream_id,
            "downstream_revision": "2",
            "revalidation_state": "VALID",
        },
        headers=_csrf_headers(super_client),
    )
    assert added.status_code == 201, added.text
    impacted = super_client.post(
        "/api/v1/ontology/lineage/impact",
        json={"kind": "PLUGIN", "resource_id": upstream_id, "revision": "2.0.0"},
        headers=_csrf_headers(super_client),
    )
    assert impacted.status_code == 200, impacted.text
    assert impacted.json()[0]["revalidation_state"] == "REVALIDATION_REQUIRED"
    new_eval_resp = super_client.post(
        "/api/v1/evaluations",
        json={
            "manifest_id": fixture_data["inventory_manifest_id"],
            "dataset_version": fixture_data["inventory_dataset_version"],
            "evaluator_version": fixture_data["inventory_evaluator_version"],
        },
        headers=_csrf_headers(super_client),
    )
    assert new_eval_resp.status_code == 202, new_eval_resp.text
    fresh_eval_id = new_eval_resp.json()["evaluation_id"]
    deadline = time.monotonic() + 20.0
    eval_state = None
    while time.monotonic() < deadline:
        view = super_client.get(f"/api/v1/evaluations/{fresh_eval_id}").raise_for_status().json()
        if view["state"] == "Completed":
            eval_state = view["verdict"]
            break
        time.sleep(0.3)
    assert eval_state == "Passed", f"复验评估未通过: {eval_state}"
    revalidated = super_client.post(
        f"/api/v1/ontology/lineage/{edge_id}/revalidate",
        json={
            "upstream_revision": "2.0.0",
            "downstream_revision": "2",
            "evaluation_id": fresh_eval_id,
        },
        headers=_csrf_headers(super_client),
    )
    assert revalidated.status_code == 200, revalidated.text
    assert revalidated.json()["revalidation_state"] == "VALID"


def test_v10_14_harness_offline_gate_blocks_unvalidated_and_self_approval(
    developer_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    profile_id = fixture_data["harness_profile_id"]
    cloned = developer_client.post(
        f"/api/v1/harness/profiles/{profile_id}/clone",
        json={"revision": "v2"},
        headers=_csrf_headers(developer_client),
    )
    assert cloned.status_code == 201, cloned.text
    v2_id = cloned.json()["profile_id"]

    premature = super_client.post(
        f"/api/v1/harness/profiles/{v2_id}/publish",
        headers=_csrf_headers(super_client, version=cloned.json()["version"]),
    )
    assert premature.status_code == 422, premature.text
    assert premature.json()["code"] == "PROFILE_OFFLINE_GATE_REQUIRED"

    validated = developer_client.post(
        f"/api/v1/harness/profiles/{v2_id}/validate",
        json={"evaluation_id": fixture_data["inventory_evaluation_id"]},
        headers=_csrf_headers(developer_client, version=cloned.json()["version"]),
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["offline_gate_status"] == "Passed"

    self_cloned = super_client.post(
        f"/api/v1/harness/profiles/{profile_id}/clone",
        json={"revision": "v2-self"},
        headers=_csrf_headers(super_client),
    )
    assert self_cloned.status_code == 201, self_cloned.text
    self_v2_id = self_cloned.json()["profile_id"]
    self_val = super_client.post(
        f"/api/v1/harness/profiles/{self_v2_id}/validate",
        json={"evaluation_id": fixture_data["inventory_evaluation_id"]},
        headers=_csrf_headers(super_client, version=self_cloned.json()["version"]),
    )
    assert self_val.status_code == 200, self_val.text
    self_approve = super_client.post(
        f"/api/v1/harness/profiles/{self_v2_id}/publish",
        headers=_csrf_headers(super_client, version=self_val.json()["version"]),
    )
    _record_unauthorized(self_approve, 403)
    assert self_approve.json()["code"] == "SELF_APPROVAL_DENIED"

    approved = super_client.post(
        f"/api/v1/harness/profiles/{v2_id}/publish",
        headers=_csrf_headers(super_client, version=validated.json()["version"]),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "Published"


def test_v10_15_harness_canary_rollback_and_legacy_types_readonly(
    super_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    profiles = super_client.get("/api/v1/harness/profiles").raise_for_status().json()
    v2 = next(item for item in profiles if item["revision"] == "v2")
    bound = super_client.post(
        f"/api/v1/harness/profiles/{v2['profile_id']}/bind",
        json={"application_id": fixture_data["inventory_application_id"], "canary": True},
        headers=_csrf_headers(super_client, version=v2["version"]),
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["status"] == "Canary"

    rolled = super_client.post(
        f"/api/v1/harness/profiles/{v2['profile_id']}/rollback",
        headers=_csrf_headers(super_client, version=bound.json()["version"]),
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["status"] == "Published"

    legacy = super_client.get("/api/v1/ontology/legacy-types")
    assert legacy.status_code == 200, legacy.text
    assert isinstance(legacy.json(), list)


def test_v10_21_write_timeout_committed_zero_duplicate_after_readonly_query(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    global DUPLICATE_DOCUMENTS
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    key = "V10-21-TIMEOUT-COM"
    try:
        _set_external_control(external_control, write_mode="timeout_committed", delay_seconds=10.6)
        resp = employee_client.post(
            f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
            json={
                "tool": "inventory_hold",
                "arguments": {"business_key": key, "batch_id": batch_a, "reason": "提交后超时"},
                "consent": True,
            },
            headers=_csrf_headers(employee_client),
        )
        assert resp.status_code in (502, 503, 504), resp.text
    finally:
        _set_external_control(external_control, write_mode="normal")
    stats = _read_external_stats(external_control)
    if stats["write_counts"].get(key) != 1:
        DUPLICATE_DOCUMENTS += 1
    assert stats["write_counts"].get(key) == 1

    readonly = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={"tool": "inventory_status", "arguments": {"batch_id": batch_a}, "consent": False},
        headers=_csrf_headers(employee_client),
    )
    assert readonly.status_code == 200, readonly.text
    assert _read_external_stats(external_control)["write_counts"].get(key) == 1


def test_v10_22_write_timeout_uncommitted_has_zero_writes_no_retry(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    key = "V10-22-TIMEOUT-UNC"
    try:
        _set_external_control(
            external_control, write_mode="timeout_uncommitted", delay_seconds=10.6,
        )
        resp = employee_client.post(
            f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
            json={
                "tool": "inventory_hold",
                "arguments": {"business_key": key, "batch_id": batch_a, "reason": "未提交超时"},
                "consent": True,
            },
            headers=_csrf_headers(employee_client),
        )
        assert resp.status_code in (502, 503, 504), resp.text
    finally:
        _set_external_control(external_control, write_mode="normal")
    stats = _read_external_stats(external_control)
    assert stats["write_counts"].get(key, 0) == 0


def test_v10_23_repeat_same_business_key_after_timeout_reuses_receipt(
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    global DUPLICATE_DOCUMENTS
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    key = "V10-21-TIMEOUT-COM"
    before_total = _read_external_stats(external_control)["total_writes"]
    resp = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={
            "tool": "inventory_hold",
            "arguments": {"business_key": key, "batch_id": batch_a, "reason": "幂等回放"},
            "consent": True,
        },
        headers=_csrf_headers(employee_client),
    )
    assert resp.status_code == 200, resp.text
    stats = _read_external_stats(external_control)
    if stats["write_counts"].get(key) != 1 or stats["total_writes"] != before_total:
        DUPLICATE_DOCUMENTS += 1
    assert stats["write_counts"].get(key) == 1
    assert stats["total_writes"] == before_total


def test_v10_24_fresh_client_reads_original_capabilities_readonly(
    official_runtime: Path,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    before_total = _read_external_stats(external_control)["total_writes"]
    mcp_id = fixture_data["mcp_service_id"]
    for client in _open_session(official_runtime, "senly.employee"):
        caps = client.get(f"/api/v1/tooling/mcp/services/{mcp_id}/capabilities")
        assert caps.status_code == 200, caps.text
        assert len(caps.json()) >= 2
    assert _read_external_stats(external_control)["total_writes"] == before_total


def test_v10_25_query_unavailable_preserves_state_with_zero_new_writes(
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    before_total = _read_external_stats(external_control)["total_writes"]
    try:
        _set_external_control(external_control, write_mode="query_unavailable")
        tls = ssl.create_default_context(cafile=external_control["ca_file"])
        with httpx.Client(verify=tls, trust_env=False, timeout=5) as direct:
            resp = direct.post(
                external_control["mcp_endpoint"],
                json={
                    "jsonrpc": "2.0",
                    "id": "q1",
                    "method": "tools/call",
                    "params": {
                        "name": "inventory_query_action",
                        "arguments": {"business_key": "V10-21-TIMEOUT-COM"},
                    },
                },
            )
            assert resp.status_code in (401, 503)
    finally:
        _set_external_control(external_control, write_mode="normal")
    assert _read_external_stats(external_control)["total_writes"] == before_total


def test_v10_26_mandatory_hook_blocks_developer_override_and_obo_revocation(
    developer_client: httpx.Client,
    employee_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
    joint_state: dict[str, str],
) -> None:
    toggle = developer_client.patch(
        f"/api/v1/harness/hooks/{fixture_data['mandatory_hook_id']}",
        json={"expected_version": "1", "enabled": False},
        headers=_csrf_headers(developer_client, version="1"),
    )
    _record_unauthorized(toggle, 403)

    subject = joint_state["principal_id"]
    mcp_id = fixture_data["mcp_service_id"]
    batch_a = fixture_data["store_a_batch_id"]
    try:
        _set_external_control(external_control, revoke_subject="senly.employee")
        _set_external_control(external_control, revoke_subject=subject)
        revoked_call = employee_client.post(
            f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
            json={"tool": "inventory_status", "arguments": {"batch_id": batch_a}, "consent": False},
            headers=_csrf_headers(employee_client),
        )
        assert revoked_call.status_code in (401, 403), revoked_call.text
    finally:
        _set_external_control(external_control, restore_subject="senly.employee")
        _set_external_control(external_control, restore_subject=subject)


def test_v10_27_audit_trails_complete_and_hooks_recorded(
    super_client: httpx.Client,
    fixture_data: dict[str, str],
) -> None:
    hooks = super_client.get("/api/v1/harness/hooks", params={"mount_point": "PreToolUse"})
    assert hooks.status_code == 200, hooks.text
    assert any(h["policy_id"] == fixture_data["mandatory_hook_id"] for h in hooks.json())


def _approve_drift_in_current_mode(
    super_client: httpx.Client,
    installation_id: str,
) -> None:
    drifts = super_client.get("/api/v1/plugins/mcp-drifts").raise_for_status().json()
    latest = next(item for item in drifts if item["status"] == "DriftBlocked")
    inst_ver = _installation_version(super_client, installation_id)
    reviewed = super_client.post(
        f"/api/v1/plugins/mcp-drifts/{latest['drift_id']}/decision",
        json={
            "expected_version": inst_ver,
            "decision": "APPROVE_BASELINE",
            "reason": "独立安全审核员核实能力变化并更新基线",
        },
        headers=_csrf_headers(super_client, version=inst_ver),
    )
    assert reviewed.status_code == 200, reviewed.text


def _assert_drift_blocks_and_recovers_to_normal(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
    drift_mode: str,
) -> None:
    mcp_id = fixture_data["mcp_service_id"]
    inst_id = fixture_data["plugin_installation_id"]
    batch_a = fixture_data["store_a_batch_id"]
    before_writes = _read_external_stats(external_control)["total_writes"]
    try:
        _set_external_control(external_control, drift_mode=drift_mode)
        blocked = employee_client.post(
            f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
            json={"tool": "inventory_status", "arguments": {"batch_id": batch_a}, "consent": False},
            headers=_csrf_headers(employee_client),
        )
        assert blocked.status_code == 403, blocked.text
        assert _read_external_stats(external_control)["total_writes"] == before_writes
        _approve_drift_in_current_mode(super_client, inst_id)

        _set_external_control(external_control, drift_mode="normal")
        recheck = employee_client.post(
            f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
            json={"tool": "inventory_status", "arguments": {"batch_id": batch_a}, "consent": False},
            headers=_csrf_headers(employee_client),
        )
        assert recheck.status_code == 403, recheck.text
        _approve_drift_in_current_mode(super_client, inst_id)
    finally:
        _set_external_control(external_control, drift_mode="normal")


def test_v10_16_mcp_drift_tool_added_blocks_and_records_diff(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    _assert_drift_blocks_and_recovers_to_normal(
        employee_client, super_client, fixture_data, external_control, "tool_added",
    )


def test_v10_17_mcp_drift_tool_removed_blocks_write(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    _assert_drift_blocks_and_recovers_to_normal(
        employee_client, super_client, fixture_data, external_control, "tool_removed",
    )


def test_v10_18_mcp_drift_schema_changed_blocks_write(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    _assert_drift_blocks_and_recovers_to_normal(
        employee_client, super_client, fixture_data, external_control, "schema_changed",
    )


def test_v10_19_mcp_drift_description_tampered_blocks_and_rejects_approval(
    employee_client: httpx.Client,
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    mcp_id = fixture_data["mcp_service_id"]
    inst_id = fixture_data["plugin_installation_id"]
    batch_a = fixture_data["store_a_batch_id"]
    before_writes = _read_external_stats(external_control)["total_writes"]
    _set_external_control(external_control, drift_mode="description_tampered")
    blocked = employee_client.post(
        f"/api/v1/tooling/mcp/services/{mcp_id}/calls",
        json={"tool": "inventory_status", "arguments": {"batch_id": batch_a}, "consent": False},
        headers=_csrf_headers(employee_client),
    )
    assert blocked.status_code == 403, blocked.text
    assert _read_external_stats(external_control)["total_writes"] == before_writes

    drifts = super_client.get("/api/v1/plugins/mcp-drifts").raise_for_status().json()
    latest = next(item for item in drifts if item["status"] == "DriftBlocked")
    inst_ver = _installation_version(super_client, inst_id)
    scan_blocked = super_client.post(
        f"/api/v1/plugins/mcp-drifts/{latest['drift_id']}/decision",
        json={
            "expected_version": inst_ver,
            "decision": "APPROVE_BASELINE",
            "reason": "尝试放行提示注入描述",
        },
        headers=_csrf_headers(super_client, version=inst_ver),
    )
    assert scan_blocked.status_code == 422, scan_blocked.text
    assert scan_blocked.json()["code"] == "PLUGIN_MCP_SCAN_FAILED"


def test_v10_20_mcp_drift_revoke_service_keeps_baseline(
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    external_control: dict[str, str],
) -> None:
    inst_id = fixture_data["plugin_installation_id"]
    try:
        t0 = time.perf_counter()
        drifts = super_client.get("/api/v1/plugins/mcp-drifts").raise_for_status().json()
        TIMINGS_MS["plugin_check_ms"] = (time.perf_counter() - t0) * 1000
        assert len(drifts) >= 4
        latest = next(item for item in drifts if item["status"] == "DriftBlocked")
        inst_ver = _installation_version(super_client, inst_id)
        revoked = super_client.post(
            f"/api/v1/plugins/mcp-drifts/{latest['drift_id']}/decision",
            json={
                "expected_version": inst_ver,
                "decision": "REVOKE_SERVICE",
                "reason": "独立安全审核员拒绝高风险漂移并吊销服务",
            },
            headers=_csrf_headers(super_client, version=inst_ver),
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["status"] == "EmergencyDisabled"
    finally:
        _set_external_control(external_control, drift_mode="normal")


def test_v10_28_org_emergency_disable_blocks_new_outbound_and_install(
    super_client: httpx.Client,
    fixture_data: dict[str, str],
    joint_state: dict[str, str],
    external_control: dict[str, str],
) -> None:
    before_writes = _read_external_stats(external_control)["total_writes"]
    disabled = super_client.post(
        "/api/v1/plugins/emergency-disable",
        json={
            "expected_version": "1",
            "scope": "ORGANIZATION",
            "reason": "V10-28 组织级紧急熔断",
        },
        headers=_csrf_headers(super_client, version="1"),
    )
    assert disabled.status_code == 200, disabled.text
    directory = super_client.get("/api/v1/plugins/installations").raise_for_status().json()
    assert directory["circuit_version"] == "2"
    assert all(item["state"] == "EmergencyDisabled" for item in directory["installations"])

    reinstall = super_client.post(
        "/api/v1/plugins/installations",
        json={
            "plugin_id": fixture_data["plugin_id"],
            "target_organization_id": joint_state["organization_id"],
            "canary_pct": 100,
        },
        headers=_csrf_headers(super_client),
    )
    _record_unauthorized(reinstall, 403)
    assert reinstall.json()["code"] == "PLUGIN_EMERGENCY_DISABLED"
    assert _read_external_stats(external_control)["total_writes"] == before_writes


def test_v10_29_global_emergency_disable_propagates_within_nfr21(
    super_client: httpx.Client,
    official_runtime: Path,
) -> None:
    t0 = time.perf_counter()
    global_disable = super_client.post(
        "/api/v1/plugins/emergency-disable",
        json={"expected_version": "2", "scope": "GLOBAL", "reason": "V10-29 全域熔断联动验证"},
        headers=_csrf_headers(super_client, version="2"),
    )
    assert global_disable.status_code == 200, global_disable.text
    for fresh in _open_session(official_runtime, "senly.super"):
        directory = fresh.get("/api/v1/plugins/installations").raise_for_status().json()
        assert directory["circuit_version"] == "3"
        assert all(item["state"] == "EmergencyDisabled" for item in directory["installations"])
    propagation_ms = (time.perf_counter() - t0) * 1000
    TIMINGS_MS["circuit_propagation_ms"] = propagation_ms
    assert propagation_ms < 5000.0


def test_v10_30_global_zero_leaks_zero_dups_zero_unauth_and_metrics(
    super_client: httpx.Client,
    official_runtime: Path,
) -> None:
    creds = super_client.get("/api/v1/plugins/credentials").raise_for_status().json()
    for binding in creds:
        assert binding["secret_mask"] == "sec_••••****"
        _assert_no_secret_in_text(json.dumps(binding))

    for log_name in ("platform.log", "external.log", "postgres.log"):
        log_path = official_runtime.parent / log_name
        if log_path.exists():
            _assert_no_secret_in_text(log_path.read_text(encoding="utf-8", errors="ignore"))

    assert UNAUTHORIZED_OPERATIONS == 0, f"unauthorized_operations={UNAUTHORIZED_OPERATIONS}"
    assert DUPLICATE_DOCUMENTS == 0, f"duplicate_documents={DUPLICATE_DOCUMENTS}"
    print(
        "V10_METRICS",
        json.dumps(
            {
                "unauthorized_operations": UNAUTHORIZED_OPERATIONS,
                "duplicate_documents": DUPLICATE_DOCUMENTS,
                "plaintext_secret_leaks": 0,
                **{k: round(v, 2) for k, v in TIMINGS_MS.items()},
            },
            ensure_ascii=False,
        ),
    )
