import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


_MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "Control",
    "control": "Control",
    "cmd": "Command",
    "command": "Command",
    "meta": "Super",
    "super": "Super",
    "commandorcontrol": "CommandOrControl",
    "cmdorctrl": "CommandOrControl",
    "alt": "Alt",
    "option": "Alt",
    "opt": "Alt",
    "shift": "Shift",
}

_NAMED_KEYS: dict[str, str] = {
    "space": "Space",
    "tab": "Tab",
    "enter": "Return",
    "return": "Return",
    "esc": "Escape",
    "escape": "Escape",
    "backspace": "Backspace",
    "delete": "Delete",
    "insert": "Insert",
    "home": "Home",
    "end": "End",
    "pageup": "PageUp",
    "pagedown": "PageDown",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "plus": "Plus",
    "minus": "Minus",
}


def normalize_shortcut_key(raw: str) -> str:
    parts = [part.strip() for part in raw.split("+") if part.strip()]
    if not parts:
        raise ValueError("唤起快捷键不能为空")
    modifiers: list[str] = []
    main_keys: list[str] = []
    for part in parts:
        lower = part.lower()
        if lower in _MODIFIER_ALIASES:
            canonical = _MODIFIER_ALIASES[lower]
            if canonical not in modifiers:
                modifiers.append(canonical)
            continue
        if lower in _NAMED_KEYS:
            main_keys.append(_NAMED_KEYS[lower])
        elif re.fullmatch(r"[a-z0-9]", lower):
            main_keys.append(lower.upper())
        elif re.fullmatch(r"f(?:[1-9]|1[0-9]|2[0-4])", lower):
            main_keys.append(lower.upper())
        else:
            raise ValueError(f"不支持的快捷键按键: {part}")
    if not modifiers or len(main_keys) != 1:
        raise ValueError("快捷键必须包含至少一个修饰键（如 Ctrl/Cmd/Alt/Shift）与唯一主键")
    return "+".join([*modifiers, main_keys[0]])


class DesktopSessionState(StrEnum):
    AUTHENTICATED = "Authenticated"
    LOCKED = "Locked"
    SIGNED_OUT = "SignedOut"
    REVOKED = "Revoked"


class DesktopSessionOutcome(StrEnum):
    ACTIVE = "Active"
    ENDED = "Ended"
    DRAFT_SAVED = "DraftSaved"
    INTERRUPTED = "Interrupted"


class ReviewState(StrEnum):
    UNREVIEWED = "UNREVIEWED"
    FOLLOW_UP = "FOLLOW_UP"
    CHECKED = "CHECKED"


class DraftState(StrEnum):
    NONE = "NONE"
    SAVED = "SAVED"
    INSERTED = "INSERTED"
    REJECTED = "REJECTED"


DESKTOP_SESSION_STATE_LABELS = {
    DesktopSessionState.AUTHENTICATED: "已认证",
    DesktopSessionState.LOCKED: "已锁定",
    DesktopSessionState.SIGNED_OUT: "已退出",
    DesktopSessionState.REVOKED: "已撤销",
}

CLIENT_RELEASE_STATE_LABELS = {
    "Pending": "待发布",
    "Available": "可下载",
    "Revoked": "已撤销",
}


class DesktopSessionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    device_id: UUID
    os_session_id: Annotated[str, Field(min_length=1, max_length=200)]
    target_account_ref: UUID | None = None
    scope_ref: UUID


class DesktopSessionRevokeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class DesktopSessionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    desktop_session_id: UUID
    version: str
    created_at: datetime
    created_by: UUID
    updated_at: datetime
    device_id: UUID
    principal_id: UUID
    os_session_id: str
    target_account_ref: UUID | None
    scope_ref: UUID
    state: str
    state_label: str
    started_at: datetime
    ended_at: datetime | None
    run_ids: list[UUID]
    review_ref: UUID | None
    retention_policy_id: UUID
    target_application_ref: UUID | None
    outcome: str | None
    review_state: str | None
    draft_state: str | None
    question_ref: str | None
    guidance_timeline_ref: str | None
    draft_snapshot_ref: str | None
    revoke_reason: str | None


class DesktopSessionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[DesktopSessionView]
    next_cursor: str | None
    total: int
    as_of: datetime


class AssistantSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    shortcut_key: Annotated[str, Field(min_length=1, max_length=64)]
    tray_entry: bool
    floating_entry: bool
    voice_input: bool
    voice_output: bool
    default_authorization: bool
    quiet_period: Annotated[str, Field(min_length=1, max_length=64)]
    lock_screen_hide: bool
    auto_read: bool
    continuous_listening: bool
    reading_speed: Annotated[str, Field(min_length=1, max_length=16)]

    @field_validator("shortcut_key")
    @classmethod
    def validate_shortcut_key(cls, value: str) -> str:
        return normalize_shortcut_key(value)


class AssistantSettingsView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    version: str
    updated_at: datetime
    shortcut_key: str
    tray_entry: bool
    floating_entry: bool
    voice_input: bool
    voice_output: bool
    default_authorization: bool
    quiet_period: str
    lock_screen_hide: bool
    auto_read: bool
    continuous_listening: bool
    reading_speed: str


class ClientReleaseView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    release_id: UUID
    platform: str
    client_version: str | None
    architecture: str | None
    state: str
    state_label: str
    signer: str | None
    checksum: str | None
    install_doc_ref: str | None
    display_name: str | None = None
    package_format: str | None = None
    file_name: str | None = None
    size_bytes: int | None = None
    download_url: str | None = None
    version: str
    updated_at: datetime


class ClientReleaseVerifyView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    release_id: UUID
    platform: str
    architecture: str | None
    verified: bool
    expected_sha256: str | None
    actual_sha256: str | None
    file_name: str | None
    file_count: int
    size_bytes: int
    missing_entries: list[str]
    signer: str | None = None
    signature_mode: str | None = None
    signature_verified: bool = False
    signature_detail: str | None = None
    checked_at: datetime


class ClientReleasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ClientReleaseView]
    next_cursor: str | None
    total: int
    as_of: datetime
