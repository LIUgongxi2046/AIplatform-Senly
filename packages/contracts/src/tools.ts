// 工具类型由tools.schema.json生成预览，动态参数同时验证已登记的业务Schema。
export type MetricValue = {
  object_id: string;
  value: string | null;
  state: "Known" | "Unknown";
};
export interface TimeRange {
  start_at: string;
  end_at: string;
  timezone: string;
}
export interface RetrieveKnowledgeInput {
  query: string;
  resource_ids: string[];
  profile_id: string;
}
export interface ReadReferenceInput {
  reference_id: string;
}
export interface QueryMetricInput {
  definition_version: string;
  object_ids: [string, ...string[]];
  time_range: TimeRange;
}
export interface QueryBusinessObjectInput {
  object_id: string;
  query_version: string;
}
export interface PrepareActionInput {
  definition_version: string;
  object_id: string;
  parameters: { [k: string]: unknown };
  source_version: string;
  approval_ref?: string;
}
export interface ExecuteActionInput {
  action_id: string;
  expected_version: string;
  parameter_hash: string;
}
export interface QueryActionInput {
  action_id: string;
}
export interface AskUserQuestionInput {
  question_type: "NEED_INFO" | "CLARIFICATION" | "CONFIRM_ACTION";
  prompt_text: string;
  object_ref: string;
  parameter_hash: string;
  expires_at: string;
}
export interface CreateCaseInput {
  case_type: string;
  source_refs: [string, ...string[]];
  receiver_role: string;
  completion_rule_id: string;
}
export interface DeliverArtifactInput {
  artifact_id: string;
  version: string;
  receiver_id: string;
  purpose: string;
}
export interface RequestDesktopActionInput {
  action_id: string;
  device_session_id: string;
  grant_ref: string;
}
export interface ToolResultEnvelope {
  result_ref: string;
  schema_version: "1.0.0";
  evidence_refs: string[];
  status: "Accepted" | "Succeeded" | "Failed" | "Rejected" | "Unknown";
}
export interface RetrievalResult {
  references: {
    environment_id: string;
    organization_id: string;
    reference_id: string;
    doc_id: string;
    doc_version: string;
    chunk_id: string;
    source_ref: string;
    section_path: string[];
    locator:
      | { kind: "text"; text_start: number; text_end: number }
      | { kind: "pdf"; page: number; bbox: [number, number, number, number] };
    content_hash: string;
    acl_version: string;
    excerpt: string;
    retrieved_at: string;
    score: number | null;
  }[];
  coverage: "Complete" | "Partial" | "Insufficient";
}
export interface MetricQueryResult {
  values: MetricValue[];
  units: { [k: string]: string | null };
  watermark: string | null;
  source_refs: string[];
}
export interface BusinessObjectResult {
  object_id: string;
  source_version: string;
  source_ref: string;
  source_schema_ref: string;
  content_ref: string;
}
export interface ActionResult {
  action_id: string;
  version: string;
  status:
    | "Prepared"
    | "Dispatching"
    | "Accepted"
    | "Verified"
    | "Rejected"
    | "Unknown"
    | "NotExecuted";
  source_state: string | null;
  source_version: string | null;
  receipt_refs: string[];
  reconciliation_job_id: string | null;
}
export interface PrepareActionResult {
  action_id: string;
  decision: "Allow" | "Ask" | "Deny";
  wait_id: string | null;
}
export interface AskUserQuestionResult {
  wait_id: string;
}
export interface CreateCaseResult {
  case_id: string;
}
export interface DeliverArtifactResult {
  delivery_id: string;
  status: "Pending" | "Delivered" | "Received" | "Rejected" | "Failed";
}
export interface RequestDesktopActionResult {
  command_id: string;
}
