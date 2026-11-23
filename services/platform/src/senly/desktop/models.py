from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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
    version: str
    updated_at: datetime


class ClientReleasePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ClientReleaseView]
    next_cursor: str | None
    total: int
    as_of: datetime
