// 依据shared.schema.json生成预览，通过文件编辑工具维护类型。
export type UUID = string;
export type Version = string;
export type Sequence = string;
export type RunState =
  | "Created"
  | "Running"
  | "WaitingHuman"
  | "WaitingDevice"
  | "Unknown"
  | "Succeeded"
  | "Failed"
  | "Rejected"
  | "Expired"
  | "Cancelled";
export interface ContinueRunInput {
  expected_version: Version;
  reason: string;
}
export type OriginalWriteStatus = "Unknown" | "Succeeded" | "NotExecuted";
export interface OriginalWriteView {
  run_id: UUID;
  run_version: Version;
  run_state: RunState;
  business_state: string | null;
  metering_state: "NotApplicable" | "Pending" | "Unknown" | "Reconciled";
  audit_state: "Pending" | "Complete" | "Gap";
  wait_id: UUID;
  object_id: UUID;
  object_version: string;
  parameter_hash: string;
  source_ref: string;
  status: OriginalWriteStatus;
  resolution_ref: string | null;
  result_ref: string | null;
  safe_retry_approval_ref: string | null;
  reason: string | null;
  late: boolean;
}
export type Locator =
  | { kind: "text"; text_start: number; text_end: number }
  | { kind: "pdf"; page: number; bbox: [number, number, number, number] };
export type RunInput = RunInput1 & {
  text: string;
  resource_ids: UUID[];
  variables: { [k: string]: unknown };
  source_event_id?: UUID;
};
export type RunInput1 =
  | { text?: string; [k: string]: unknown }
  | { resource_ids?: [unknown, ...unknown[]]; [k: string]: unknown }
  | { variables?: { [k: string]: unknown }; [k: string]: unknown }
  | { [k: string]: unknown };
export type BusinessState = {
  authority: "SOURCE_SYSTEM" | "PLATFORM_CASE" | "NOT_APPLICABLE";
  object_id: string | null;
  state: string | null;
  version: string | null;
  evidence_refs: string[];
  not_applicable_reason: string | null;
};
export type EventData =
  | { kind: "delta"; message_id: UUID; part_index: number; delta: string }
  | { kind: "snapshot"; run: RunView }
  | {
      kind: "resource_changed";
      object_id: UUID;
      resource_type:
        | "step"
        | "message"
        | "reference"
        | "action"
        | "usage"
        | "audit";
      version: Version;
      result_ref: string;
    };
export interface ContextReference {
  environment_id: UUID;
  organization_id: UUID;
  reference_id: UUID;
  doc_id: UUID;
  doc_version: Version;
  chunk_id: UUID;
  source_ref: string;
  section_path: string[];
  locator: Locator;
  content_hash: string;
  acl_version: Version;
  excerpt: string;
  retrieved_at: string;
  score: number | null;
}
export interface CreateRunRequest {
  application_id: UUID;
  manifest_id: UUID;
  session_id?: UUID;
  parent_run_id?: UUID;
  resumed_from_run_id?: UUID;
  input: RunInput;
  purpose: string;
  deadline_at: string;
  context_grant_id?: UUID;
}
export interface RunView {
  run_id: UUID;
  environment_id: UUID;
  organization_id: UUID;
  initiator_id: UUID;
  manifest_id: UUID;
  version: Version;
  resumed_from_run_id?: string | null;
  execution_state: RunState;
  business_state: BusinessState;
  metering_state: "NotApplicable" | "Pending" | "Unknown" | "Reconciled";
  audit_state: "Pending" | "Complete" | "Gap";
  snapshot_sequence: Sequence;
  cursor: string;
  created_at: string;
  deadline_at: string;
}
export interface ResourcePointer {
  object_id: UUID;
  resource_type:
    | "step"
    | "message"
    | "reference"
    | "action"
    | "usage"
    | "audit";
  version: Version;
  result_ref: string;
}
export interface RunSnapshot {
  run: RunView;
  resources: ResourcePointer[];
}
export interface MessageContent {
  schema_version: "1.0.0";
  environment_id: UUID;
  organization_id: UUID;
  run_id: UUID;
  message_id: UUID;
  message_version: Version;
  text: string;
  next_part_index: number;
}
export interface PersonalTaskResourceLink {
  resource_id: UUID;
  version: Version;
  result_ref: string;
}
export type PersonalTaskStep = {
  step_id: UUID;
  run_id: UUID;
  version: Version;
  execution_location: "CLOUD" | "DEVICE";
  device_session_id: string | null;
  result_ref: string;
};
export type PersonalTaskCost = {
  currency: string;
  actual_amount: string | null;
  metering_state: "NotApplicable" | "Pending" | "Unknown" | "Reconciled";
  call_set_snapshot_ref: string;
  includes_child_runs: true;
};
export type PersonalTaskView = {
  run: RunView;
  parent_run_id: string | null;
  parent_step_id: string | null;
  child_run_ids: UUID[];
  schedule_id: string | null;
  schedule_occurrence_id: string | null;
  steps: PersonalTaskStep[];
  cases: PersonalTaskResourceLink[];
  artifacts: PersonalTaskResourceLink[];
  actual_costs: PersonalTaskCost[];
  as_of: string;
};
export interface PersonalTaskPage {
  items: PersonalTaskView[];
  next_cursor: string | null;
  as_of: string;
}
export interface MessageResult {
  schema_version: "1.0.0";
  message_id: UUID;
  status: "Streaming" | "Completed" | "Interrupted";
  content_ref: string;
  reference_ids: UUID[];
  verified: boolean;
  summary: string | null;
  next_part_index: number;
}
export interface StreamEvent {
  schema_version: "1.0.0";
  event_id: UUID;
  event_type:
    | "run.snapshot"
    | "run.state_changed"
    | "step.started"
    | "step.waiting"
    | "step.updated"
    | "message.delta"
    | "message.updated"
    | "message.completed"
    | "reference.available"
    | "action.updated"
    | "usage.updated"
    | "audit.updated"
    | "run.finished";
  run_id: UUID;
  environment_id: UUID;
  organization_id: UUID;
  sequence: Version;
  cursor: string;
  aggregate_version: Version;
  occurred_at: string;
  data: EventData;
}
export interface ErrorEnvelope {
  code: string;
  request_id: UUID;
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
