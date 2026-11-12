import json
from pathlib import Path

from senly.contracts.publication import ContractBundle, verify_publication

ROOT = Path(__file__).resolve().parents[2]


def test_browser_auth_operations_are_publishable(contract_bundle: ContractBundle) -> None:
    verify_publication(
        contract_bundle,
        ROOT,
        {"startBrowserLogin", "completeBrowserLogin", "endBrowserSession"},
        set(),
    )


def test_browser_auth_redirects_cookies_and_security() -> None:
    document = json.loads((ROOT / "services/platform/openapi/core.openapi.json").read_text())
    paths = document["paths"]
    for name, status in (("login", "302"), ("callback", "303")):
        operation = paths[f"/api/v1/auth/{name}"]["get"]
        assert operation["security"] == []
        assert "requestBody" not in operation
        response = operation["responses"][status]
        assert "content" not in response
        assert set(response["headers"]) == {"Location", "Set-Cookie"}
        assert {"400", "401", "403", "503"} <= operation["responses"].keys()
    callback = paths["/api/v1/auth/callback"]["get"]
    assert {item["name"] for item in callback["parameters"]} == {"state", "code", "error"}
    logout = paths["/api/v1/auth/logout"]["post"]
    assert logout["security"] == [{"session": []}]
    assert logout["x-csrf-required-for-session"] is True
    assert "content" not in logout["responses"]["204"]
    assert {item["name"] for item in logout["parameters"]} == {"Origin", "X-CSRF-Token"}
    assert all(item["required"] for item in logout["parameters"])
    assert "requestBody" not in logout
