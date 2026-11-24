export type PersonalId = string;
export type PersonalVersion = string;
export type PersonalCount = string;
export type PersonalOptionalId = string | null;
export type PersonalRef = string;
export type PersonalOptionalRef = string | null;
export type PersonalReason = string;
export type PersonalTime = string;
export type PersonalOptionalTime = string | null;
export type PersonalLocalTime = string;
export type PersonalDecimal = string;
export type PersonalRefs = PersonalRef[];
export type ScheduleScope = "PERSONAL" | "DEPARTMENT";
export type ScheduleLocation = "CLOUD" | "DEVICE";
export type ScheduleStatus =
  | "Draft"
  | "Enabled"
  | "Paused"
  | "Expired"
  | "Restricted";
export type ScheduleOverlapPolicy = "SKIP" | "WAIT";
export type ScheduleMissedPolicy = "SKIP" | "CATCH_UP_WITHIN_WINDOW";
export type ScheduleAmbiguousTimePolicy =
  | "FIRST_OCCURRENCE"
  | "SECOND_OCCURRENCE"
  | "SKIP";
export type ScheduleNonexistentTimePolicy = "SKIP" | "SHIFT_FORWARD";
export type ScheduleFailureAction = "NOTIFY_OWNER" | "PAUSE_PLAN";
export type ScheduleBudgetPeriod = "DAY" | "WEEK" | "MONTH";
export type ScheduleOwnerKind = "EMPLOYEE" | "SERVICE";
export type ScheduleAttentionKind =
  | "WAITING_ORIGINAL_RESULT"
  | "WAITING_HUMAN"
  | "BUDGET_REVIEW";
export type ScheduleOccurrenceDisposition =
  | "PENDING"
  | "QUEUED"
  | "CREATED"
  | "SKIPPED_OVERLAP"
  | "MISSED"
  | "REJECTED"
  | "FAILED"
  | "CANCELLED";
export type MemorySourceKind = "EMPLOYEE_INPUT" | "DOCUMENT" | "PROJECT";
export type MemoryVisibility = "PERSONAL" | "TEAM";
export type MemorySharingState =
  | "PERSONAL"
  | "PENDING"
  | "PUBLISHED"
  | "RESTRICTED";
export type MemoryStatus =
  | "PendingConfirmation"
  | "Active"
  | "Paused"
  | "Expired"
  | "Restricted";
export type MemoryContentStatus =
  | "PendingConfirmation"
  | "Active"
  | "Paused"
  | "Expired";
export type MemoryChangeKind =
  | "CREATED"
  | "UPDATED"
  | "PAUSED"
  | "RESUMED"
  | "ACKNOWLEDGED"
  | "DELETED"
  | "RESTRICTED";
export type NotificationKind = "NOTIFICATION_SETTINGS" | "NOTIFICATION";
export type NotificationSourceKind = "RUN" | "WAIT" | "CASE";
export type NotificationConsumptionState =
  | "QUEUED"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "REJECTED"
  | "UNKNOWN";
export type NotificationChannel = "WORKBENCH" | "HEYSENLY";
export type NotificationEventType =
  | "TASK_COMPLETED"
  | "HUMAN_REQUIRED"
  | "BUDGET_WARNING"
  | "OVERDUE"
  | "HANDOFF_RECEIVED"
  | "HANDOFF_RETURNED"
  | "HANDOFF_CLOSED"
  | "CHANNEL_RECEIPT_EXCEPTION";
export type NotificationDispatchState = "Enabled" | "Paused";
export type NotificationDeliveryState =
  | "Pending"
  | "Deferred"
  | "Sent"
  | "Delivered"
  | "Failed"
  | "Unknown"
  | "Suppressed";
export type NotificationAttemptState =
  | "Sending"
  | "Sent"
  | "Delivered"
  | "Failed"
  | "Unknown";
export type NotificationReadState = "UNREAD" | "READ";
export type NotificationDeliveryOutcome = "Sent" | "Failed" | "Unknown";
export type NotificationStateEventType =
  | "notification.message.create"
  | "notification.read"
  | "notification.sent"
  | "notification.send_unknown"
  | "notification.delivered";

export interface NotificationStateEvent {
  schema_version: "1.0.0";
  environment_id: PersonalId;
  organization_id: PersonalId;
  event_id: PersonalId;
  notification_id: PersonalId;
  attempt_id: PersonalOptionalId;
  receiver_id: PersonalId;
  channel: NotificationChannel;
  message_version: PersonalVersion;
  event_type: NotificationStateEventType;
  delivery_status: NotificationDeliveryState;
  occurred_at: PersonalTime;
  audit_ref: PersonalId;
}

