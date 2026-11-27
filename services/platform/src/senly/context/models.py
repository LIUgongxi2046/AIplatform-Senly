from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContextGrantState(StrEnum):
    ACTIVE = "Active"
    EXPIRED = "Expired"
    REVOKED = "Revoked"


CONTEXT_GRANT_STATE_LABELS = {
    ContextGrantState.ACTIVE: "采集中",
    ContextGrantState.EXPIRED: "已到期",
    ContextGrantState.REVOKED: "已撤销",
}

CONTEXT_TARGET_KIND_LABELS = {
    "window": "当前窗口",
    "selection": "选区",
    "file": "文件",
    "voice": "语音",
}


class ContextGrantCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    device_session_id: UUID
    types: Annotated[list[str], Field(min_length=1, max_length=8)]
    targets: Annotated[list[UUID], Field(min_length=1, max_length=16)]
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    expires_at: datetime


class ContextGrantRevokeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    expected_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class ContextGrantView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    context_grant_id: UUID
    version: str
    created_at: datetime
    created_by: UUID
    updated_at: datetime
    device_session_id: UUID
    principal_id: UUID
    types: list[str]
    targets: list[UUID]
    purpose: str
    expires_at: datetime
    scope_ref: UUID
    processing_region: str
    retention_policy_id: UUID
    state: str
    state_label: str
    revocation_ref: UUID | None
    capture_stopped_receipt_ref: UUID | None
    revoke_reason: str | None


class ContextGrantPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ContextGrantView]
    next_cursor: str | None
    total: int
    as_of: datetime


class DataProcessingPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    processing_region: Annotated[str, Field(min_length=1, max_length=64)]
    provider: Annotated[str, Field(min_length=1, max_length=128)]
    task_retention: Annotated[str, Field(min_length=1, max_length=64)]
    audit_retention: Annotated[str, Field(min_length=1, max_length=64)]
    personal_memory: Annotated[str, Field(min_length=1, max_length=128)]
    export_permission: Annotated[str, Field(min_length=1, max_length=32)]
    effective_version: Annotated[str, Field(min_length=1, max_length=64)]
    frozen_retention: Annotated[str, Field(min_length=1, max_length=200)]
    export_record: Annotated[str, Field(min_length=1, max_length=200)]
    region_policy_version: Annotated[str, Field(min_length=1, max_length=64)]


class DataProcessingPolicyView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    policy_id: UUID
    version: str
    updated_at: datetime
    processing_region: str
    provider: str
    task_retention: str
    audit_retention: str
    personal_memory: str
    export_permission: str
    effective_version: str
    frozen_retention: str
    export_record: str
    region_policy_version: str


class ContextTargetView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: UUID
    target_name: str
    target_kind: str
    target_kind_label: str
    application: str


class ContextTargetPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ContextTargetView]
    next_cursor: str | None
    total: int
    as_of: datetime


class TermsDocumentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms_id: UUID
    title: str
    body: str
    version_label: str
    effective_date: str
    updated_at: datetime


class VoiceSessionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    voice_session_id: UUID
    transcript: str
    target_name: str | None
    key_fields: dict[str, Any]
    created_at: datetime


class VoiceSessionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[VoiceSessionView]
    next_cursor: str | None
    total: int
    as_of: datetime


class ContextDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    device_session_id: UUID
    target_ref: UUID
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    transcript: Annotated[str, Field(min_length=1)]
    key_fields: Annotated[dict[str, str], Field(min_length=0)]
    verified: bool


class ContextDraftView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_id: UUID
    grant_id: UUID
    grant_version: str
    target_ref: UUID
    purpose: str
    transcript: str
    key_fields: dict[str, Any]
    verified: bool
    created_at: datetime


class ContextCaptureInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    capture_ref: UUID
    context_grant_id: UUID
    target_ref: UUID
    window_title: Annotated[str, Field(min_length=1, max_length=256)]
    image_data_url: Annotated[str, Field(min_length=32, max_length=6_000_000)]
    width: Annotated[int | None, Field(ge=1, le=8192)] = None
    height: Annotated[int | None, Field(ge=1, le=8192)] = None

    @field_validator("image_data_url")
    @classmethod
    def validate_image_data_url(cls, value: str) -> str:
        prefixes = (
            "data:image/png;base64,",
            "data:image/jpeg;base64,",
            "data:image/webp;base64,",
        )
        if not value.startswith(prefixes):
            raise ValueError("截图载荷必须为 base64 PNG/JPEG/WEBP Data URL")
        return value


class ContextCaptureView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capture_ref: UUID
    context_grant_id: UUID
    target_ref: UUID
    window_title: str
    image_data_url: str
    width: int | None
    height: int | None
    captured_at: datetime


class GuidanceStepView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_index: Annotated[int, Field(ge=1)]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    instruction: Annotated[str, Field(min_length=1, max_length=2000)]
    highlight_region: Annotated[str | None, Field(max_length=200)] = None
    caution: Annotated[str | None, Field(max_length=500)] = None


class ContextGuidanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    context_grant_id: UUID
    target_ref: UUID
    question: Annotated[str, Field(min_length=1, max_length=2000)]
    capture_ref: UUID | None = None
    window_title: Annotated[str | None, Field(max_length=256)] = None
    text_excerpt: Annotated[str | None, Field(max_length=4000)] = None


class ContextGuidanceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    guidance_id: UUID
    context_grant_id: UUID
    target_ref: UUID
    summary: str
    steps: list[GuidanceStepView]
    model_run_id: UUID | None
    model_call_id: UUID | None
    model_version: str
    provider_request_id: str | None
    created_at: datetime
