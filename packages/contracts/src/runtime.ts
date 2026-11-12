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