export type NotificationPresentation = "FULL" | "PRESENCE_ONLY";
export type ScheduleTrigger =
  | ScheduleDailyTrigger
  | ScheduleWeeklyTrigger
  | ScheduleEventTrigger;

export type ScheduleDefinition = {
  name: string;
  purpose: PersonalReason;
  task_scope: ScheduleScope;
  department_id: PersonalOptionalId;
  service_delegation_ref: PersonalOptionalId;
  responsible_employee_id: PersonalId;
  scope_ref: PersonalId;
  application_id: PersonalId;
  manifest_id: PersonalId;
  input_template_ref: PersonalId;
  trigger: ScheduleTrigger;
  timezone: string;
  starts_at: PersonalTime;
  ends_at: PersonalTime;
  ambiguous_time_policy: ScheduleAmbiguousTimePolicy;
  nonexistent_time_policy: ScheduleNonexistentTimePolicy;
  execution_location: ScheduleLocation;
  device_id: PersonalOptionalId;
  allow_cloud_continuation: boolean;
  budget_scope_id: PersonalId;
  single_budget: PersonalExecutionBudget;
  period_budget: PersonalExecutionBudget;
  budget_period: ScheduleBudgetPeriod;
  maximum_concurrency: number;
  overlap_policy: ScheduleOverlapPolicy;
  maximum_pending_occurrences: number;
  missed_policy: ScheduleMissedPolicy;
  catch_up_window_seconds: number | null;
  catch_up_authorization_ref: PersonalOptionalId;
  failure_threshold: number;
  failure_action: ScheduleFailureAction;
  notification_settings_ref: PersonalId;
};

export type ScheduleAttribution = {
  owner_kind: ScheduleOwnerKind;
  initiator_id: PersonalId;
  executor_id: PersonalId;
  employee_owner_id: PersonalOptionalId;
  service_owner_id: PersonalOptionalId;
  department_id: PersonalOptionalId;
  cost_center_id: PersonalOptionalId;
  budget_scope_id: PersonalId;
};

export type ScheduleActivationRecord = {
  revision: PersonalVersion;
  definition_ref: PersonalRef;
  authorization_ref: PersonalId;
  authorization_version: PersonalVersion;
  attribution: ScheduleAttribution;
  budget_policy_version: PersonalVersion;
  allow_cloud_continuation: boolean;
  cloud_continuation_authorization_ref: PersonalOptionalId;
  activated_by: PersonalId;
  activated_at: PersonalTime;
};

export type ScheduleDataView = PersonalResourceMetadata & {
  kind: "SCHEDULE";
  definition: ScheduleDefinition;
  status: ScheduleStatus;
  active_configuration: ScheduleActivationRecord | null;
  next_trigger_at: PersonalOptionalTime;
  last_occurrence_ref: PersonalOptionalRef;
  paused_at: PersonalOptionalTime;
  pause_reason_ref: PersonalOptionalId;
  acknowledgement_ref: PersonalOptionalId;
  attention: ScheduleAttentionItem[];
  [k: string]: unknown;
};
export type ScheduleDeletedView = PersonalDeletedMetadata & {
  kind: "SCHEDULE";
  [k: string]: unknown;
};
export type ScheduleView = ScheduleDataView | ScheduleDeletedView;

export type ScheduleOccurrence = {
  environment_id: PersonalId;
  organization_id: PersonalId;
  occurrence_id: PersonalId;
  schedule_id: PersonalId;
  schedule_version: PersonalVersion;
  owner_id: PersonalId;
  trigger_id: PersonalId;
  source_event_id: PersonalOptionalId;
  scheduled_at: PersonalTime;
  window_ends_at: PersonalTime;
  disposition: ScheduleOccurrenceDisposition;
  decision_at: PersonalOptionalTime;
  decision_ref: PersonalOptionalId;
  run_id: PersonalOptionalId;
  run_version: PersonalVersion | null;
  run_state:
    | (
        | "Created"
        | "Running"
        | "WaitingHuman"
        | "WaitingDevice"
        | "Unknown"
        | "Succeeded"
        | "Failed"
        | "Rejected"
        | "Expired"
        | "Cancelled"
      )
    | null;
  attribution: ScheduleAttribution;
  evidence_refs: PersonalRefs;
};

