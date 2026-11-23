export interface TriggerStateChange {
  source_run_id: string;
  occurred_at: string;
  enabled: boolean;
}

export interface TriggerHistoryPage {
  application_id: string;
  node_key: string;
  items: TriggerStateChange[];
  next_cursor: string | null;
  as_of: string;
}

export interface TriggerView {
  application_id: string;
  node_key: string;
  queue: string;
  dependencies: string[];
  source_run_id: string;
  discovered_at: string;
  enabled: boolean;
  schedule: TriggerScheduleView | null;
}

export interface TriggerScheduleView {
  trigger_revision: string;
  cron: string;
  timezone: string;
  next_run_at: string | null;
  last_scheduled_at: string | null;
  last_disposition:
    | "CREATED"
    | "MISSED"
    | "REJECTED"
    | "SKIPPED_OVERLAP"
    | "CANCELLED"
    | null;
}

export interface TriggerPage {
  items: TriggerView[];
  as_of: string;
}

export interface AgentStepOutput {
  call_id: string;
  response_ref: string;
  evidence_ref: string;
  provider_request_id: string;
  output: unknown;
}

export interface SchemaDebugVariables {
  [k: string]: unknown;
}

export interface SchemaDebugInput {
  application_revision: string;
  input: SchemaDebugVariables;
  deadline_at: string;
  session_id?: string | null;
  scenario: "standard" | "missing_required";
  scope?: "schema" | "workflow";
}

export interface SchemaDebugReport {
  application_revision: string;
  input_schema_ref: string;
  input_schema_checksum: string;
  configuration_checksum: string;
  scenario: "standard" | "missing_required";
  passed: boolean;
  issues: {
    path: string[];
    keyword: string;
  }[];
  truncated: boolean;
  workflow?: WorkflowDebugResult;
}
/**
 * This interface was referenced by `Senly`'s JSON-Schema
 * via the `definition` "WorkflowDebugResult".
 */
export interface WorkflowDebugResult {
  revision_ref: string;
  checksum: string;
  output_schema_ref: string;
  output_schema_checksum: string;
  output: SchemaDebugVariables | null;
  failed_at: "input" | "node" | "output" | null;
  steps: WorkflowDebugStep[];
  edges?: WorkflowDebugEdge[];
}
/**
 * This interface was referenced by `Senly`'s JSON-Schema
 * via the `definition` "WorkflowDebugStep".
 */
export interface WorkflowDebugStep {
  node_id: string;
  title: string;
  state:
    | "Succeeded"
    | "Failed"
    | "Running"
    | "Pending"
    | "Cancelled"
    | "Skipped"
    | "WaitingHuman"
    | "Rejected"
    | "Expired";
  result_ref: string | null;
  elapsed_ms: number | null;
  node_kind?: string;
  input?: {
    [k: string]: unknown;
  } | null;
  output?: SchemaDebugVariables | null;
  wait_id?: string | null;
  decision_ref?: string | null;
}
/**
 * This interface was referenced by `Senly`'s JSON-Schema
 * via the `definition` "WorkflowDebugEdge".
 */
export interface WorkflowDebugEdge {
  edge_id: string;
  source_id: string;
  target_id: string;
  label: string;
  state: "Selected" | "Skipped" | "Pending";
}
/**
 * This interface was referenced by `Senly`'s JSON-Schema
 * via the `definition` "WorkflowDebugNodeOutput".
 */
export interface WorkflowDebugNodeOutput {
  input?: {
    [k: string]: unknown;
  };
  variables: SchemaDebugVariables;
}

export interface SchemaDebugView {
  run_id: string;
  session_id: string;
  initiator_id: string;
  execution_state:
    | "Succeeded"
    | "Failed"
    | "Running"
    | "WaitingHuman"
    | "Rejected"
    | "Cancelled"
    | "Expired";
  created_at: string;
  report: SchemaDebugReport;
}

export interface SchemaDebugHistory {
  items: SchemaDebugView[];
  next_cursor?: string | null;
}

export type WaitResult = {
  schema_version: "1.0.0";
  environment_id: string;
  organization_id: string;
  run_id: string;
  step_id: string;
  wait_id: string;
  version: string;
  kind: "HUMAN" | "DEVICE" | "EXTERNAL_RESULT" | "UNKNOWN_WRITE";
  status: "Pending" | "Resolved" | "Rejected" | "Expired" | "Cancelled";
  object_id: string;
  object_version: string;
  parameter_hash: string;
  responsible_principal_id: string | null;
  responsible_role: string | null;
  expires_at: string;
  wake_condition_ref: string;
  question: {
    question_type: "NEED_INFO" | "CLARIFICATION" | "CONFIRM_ACTION";
    prompt_text: string;
    object_ref: string;
    parameter_hash: string;
    expires_at: string;
  } | null;
  answer_schema: SchemaVersionBinding | null;
  source_ref: string | null;
  decision_ref: string | null;
  resolution_ref: string | null;
  evidence_refs: string[];
};

export interface SchemaVersionBinding {
  schema_id: string;
  schema_version: string;
}

export interface StepResult {
  schema_version: "1.0.0";
  environment_id: string;
  organization_id: string;
  run_id: string;
  step_id: string;
  node_key: string;
  activation_no: number;
  status:
    | "Ready"
    | "Running"
    | "Waiting"
    | "Succeeded"
    | "Failed"
    | "Skipped"
    | "Cancelled";
  version: string;
  result_ref: string | null;
  blockers: WaitResult[];
  started_at: string | null;
  finished_at: string | null;
  error: {
    code: string;
    request_id: string;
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
  } | null;
}
