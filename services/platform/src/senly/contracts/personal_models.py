from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class PersonalVersion(RootModel[str]):
    root: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class PersonalRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1, pattern="\\S")]


class RecoveryAction(Enum):
    REAUTHENTICATE = "REAUTHENTICATE"
    READ_CURRENT = "READ_CURRENT"
    REVISE_INPUT = "REVISE_INPUT"
    REQUEST_ACCESS = "REQUEST_ACCESS"
    RECONCILE_ORIGINAL = "RECONCILE_ORIGINAL"
    CONTACT_OWNER = "CONTACT_OWNER"
    RESUME_STREAM = "RESUME_STREAM"


class ScheduleScope(Enum):
    PERSONAL = "PERSONAL"
    DEPARTMENT = "DEPARTMENT"


class ScheduleLocation(Enum):
    CLOUD = "CLOUD"
    DEVICE = "DEVICE"


class ScheduleStatus(Enum):
    Draft = "Draft"
    Enabled = "Enabled"
    Paused = "Paused"
    Expired = "Expired"
    Restricted = "Restricted"


class ScheduleOverlapPolicy(Enum):
    SKIP = "SKIP"
    WAIT = "WAIT"


class ScheduleMissedPolicy(Enum):
    SKIP = "SKIP"
    CATCH_UP_WITHIN_WINDOW = "CATCH_UP_WITHIN_WINDOW"


class ScheduleAmbiguousTimePolicy(Enum):
    FIRST_OCCURRENCE = "FIRST_OCCURRENCE"
    SECOND_OCCURRENCE = "SECOND_OCCURRENCE"
    SKIP = "SKIP"


class ScheduleNonexistentTimePolicy(Enum):
    SKIP = "SKIP"
    SHIFT_FORWARD = "SHIFT_FORWARD"


class ScheduleFailureAction(Enum):
    NOTIFY_OWNER = "NOTIFY_OWNER"
    PAUSE_PLAN = "PAUSE_PLAN"


class ScheduleBudgetPeriod(Enum):
    DAY = "DAY"
    WEEK = "WEEK"
    MONTH = "MONTH"


class ScheduleOwnerKind(Enum):
    EMPLOYEE = "EMPLOYEE"
    SERVICE = "SERVICE"


class ScheduleAttentionKind(Enum):
    WAITING_ORIGINAL_RESULT = "WAITING_ORIGINAL_RESULT"
    WAITING_HUMAN = "WAITING_HUMAN"
    BUDGET_REVIEW = "BUDGET_REVIEW"