export type MemoryDefinition = {
  content: string;
  purpose: PersonalReason;
  source_kind: MemorySourceKind;
  source_ref: PersonalOptionalId;
  expires_at: PersonalOptionalTime;
  visibility: MemoryVisibility;
  scope_ref: PersonalId;
  sharing_publication_ref: PersonalOptionalId;
  retention_policy_id: PersonalId;
};
export type MemorySharingRecord = {
  visibility: MemoryVisibility;
  scope_ref: PersonalId;
  publication_ref: PersonalOptionalId;
};
export type MemoryDataView = PersonalResourceMetadata & {
  kind: "MEMORY";
  definition: MemoryDefinition;
  status: MemoryContentStatus;
  source_version: PersonalRef;
  source_acl_version: PersonalVersion;
  confirmation_ref: PersonalOptionalId;
  confirmed_revision: PersonalVersion | null;
  restriction_ref: PersonalOptionalId;
  acknowledgement_ref: PersonalOptionalId;
  sharing_state: MemorySharingState;
  effective_sharing: MemorySharingRecord;
  [k: string]: unknown;
};
export type MemoryRestrictedView = PersonalResourceMetadata & {
  kind: "MEMORY";
  status: "Restricted";
  source_version: PersonalRef;
  source_acl_version: PersonalVersion;
  restriction_ref: PersonalId;
  [k: string]: unknown;
};
export type MemoryDeletedView = PersonalDeletedMetadata & {
  kind: "MEMORY";
  [k: string]: unknown;
};
export type MemoryView =
  | MemoryDataView
  | MemoryRestrictedView
  | MemoryDeletedView;

export type NotificationSettingsView = PersonalResourceMetadata & {
  kind: "NOTIFICATION_SETTINGS";
  definition: NotificationSettingsDefinition;
  dispatch_state: NotificationDispatchState;
  acknowledgement_ref: PersonalOptionalId;
  [k: string]: unknown;
};
export type NotificationMessageView = PersonalResourceMetadata & {
  kind: "NOTIFICATION";
  receiver_id: PersonalId;
  event_id: PersonalId;
  event_type: NotificationEventType;
  source_occurred_at: PersonalTime;
  source_kind: NotificationSourceKind;
  source_resource_id: PersonalId;
  source_version: PersonalVersion;
  source_run_id: PersonalOptionalId;
  title: string;
  settings_id: PersonalId;
  settings_revision: PersonalVersion;
  deduplication_hash: string;
  channel: NotificationChannel;
  dispatch_state: NotificationDispatchState;
  delivery_status: NotificationDeliveryState;
  receipt_ref: PersonalOptionalRef;
  send_after: PersonalOptionalTime;
  sent_at: PersonalOptionalTime;
  delivered_at: PersonalOptionalTime;
  presentation: NotificationPresentation;
  content_ref: PersonalOptionalRef;
  read_state: NotificationReadState;
  read_receipt_ref: PersonalOptionalRef;
  read_at: PersonalOptionalTime;
  read_by: PersonalOptionalId;
  error: PersonalError | null;
  [k: string]: unknown;
};
export type NotificationDeletedView = PersonalDeletedMetadata & {
  kind: NotificationKind;
  [k: string]: unknown;
};
export type NotificationView =
  | NotificationSettingsView
  | NotificationMessageView
  | NotificationDeletedView;
export type NotificationDeliveryReceipt = {
  environment_id: PersonalId;
  organization_id: PersonalId;
  receipt_id: PersonalId;
  kind: "DELIVERY";
  notification_id: PersonalId;
  receiver_id: PersonalId;
  attempt_id: PersonalId;
  channel: NotificationChannel;
  status: NotificationAttemptState;
  started_at: PersonalTime;
  finished_at: PersonalOptionalTime;
  source_receipt_ref: PersonalOptionalRef;
  evidence_refs: PersonalRefs;
  error: PersonalError | null;
};

