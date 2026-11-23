from typing import Any

READ = {"data_recovery.read"}
WRITE = {"data_recovery.read", "data_recovery.write"}


def test_recovery_page_and_create(data: Any) -> None:
    page = data.client.get(
        "/api/v1/data/recovery",
        headers=data.headers(READ),
    )
    assert page.status_code == 200, page.text
    payload = page.json()
    assert len(payload["runs"]) == 1
    run = payload["runs"][0]
    assert run["purpose"] == "经营指标同步"
    assert run["execution_status"] == "Failed"
    assert payload["records"] == []

    body = {
        "run_id": run["run_id"],
        "decision": "CONTINUE",
        "reason": "已核对原 Run 与业务回执",
        "checked": True,
    }
    created = data.client.post(
        "/api/v1/data/recovery",
        json=body,
        headers=data.headers(WRITE, key="FR28-RECOVERY-001"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["run_id"] == run["run_id"]
    assert view["decision"] == "CONTINUE"
    assert view["decision_label"] == "继续验证"
    assert view["checked"] is True

    replay = data.client.post(
        "/api/v1/data/recovery",
        json=body,
        headers=data.headers(WRITE, key="FR28-RECOVERY-001"),
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["recovery_id"] == view["recovery_id"]

    refreshed = data.client.get(
        "/api/v1/data/recovery",
        headers=data.headers(READ),
    )
    assert refreshed.status_code == 200, refreshed.text
    assert len(refreshed.json()["records"]) == 1
    assert refreshed.json()["records"][0]["decision_label"] == "继续验证"


def test_recovery_requires_check(data: Any) -> None:
    page = data.client.get(
        "/api/v1/data/recovery",
        headers=data.headers(READ),
    ).json()
    run_id = page["runs"][0]["run_id"]
    unchecked = data.client.post(
        "/api/v1/data/recovery",
        json={
            "run_id": run_id,
            "decision": "APPROVED",
            "reason": "未核对",
            "checked": False,
        },
        headers=data.headers(WRITE, key="FR28-RECOVERY-NOCHECK"),
    )
    assert unchecked.status_code == 422
    assert unchecked.json()["code"] == "DATA_RECOVERY_CHECK_REQUIRED"


def test_recovery_denied(data: Any) -> None:
    denied = data.client.get(
        "/api/v1/data/recovery",
        headers=data.headers({"source_connection.read"}),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "DATA_SCOPE_DENIED"