class ScheduleOccurrenceDisposition(Enum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    CREATED = "CREATED"
    SKIPPED_OVERLAP = "SKIPPED_OVERLAP"
    MISSED = "MISSED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class MemorySourceKind(Enum):
    EMPLOYEE_INPUT = "EMPLOYEE_INPUT"
    DOCUMENT = "DOCUMENT"
    PROJECT = "PROJECT"


class MemoryVisibility(Enum):
    PERSONAL = "PERSONAL"
    TEAM = "TEAM"


class MemorySharingState(Enum):
    PERSONAL = "PERSONAL"
    PENDING = "PENDING"
    PUBLISHED = "PUBLISHED"
    RESTRICTED = "RESTRICTED"


class MemoryStatus(Enum):
    PendingConfirmation = "PendingConfirmation"
    Active = "Active"
    Paused = "Paused"
    Expired = "Expired"
    Restricted = "Restricted"


class MemoryContentStatus(Enum):
    PendingConfirmation = "PendingConfirmation"
    Active = "Active"
    Paused = "Paused"
    Expired = "Expired"


class MemoryChangeKind(Enum):
    CREATED = "CREATED"
    UPDATED = "UPDATED"
    PAUSED = "PAUSED"
    RESUMED = "RESUMED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DELETED = "DELETED"
    RESTRICTED = "RESTRICTED"


class NotificationKind(Enum):
    NOTIFICATION_SETTINGS = "NOTIFICATION_SETTINGS"
    NOTIFICATION = "NOTIFICATION"


class NotificationSourceKind(Enum):
    RUN = "RUN"
    WAIT = "WAIT"
    CASE = "CASE"


class NotificationConsumptionState(Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"


class NotificationChannel(Enum):
    WORKBENCH = "WORKBENCH"
    HEYSENLY = "HEYSENLY"


class NotificationEventType(Enum):
    TASK_COMPLETED = "TASK_COMPLETED"
    HUMAN_REQUIRED = "HUMAN_REQUIRED"
    BUDGET_WARNING = "BUDGET_WARNING"
    OVERDUE = "OVERDUE"
    HANDOFF_RECEIVED = "HANDOFF_RECEIVED"
    HANDOFF_RETURNED = "HANDOFF_RETURNED"
    HANDOFF_CLOSED = "HANDOFF_CLOSED"
    CHANNEL_RECEIPT_EXCEPTION = "CHANNEL_RECEIPT_EXCEPTION"


class NotificationDispatchState(Enum):
    Enabled = "Enabled"
    Paused = "Paused"


class NotificationDeliveryState(Enum):
    Pending = "Pending"
    Deferred = "Deferred"
    Sent = "Sent"
    Delivered = "Delivered"
    Failed = "Failed"
    Unknown = "Unknown"
    Suppressed = "Suppressed"


class NotificationAttemptState(Enum):
    Sending = "Sending"
    Sent = "Sent"
    Delivered = "Delivered"
    Failed = "Failed"
    Unknown = "Unknown"


class NotificationDeliveryOutcome(Enum):
    Sent = "Sent"
    Failed = "Failed"
    Unknown = "Unknown"


class NotificationStateEventType(Enum):
    notification_message_create = "notification.message.create"
    notification_read = "notification.read"
    notification_sent = "notification.sent"
    notification_send_unknown = "notification.send_unknown"
    notification_delivered = "notification.delivered"


class NotificationReadState(Enum):
    UNREAD = "UNREAD"
    READ = "READ"


class NotificationPresentation(Enum):
    FULL = "FULL"
    PRESENCE_ONLY = "PRESENCE_ONLY"


class ScheduleDailyTrigger(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["DAILY"]
    local_time: Annotated[str, Field(pattern="^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$")]


class Weekday(RootModel[int]):
    root: Annotated[int, Field(ge=1, le=7)]


class ScheduleWeeklyTrigger(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["WEEKLY"]
    local_time: Annotated[str, Field(pattern="^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$")]
    weekdays: Annotated[list[Weekday], Field(max_length=7, min_length=1)]


class RunState(Enum):
    Created = "Created"
    Running = "Running"
    WaitingHuman = "WaitingHuman"
    WaitingDevice = "WaitingDevice"
    Unknown = "Unknown"
    Succeeded = "Succeeded"
    Failed = "Failed"
    Rejected = "Rejected"
    Expired = "Expired"
    Cancelled = "Cancelled"


class NotificationQuietHours(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    enabled: bool
    start: Annotated[str, Field(pattern="^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$")]
    end: Annotated[str, Field(pattern="^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$")]
    timezone: Annotated[str, Field(max_length=64, min_length=1)]


class PersonalError(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class PersonalExecutionBudget(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    max_calls: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    max_tokens: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    max_audio_seconds: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    max_tool_calls: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    max_runtime_seconds: Annotated[int, Field(ge=1)]
    max_cost: Annotated[str, Field(pattern="^(0|[1-9][0-9]{0,15})(\\.[0-9]{1,8})?$")]
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    max_child_runs: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]
    max_loop_iterations: Annotated[str, Field(pattern="^(0|[1-9][0-9]*)$")]


class ScheduleEventTrigger(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["EVENT"]
    subscription_ref: UUID
    event_schema_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    condition_ref: UUID


class ScheduleDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    purpose: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    task_scope: ScheduleScope
    department_id: UUID | None
    service_delegation_ref: UUID | None
    responsible_employee_id: UUID
    scope_ref: UUID
    application_id: UUID
    manifest_id: UUID
    input_template_ref: UUID
    trigger: ScheduleDailyTrigger | ScheduleWeeklyTrigger | ScheduleEventTrigger
    timezone: Annotated[str, Field(max_length=64, min_length=1)]
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    ambiguous_time_policy: ScheduleAmbiguousTimePolicy
    nonexistent_time_policy: ScheduleNonexistentTimePolicy
    execution_location: ScheduleLocation
    device_id: UUID | None
    allow_cloud_continuation: bool
    budget_scope_id: UUID
    single_budget: PersonalExecutionBudget
    period_budget: PersonalExecutionBudget
    budget_period: ScheduleBudgetPeriod
    maximum_concurrency: Annotated[int, Field(ge=1)]
    overlap_policy: ScheduleOverlapPolicy
    maximum_pending_occurrences: Annotated[int, Field(ge=0)]
    missed_policy: ScheduleMissedPolicy
    catch_up_window_seconds: Annotated[int | None, Field(ge=1)]
    catch_up_authorization_ref: UUID | None
    failure_threshold: Annotated[int, Field(ge=1)]
    failure_action: ScheduleFailureAction
    notification_settings_ref: UUID


class ScheduleAttribution(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    owner_kind: ScheduleOwnerKind
    initiator_id: UUID
    executor_id: UUID
    employee_owner_id: UUID | None
    service_owner_id: UUID | None
    department_id: UUID | None
    cost_center_id: UUID | None
    budget_scope_id: UUID


class ScheduleActivationRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    authorization_ref: UUID
    authorization_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    attribution: ScheduleAttribution
    budget_policy_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    allow_cloud_continuation: bool
    cloud_continuation_authorization_ref: UUID | None
    activated_by: UUID
    activated_at: AwareDatetime


class PersonalResourceMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    source_ref: UUID
    created_by: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime


class PersonalDeletedMetadata(BaseModel):
    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    source_ref: UUID
    status: Literal["Deleted"]
    tombstone_id: UUID
    policy_ref: UUID
    deleted_by: UUID
    deleted_at: AwareDatetime
    propagation_result_ref: Annotated[str, Field(min_length=1, pattern="\\S")]


class ScheduleAttentionItem(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: ScheduleAttentionKind
    run_id: UUID
    run_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    result_ref: Annotated[str, Field(min_length=1, pattern="\\S")]
    observed_at: AwareDatetime


class ScheduleDataView(PersonalResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["SCHEDULE"]
    definition: ScheduleDefinition
    status: ScheduleStatus
    active_configuration: ScheduleActivationRecord | None
    next_trigger_at: AwareDatetime | None
    last_occurrence_ref: Annotated[str | None, Field(min_length=1)]
    paused_at: AwareDatetime | None
    pause_reason_ref: UUID | None
    acknowledgement_ref: UUID | None
    attention: list[ScheduleAttentionItem]


class ScheduleDeletedView(PersonalDeletedMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["SCHEDULE"]


class ScheduleCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: ScheduleDefinition


class SchedulePatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: ScheduleDefinition


class PersonalCommandInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class ScheduleResumeInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    authorize_future_triggers: Literal[True]
    confirm_configuration: Literal[True]


class PersonalDeleteInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    policy_ref: UUID


class ScheduleAcknowledgeInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    occurrence_id: UUID


class ScheduleOccurrence(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    occurrence_id: UUID
    schedule_id: UUID
    schedule_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    owner_id: UUID
    trigger_id: UUID
    source_event_id: UUID | None
    scheduled_at: AwareDatetime
    window_ends_at: AwareDatetime
    disposition: ScheduleOccurrenceDisposition
    decision_at: AwareDatetime | None
    decision_ref: UUID | None
    run_id: UUID | None
    run_version: PersonalVersion | None
    run_state: RunState | None
    attribution: ScheduleAttribution
    evidence_refs: list[PersonalRef]


class MemoryDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    content: Annotated[str, Field(max_length=8000, min_length=1, pattern="\\S")]
    purpose: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    source_kind: MemorySourceKind
    source_ref: UUID | None
    expires_at: AwareDatetime | None
    visibility: MemoryVisibility
    scope_ref: UUID
    sharing_publication_ref: UUID | None
    retention_policy_id: UUID


class MemorySharingRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    visibility: MemoryVisibility
    scope_ref: UUID
    publication_ref: UUID | None


class MemoryDataView(PersonalResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["MEMORY"]
    definition: MemoryDefinition
    status: MemoryContentStatus
    source_version: Annotated[str, Field(min_length=1, pattern="\\S")]
    source_acl_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    confirmation_ref: UUID | None
    confirmed_revision: PersonalVersion | None
    restriction_ref: UUID | None
    acknowledgement_ref: UUID | None
    sharing_state: MemorySharingState
    effective_sharing: MemorySharingRecord


class MemoryRestrictedView(PersonalResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["MEMORY"]
    status: Literal["Restricted"]
    source_version: Annotated[str, Field(min_length=1, pattern="\\S")]
    source_acl_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    restriction_ref: UUID


class MemoryDeletedView(PersonalDeletedMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["MEMORY"]


class MemoryCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: MemoryDefinition
    consent_to_use: Literal[True]


class MemoryPatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    definition: MemoryDefinition
    consent_to_use: Literal[True]


class MemoryConsentInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    consent_to_use: Literal[True]


class MemoryRevisionRecord(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    memory_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    change_kind: MemoryChangeKind
    changed_by: UUID
    changed_at: AwareDatetime
    change_ref: UUID
    source_ref: UUID
    source_version: Annotated[str, Field(min_length=1, pattern="\\S")]


class NotificationSettingsDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    enabled_event_types: list[NotificationEventType]
    channels: Annotated[list[NotificationChannel], Field(max_length=2, min_length=1)]
    quiet_hours: NotificationQuietHours
    hide_body_when_locked: Literal[True]
    public_device_presence_only: Literal[True]
    allowed_event_policy_ref: UUID
    overdue_policy_ref: UUID
    handoff_policy_ref: UUID
    channel_exception_policy_ref: UUID


class NotificationSettingsView(PersonalResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["NOTIFICATION_SETTINGS"]
    definition: NotificationSettingsDefinition
    dispatch_state: NotificationDispatchState
    acknowledgement_ref: UUID | None


class NotificationDeletedView(PersonalDeletedMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: NotificationKind


class NotificationCreateInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["NOTIFICATION_SETTINGS"]
    definition: NotificationSettingsDefinition


class NotificationPatchInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["NOTIFICATION_SETTINGS"]
    definition: NotificationSettingsDefinition


class NotificationAcknowledgeInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    displayed_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class NotificationReadReceipt(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    receipt_id: UUID
    kind: Literal["READ"]
    notification_id: UUID
    displayed_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    read_by: UUID
    read_at: AwareDatetime
    evidence_ref: UUID


class SchedulePage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[ScheduleDataView | ScheduleDeletedView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class MemoryPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[MemoryDataView | MemoryRestrictedView | MemoryDeletedView]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class ScheduleOccurrencePage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[ScheduleOccurrence]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class MemoryRevisionPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[MemoryRevisionRecord]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class PersonalErrorModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: Annotated[str, Field(pattern="^[A-Z][A-Z0-9_]*$")]
    request_id: UUID
    message: Annotated[str, Field(min_length=1)]
    recovery_action: RecoveryAction
    retryable: Literal[False]
    related_refs: list[str]


class NotificationMessageView(PersonalResourceMetadata):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["NOTIFICATION"]
    receiver_id: UUID
    event_id: UUID
    event_type: NotificationEventType
    source_occurred_at: AwareDatetime
    source_kind: NotificationSourceKind
    source_resource_id: UUID
    source_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_run_id: UUID | None
    title: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    settings_id: UUID
    settings_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    deduplication_hash: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    channel: NotificationChannel
    dispatch_state: NotificationDispatchState
    delivery_status: NotificationDeliveryState
    receipt_ref: Annotated[str | None, Field(min_length=1)]
    send_after: AwareDatetime | None
    sent_at: AwareDatetime | None
    delivered_at: AwareDatetime | None
    presentation: NotificationPresentation
    content_ref: Annotated[str | None, Field(min_length=1)]
    read_state: NotificationReadState
    read_receipt_ref: Annotated[str | None, Field(min_length=1)]
    read_at: AwareDatetime | None
    read_by: UUID | None
    error: PersonalErrorModel | None


class NotificationDeliveryReceipt(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    environment_id: UUID
    organization_id: UUID
    receipt_id: UUID
    kind: Literal["DELIVERY"]
    notification_id: UUID
    receiver_id: UUID
    attempt_id: UUID
    channel: NotificationChannel
    status: NotificationAttemptState
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    source_receipt_ref: Annotated[str | None, Field(min_length=1)]
    evidence_refs: list[PersonalRef]
    error: PersonalErrorModel | None


class NotificationPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[NotificationSettingsView | NotificationMessageView | NotificationDeletedView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    total_count: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")] = None
    as_of: AwareDatetime | None = None


class NotificationReceiptPage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    items: list[NotificationDeliveryReceipt | NotificationReadReceipt]
    next_cursor: Annotated[str | None, Field(min_length=1)]


class NotificationDeliveryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_id: UUID
    attempt_id: UUID
    channel: Literal["WORKBENCH"]


class NotificationDeliveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    notification_id: UUID
    receiver_id: UUID
    attempt_id: UUID
    channel: Literal["WORKBENCH"]
    status: NotificationDeliveryOutcome
    sent_at: AwareDatetime | None
    error: PersonalErrorModel | None


class NotificationDeliveryEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    notification_id: UUID
    receiver_id: UUID
    attempt_id: UUID
    channel: Literal["WORKBENCH"]
    displayed_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_request_ref: UUID


class NotificationDeliveryAcknowledgeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID
    displayed_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    source_request_ref: UUID


class NotificationDeliveryAttemptView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    notification_id: UUID
    receiver_id: UUID
    attempt_id: UUID
    channel: NotificationChannel
    status: NotificationAttemptState
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    source_request_ref: Annotated[str | None, Field(min_length=1)]
    error: PersonalErrorModel | None


class NotificationConsumptionInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    source_kind: NotificationSourceKind
    event_id: UUID
    source_resource_id: UUID
    source_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    receiver_id: UUID


class NotificationConsumptionResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    source_kind: NotificationSourceKind
    event_id: UUID
    source_resource_id: UUID
    source_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    receiver_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    state: NotificationConsumptionState
    notification_ids: list[UUID]
    error: PersonalErrorModel | None


class NotificationStateEvent(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    event_id: UUID
    notification_id: UUID
    attempt_id: UUID | None
    receiver_id: UUID
    channel: NotificationChannel
    message_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    event_type: NotificationStateEventType
    delivery_status: NotificationDeliveryState
    occurred_at: AwareDatetime
    audit_ref: UUID


class NotificationExportRequestKey(RootModel[str]):
    root: Annotated[str, Field(max_length=128, min_length=1, pattern="\\S")]


class NotificationExportFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: NotificationChannel | None = None
    delivery_status: NotificationDeliveryState | None = None
    read_state: NotificationReadState | None = None
    search: Annotated[str | None, Field(max_length=2000, min_length=1, pattern="\\S")] = None


class NotificationExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filters: NotificationExportFilter
    purpose: Annotated[str, Field(max_length=128, min_length=1, pattern="\\S")]
    expected_scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class NotificationExportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    document: NotificationMessageView


class NotificationExportContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    environment_id: UUID
    organization_id: UUID
    export_id: UUID
    snapshot_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    principal_id: UUID
    scope_id: UUID
    scope_version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    as_of: AwareDatetime
    generated_at: AwareDatetime
    filters: NotificationExportFilter
    purpose: Annotated[str, Field(max_length=128, min_length=1, pattern="\\S")]
    items: list[NotificationExportItem]