export interface PersonalError {
  code: string;
  request_id: PersonalId;
  message: string;
  recovery_action:
    | "REAUTHENTICATE"
    | "READ_CURRENT"
    | "REVISE_INPUT"
    | "REQUEST_ACCESS"
    | "RECONCILE_ORIGINAL"
    | "CONTACT_OWNER"
    | "RESUME_STREAM";
  retryable: false;
  related_refs: string[];
}
export interface PersonalExecutionBudget {
  max_calls: PersonalCount;
  max_tokens: PersonalCount;
  max_audio_seconds: PersonalDecimal;
  max_tool_calls: PersonalCount;
  max_runtime_seconds: number;
  max_cost: PersonalDecimal;
  currency: string;
  max_child_runs: PersonalCount;
  max_loop_iterations: PersonalCount;
}
export interface ScheduleDailyTrigger {
  kind: "DAILY";
  local_time: PersonalLocalTime;
}
export interface ScheduleWeeklyTrigger {
  kind: "WEEKLY";
  local_time: PersonalLocalTime;
  weekdays:
    | [number]
    | [number, number]
    | [number, number, number]
    | [number, number, number, number]
    | [number, number, number, number, number]
    | [number, number, number, number, number, number]
    | [number, number, number, number, number, number, number];
}
export interface ScheduleEventTrigger {
  kind: "EVENT";
  subscription_ref: PersonalId;
  event_schema_ref: PersonalRef;
  condition_ref: PersonalId;
}
export interface PersonalResourceMetadata {
  environment_id: PersonalId;
  organization_id: PersonalId;
  resource_id: PersonalId;
  version: PersonalVersion;
  revision: PersonalVersion;
  owner_id: PersonalId;
  source_ref: PersonalId;
  created_by: PersonalId;
  created_at: PersonalTime;
  updated_at: PersonalTime;
  [k: string]: unknown;
}
export interface PersonalDeletedMetadata {
  environment_id: PersonalId;
  organization_id: PersonalId;
  resource_id: PersonalId;
  version: PersonalVersion;
  revision: PersonalVersion;
  owner_id: PersonalId;
  source_ref: PersonalId;
  status: "Deleted";
  tombstone_id: PersonalId;
  policy_ref: PersonalId;
  deleted_by: PersonalId;
  deleted_at: PersonalTime;
  propagation_result_ref: PersonalRef;
  [k: string]: unknown;
}
export interface ScheduleAttentionItem {
  kind: ScheduleAttentionKind;
  run_id: PersonalId;
  run_version: PersonalVersion;
  result_ref: PersonalRef;
  observed_at: PersonalTime;
}
export interface ScheduleCreateInput {
  definition: ScheduleDefinition;
}
export interface SchedulePatchInput {
  definition: ScheduleDefinition;
}
export interface PersonalCommandInput {
  version: PersonalVersion;
  source_ref: PersonalId;
  reason: PersonalReason;
}
export interface ScheduleResumeInput {
  version: PersonalVersion;
  revision: PersonalVersion;
  source_ref: PersonalId;
  reason: PersonalReason;
  authorize_future_triggers: true;
  confirm_configuration: true;
}
export interface PersonalDeleteInput {
  version: PersonalVersion;
  source_ref: PersonalId;
  reason: PersonalReason;
  policy_ref: PersonalId;
}
export interface ScheduleAcknowledgeInput {
  version: PersonalVersion;
  source_ref: PersonalId;
  reason: PersonalReason;
  occurrence_id: PersonalId;
}
export interface MemoryCreateInput {
  definition: MemoryDefinition;
  consent_to_use: true;
}
export interface MemoryPatchInput {
  definition: MemoryDefinition;
  consent_to_use: true;
}
export interface MemoryConsentInput {
  version: PersonalVersion;
  revision: PersonalVersion;
  source_ref: PersonalId;
  reason: PersonalReason;
  consent_to_use: true;
}
export interface MemoryRevisionRecord {
  environment_id: PersonalId;
  organization_id: PersonalId;
  memory_id: PersonalId;
  revision: PersonalVersion;
  change_kind: MemoryChangeKind;
  changed_by: PersonalId;
  changed_at: PersonalTime;
  change_ref: PersonalId;
  source_ref: PersonalId;
  source_version: PersonalRef;
}
export interface NotificationQuietHours {
  enabled: boolean;
  start: PersonalLocalTime;
  end: PersonalLocalTime;
  timezone: string;
}
export interface NotificationSettingsDefinition {
  enabled_event_types: NotificationEventType[];
  channels: [NotificationChannel] | [NotificationChannel, NotificationChannel];
  quiet_hours: NotificationQuietHours;
  hide_body_when_locked: true;
  public_device_presence_only: true;
  allowed_event_policy_ref: PersonalId;
  overdue_policy_ref: PersonalId;
  handoff_policy_ref: PersonalId;
  channel_exception_policy_ref: PersonalId;
}
export interface NotificationCreateInput {
  kind: "NOTIFICATION_SETTINGS";
  definition: NotificationSettingsDefinition;
}
export interface NotificationPatchInput {
  kind: "NOTIFICATION_SETTINGS";
  definition: NotificationSettingsDefinition;
}
export interface NotificationAcknowledgeInput {
  version: PersonalVersion;
  source_ref: PersonalId;
  reason: PersonalReason;
  displayed_revision: PersonalVersion;
}
export interface NotificationReadReceipt {
  environment_id: PersonalId;
  organization_id: PersonalId;
  receipt_id: PersonalId;
  kind: "READ";
  notification_id: PersonalId;
  displayed_revision: PersonalVersion;
  read_by: PersonalId;
  read_at: PersonalTime;
  evidence_ref: PersonalId;
}
export interface SchedulePage {
  items: ScheduleView[];
  next_cursor: PersonalOptionalRef;
}
export interface MemoryPage {
  items: MemoryView[];
  next_cursor: PersonalOptionalRef;
}
export interface NotificationPage {
  items: NotificationView[];
  next_cursor: PersonalOptionalRef;
  total_count?: string | null;
  as_of?: string | null;
}
export interface ScheduleOccurrencePage {
  items: ScheduleOccurrence[];
  next_cursor: PersonalOptionalRef;
}
export interface MemoryRevisionPage {
  items: MemoryRevisionRecord[];
  next_cursor: PersonalOptionalRef;
}
export interface NotificationReceiptPage {
  items: (NotificationDeliveryReceipt | NotificationReadReceipt)[];
  next_cursor: PersonalOptionalRef;
}
export interface NotificationDeliveryInput {
  notification_id: PersonalId;
  attempt_id: PersonalId;
  channel: "WORKBENCH";
}
export interface NotificationDeliveryResult {
  schema_version: "1.0.0";
  environment_id: PersonalId;
  organization_id: PersonalId;
  run_id: PersonalId;
  step_id: PersonalId;
  job_id: PersonalId;
  notification_id: PersonalId;
  receiver_id: PersonalId;
  attempt_id: PersonalId;
  channel: "WORKBENCH";
  status: NotificationDeliveryOutcome;
  sent_at: PersonalOptionalTime;
  error: PersonalError | null;
}
export interface NotificationDeliveryEvent {
  schema_version: "1.0.0";
  environment_id: PersonalId;
  organization_id: PersonalId;
  notification_id: PersonalId;
  receiver_id: PersonalId;
  attempt_id: PersonalId;
  channel: "WORKBENCH";
  displayed_revision: PersonalVersion;
  source_request_ref: PersonalId;
}
export interface NotificationDeliveryAcknowledgeInput {
  attempt_id: PersonalId;
  displayed_revision: PersonalVersion;
  source_request_ref: PersonalId;
}
export interface NotificationDeliveryAttemptView {
  environment_id: PersonalId;
  organization_id: PersonalId;
  notification_id: PersonalId;
  receiver_id: PersonalId;
  attempt_id: PersonalId;
  channel: NotificationChannel;
  status: NotificationAttemptState;
  started_at: PersonalTime;
  finished_at: PersonalOptionalTime;
  source_request_ref: PersonalOptionalRef;
  error: PersonalError | null;
}
export interface NotificationConsumptionInput {
  source_kind: NotificationSourceKind;
  event_id: PersonalId;
  source_resource_id: PersonalId;
  source_version: PersonalVersion;
  receiver_id: PersonalId;
}
export interface NotificationConsumptionResult {
  schema_version: "1.0.0";
  environment_id: PersonalId;
  organization_id: PersonalId;
  source_kind: NotificationSourceKind;
  event_id: PersonalId;
  source_resource_id: PersonalId;
  source_version: PersonalVersion;
  receiver_id: PersonalId;
  run_id: PersonalId;
  step_id: PersonalId;
  job_id: PersonalId;
  state: NotificationConsumptionState;
  notification_ids: PersonalId[];
  error: PersonalError | null;
}

export type NotificationExportRequestKey = string;

export interface NotificationExportFilter {
  channel?: NotificationChannel;
  delivery_status?: NotificationDeliveryState;
  read_state?: NotificationReadState;
  search?: PersonalReason;
}

export interface NotificationExportInput {
  filters: NotificationExportFilter;
  purpose: string;
  expected_scope_version: PersonalVersion;
}

export interface NotificationExportItem {
  notification_id: PersonalId;
  version: PersonalVersion;
  document: NotificationMessageView;
}

export interface NotificationExportContent {
  schema_version: "1.0.0";
  environment_id: PersonalId;
  organization_id: PersonalId;
  export_id: PersonalId;
  snapshot_id: PersonalId;
  run_id: PersonalId;
  step_id: PersonalId;
  job_id: PersonalId;
  principal_id: PersonalId;
  scope_id: PersonalId;
  scope_version: PersonalVersion;
  as_of: PersonalTime;
  generated_at: PersonalTime;
  filters: NotificationExportFilter;
  purpose: string;
  items: NotificationExportItem[];
}
