import json
import os
import ssl
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import httpx
import pytest

from deploy.knowledge_example import login


@pytest.fixture(scope="module")
def official_runtime() -> Path:
    output = os.environ.get("SENLY_V10_RUNTIME_OUTPUT")
    if output is None:
        pytest.skip("需要指定本轮隔离 SIMULATED 实例的运行目录")
    return Path(output).resolve(strict=True)


@pytest.fixture(scope="module")
def starter_fixture(official_runtime: Path) -> dict[str, str]:
    fixture = json.loads((official_runtime / "domain-fixture.json").read_bytes())
    assert fixture["environment_mode"] == "SIMULATED"
    return fixture


def official_session(runtime: Path, account: str) -> Iterator[httpx.Client]:
    state = json.loads((runtime / "joint-state.json").read_bytes())
    assert state["environment_mode"] == "SIMULATED"
    origin = httpx.URL(state["web_origin"])
    authority = (origin.scheme, origin.host, origin.port)
    assert origin.scheme == "https" and origin.host == "localhost" and origin.port is not None

    def check_origin(request: httpx.Request) -> None:
        assert (request.url.scheme, request.url.host, request.url.port) == authority

    private = runtime / "private"
    accounts = json.loads((private / "test-accounts.json").read_bytes())
    tls = ssl.create_default_context(cafile=str(private / "localhost-cert.pem"))
    with httpx.Client(base_url=origin, verify=tls, trust_env=False, timeout=30,
                      event_hooks={"request": [check_origin]}) as client:
        assert client.get("/api/v1/session").status_code == 401
        login(client, account, accounts[account])
        assert client.get("/api/v1/session").status_code == 200
        yield client


@pytest.fixture(scope="module")
def governance_session(official_runtime: Path) -> Iterator[httpx.Client]:
    yield from official_session(official_runtime, "senly.governance")


@pytest.fixture(scope="module")
def employee_session(official_runtime: Path) -> Iterator[httpx.Client]:
    yield from official_session(official_runtime, "senly.employee")


def test_ontology_pack_is_served_from_official_application(
    governance_session: httpx.Client,
) -> None:
    response = governance_session.get("/api/v1/ontology/packs/starter")
    assert response.status_code == 200
    pack = response.json()
    assert pack["pack_id"] == "starter-pharma-inventory"
    assert 6 <= len(pack["object_types"]) <= 8
    assert pack["contains_credentials"] is False


@pytest.mark.parametrize("path", [
    "/api/v1/harness/profiles",
    "/api/v1/plugins/market",
], ids=["harness", "plugins"])
def test_governance_routes_are_served_from_official_application(
    governance_session: httpx.Client, path: str,
) -> None:
    response = governance_session.get(path)
    print(f"SIMULATED GET {path} status={response.status_code}")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_starter_pack_revisions_are_read_back_from_the_formal_application(
    governance_session: httpx.Client, starter_fixture: dict[str, str],
) -> None:
    pack = governance_session.get("/api/v1/ontology/packs/starter").raise_for_status().json()
    assert (pack["pack_id"], pack["version"]) == (
        starter_fixture["ontology_pack_id"], starter_fixture["ontology_pack_version"],
    )
    assert tuple(len(pack[field]) for field in (
        "object_types", "link_types", "interfaces", "action_types",
    )) == (7, 6, 1, 1)

    profiles = governance_session.get("/api/v1/harness/profiles").raise_for_status().json()
    profile, = [item for item in profiles
                if item["profile_id"] == starter_fixture["harness_profile_id"]]
    assert profile["revision"] == starter_fixture["harness_profile_revision"]

    plugins = governance_session.get("/api/v1/plugins/market").raise_for_status().json()
    plugin, = [item for item in plugins if item["plugin_id"] == starter_fixture["plugin_id"]]
    assert plugin["manifest"]["version"] == starter_fixture["plugin_version"]
    assert plugin["status"] == "Published"
    print(f"{pack['pack_id']}={pack['version']} Harness={profile['revision']} "
          f"{profile['status']}/{profile['offline_gate_status']} "
          f"Plugin={plugin['manifest']['version']}/{plugin['status']}")


def test_v10_has_a_published_application_available_to_the_employee(
    employee_session: httpx.Client,
) -> None:
    params = {"status": "Published"}
    applications = []
    while True:
        listing = employee_session.get("/api/v1/applications", params=params)
        assert listing.status_code == 200, "员工应能读取正式应用目录"
        page = listing.json()
        applications.extend(item for item in page["items"]
                            if item["name"] == "SIMULATED 库存异常处置")
        cursor = page["next_cursor"]
        if cursor is None:
            break
        params["cursor"] = cursor
    assert len(applications) == 1, "正式目录需要唯一生效的库存异常处置应用"
    (visible,) = applications
    application_id = UUID(visible["application_id"])

    response = employee_session.get(
        f"/api/v1/applications/{application_id}", params={"published": "true"},
    )
    assert response.status_code == 200, "员工应能从正式目录打开库存异常处置应用"
    application = response.json()
    assert application["status"] == "Published"
    assert application["release_pointer"]["status"] == "ACTIVE"


def test_v10_harness_profile_has_passed_the_offline_gate(
    governance_session: httpx.Client, starter_fixture: dict[str, str],
) -> None:
    profiles = governance_session.get("/api/v1/harness/profiles").raise_for_status().json()
    profile, = [item for item in profiles
                if item["profile_id"] == starter_fixture["harness_profile_id"]]
    assert (profile["status"], profile["offline_gate_status"]) == ("Active", "Passed")


def test_v10_installed_plugin_declares_a_governed_mcp_destination(
    governance_session: httpx.Client, starter_fixture: dict[str, str],
) -> None:
    path = "/api/v1/plugins"
    plugins = governance_session.get(f"{path}/market").raise_for_status().json()
    plugin, = [item for item in plugins if item["plugin_id"] == starter_fixture["plugin_id"]]
    installations = governance_session.get(f"{path}/installations").raise_for_status().json()
    active = [item for item in installations["installations"]
              if item["plugin_id"] == plugin["plugin_id"] and item["state"] == "Active"]
    manifest = plugin["manifest"]
    assert active, "库存异常插件需要生效的安装记录"
    assert manifest["mcp_tool_refs"], "插件清单需要 MCP 工具声明"
    assert manifest["outbound_allowlist"], "插件清单需要受控 MCP 端点"
