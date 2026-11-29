from typing import Any

READ = {
    "desktop_session.read",
    "desktop_session.write",
    "desktop_session.revoke",
    "desktop.settings.read",
    "desktop.settings.write",
    "desktop.client_release.read",
}

WRITE = {
    "desktop_session.write",
}


def create_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "device_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "os_session_id": "WINDOWS-SESSION-001",
        "target_account_ref": None,
        "scope_ref": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    }
    body.update(overrides)
    return body


def test_desktop_session_lifecycle_and_idempotency(desktop: Any) -> None:
    created = desktop.client.post(
        "/api/v1/desktop/sessions",
        json=create_body(),
        headers=desktop.headers(READ, key="FR34-SESSION-001"),
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["state"] == "Authenticated"
    assert view["state_label"] == "已认证"
    assert view["version"] == "1"
    assert view["principal_id"] == "11111111-1111-4111-8111-111111111111"

    replay = desktop.client.post(
        "/api/v1/desktop/sessions",
        json=create_body(),
        headers=desktop.headers(READ, key="FR34-SESSION-001"),
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["desktop_session_id"] == view["desktop_session_id"]

    conflict = desktop.client.post(
        "/api/v1/desktop/sessions",
        json=create_body(os_session_id="WINDOWS-SESSION-002"),
        headers=desktop.headers(READ, key="FR34-SESSION-001"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    current = desktop.client.get(
        "/api/v1/desktop/session",
        headers=desktop.headers(READ),
    )
    assert current.status_code == 200, current.text
    assert current.json()["desktop_session_id"] == view["desktop_session_id"]

    detail = desktop.client.get(
        f"/api/v1/desktop/sessions/{view['desktop_session_id']}",
        headers=desktop.headers(READ),
    )
    assert detail.status_code == 200, detail.text

    listing = desktop.client.get(
        "/api/v1/desktop/sessions",
        headers=desktop.headers(READ),
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert desktop.count_audit("desktop.session.started") == 1


def test_desktop_target_account_mismatch_rejected(desktop: Any) -> None:
    mismatch = desktop.client.post(
        "/api/v1/desktop/sessions",
        json=create_body(target_account_ref="33333333-3333-4333-8333-333333333333"),
        headers=desktop.headers(READ, key="FR34-SESSION-MISMATCH"),
    )
    assert mismatch.status_code == 403
    assert mismatch.json()["code"] == "DESKTOP_TARGET_ACCOUNT_MISMATCH"


def test_desktop_revoke_and_recovery(desktop: Any) -> None:
    created = desktop.client.post(
        "/api/v1/desktop/sessions",
        json=create_body(),
        headers=desktop.headers(READ, key="FR34-SESSION-REVOKE"),
    )
    view = created.json()

    revoked = desktop.client.post(
        f"/api/v1/desktop/sessions/{view['desktop_session_id']}/revoke",
        json={"expected_version": "1", "reason": "换班退出"},
        headers=desktop.headers(READ, key="FR34-REVOKE-001"),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["state"] == "Revoked"
    assert revoked.json()["state_label"] == "已撤销"
    assert revoked.json()["revoke_reason"] == "换班退出"
    assert desktop.count_audit("desktop.session.revoked") == 1

    stale = desktop.client.post(
        f"/api/v1/desktop/sessions/{view['desktop_session_id']}/revoke",
        json={"expected_version": "1", "reason": "重复撤销"},
        headers=desktop.headers(READ, key="FR34-REVOKE-STALE"),
    )
    assert stale.status_code == 412
    assert stale.json()["code"] == "DESKTOP_SESSION_VERSION_STALE"

    terminal = desktop.client.post(
        f"/api/v1/desktop/sessions/{view['desktop_session_id']}/revoke",
        json={"expected_version": "2", "reason": "再次撤销"},
        headers=desktop.headers(READ, key="FR34-REVOKE-TERMINAL"),
    )
    assert terminal.status_code == 409
    assert terminal.json()["code"] == "DESKTOP_SESSION_TERMINAL"


def test_desktop_permission_denied(desktop: Any) -> None:
    denied = desktop.client.get(
        "/api/v1/desktop/session",
        headers=desktop.headers({"desktop.settings.read"}),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "DESKTOP_SCOPE_DENIED"


def test_desktop_settings_defaults_and_save(desktop: Any) -> None:
    defaults = desktop.client.get(
        "/api/v1/desktop/settings",
        headers=desktop.headers(READ),
    )
    assert defaults.status_code == 200, defaults.text
    assert defaults.json()["shortcut_key"] == "CommandOrControl+Shift+Space"
    assert defaults.json()["quiet_period"] == "22:00—08:00"

    invalid_shortcut = desktop.client.post(
        "/api/v1/desktop/settings",
        json={
            "shortcut_key": "Ctrl + S + H",
            "tray_entry": False,
            "floating_entry": True,
            "voice_input": True,
            "voice_output": False,
            "default_authorization": True,
            "quiet_period": "23:00—07:00",
            "lock_screen_hide": True,
            "auto_read": True,
            "continuous_listening": True,
            "reading_speed": "轻快",
        },
        headers=desktop.headers(READ, key="FR34-SETTINGS-BAD"),
    )
    assert invalid_shortcut.status_code == 422

    saved = desktop.client.post(
        "/api/v1/desktop/settings",
        json={
            "shortcut_key": "Ctrl + Alt + H",
            "tray_entry": False,
            "floating_entry": True,
            "voice_input": True,
            "voice_output": False,
            "default_authorization": True,
            "quiet_period": "23:00—07:00",
            "lock_screen_hide": True,
            "auto_read": True,
            "continuous_listening": True,
            "reading_speed": "轻快",
        },
        headers=desktop.headers(READ, key="FR34-SETTINGS-001"),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["shortcut_key"] == "Control+Alt+H"
    assert saved.json()["tray_entry"] is False
    assert saved.json()["reading_speed"] == "轻快"
    assert desktop.count_audit("desktop.settings.saved") == 1


def test_desktop_client_releases_pending(desktop: Any) -> None:
    releases = desktop.client.get(
        "/api/v1/desktop/client-releases",
        headers=desktop.headers(READ),
    )
    assert releases.status_code == 200, releases.text
    payload = releases.json()
    assert payload["total"] == 2
    platforms = {item["platform"] for item in payload["items"]}
    assert platforms == {"Windows", "macOS"}
    assert all(item["state"] == "Pending" for item in payload["items"])
    assert all(item["state_label"] == "待发布" for item in payload["items"])
