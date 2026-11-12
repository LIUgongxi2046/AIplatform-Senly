export type Reason = string;
export type Status = string;
export type ResultRefs = string[];
export type CaseView = {
  environment_id: string;
  organization_id: string;
  case_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  case_type: string;
  title: string;
  owner_id: string;
  status: Status;
  priority: string;
  deadline_at: string;
  authority: "SOURCE_SYSTEM" | "PLATFORM_CASE";
  source_system_id: string | null;
  external_case_id: string | null;
  business_state: {
    authority: "SOURCE_SYSTEM" | "PLATFORM_CASE" | "NOT_APPLICABLE";
    object_id: string | null;
    state: string | null;
    version: string | null;
    evidence_refs: string[];
    not_applicable_reason: string | null;
  };
  completion_rule_id: string;
  source_refs: ResultRefs;
  run_ids: string[];
};

export interface WorkItemView {
  environment_id: string;
  organization_id: string;
  work_item_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  case_id: string;
  owner_id: string;
  title: string;
  status: Status;
  required: boolean;
  result_ref: string | null;
  deadline_at: string;
}

export interface HandoffView {
  environment_id: string;
  organization_id: string;
  handoff_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  case_id: string;
  sender_id: string;
  receiver_id: string;
  receiver_role: string;
  scope_ref: string;
  deadline_at: string;
  status: Status;
  reason: Reason;
  result_refs: ResultRefs;
  received_at: string | null;
  decision_ref: string | null;
}

export interface CaseCreateInput {
  case_type: string;
  title?: string;
  owner_id?: string;
  priority?: string;
  deadline_at?: string;
  completion_rule_id: string;
  source_refs: [string, ...string[]];
  receiver_role: string;
  source_case_ref?: string | null;
}

export interface WorkItemCreateInput {
  case_id: string;
  owner_id: string;
  title: string;
  required: boolean;
  deadline_at: string;
}

export interface HandoffCreateInput {
  case_id: string;
  receiver_id: string;
  receiver_role: string;
  scope_ref: string;
  deadline_at: string;
  reason: Reason;
  result_refs: [string, ...string[]];
}

export interface AssignResourceInput {
  receiver_id: string;
  receiver_role: string;
  deadline_at: string;
  reason: Reason;
}

export interface AcceptResourceInput {
  result_refs: ResultRefs;
  reason: Reason;
}

export interface ReturnResourceInput {
  result_refs: ResultRefs;
  reason: Reason;
}

export interface CompleteResourceInput {
  result_refs: [string, ...string[]];
  reason: Reason;
}

export interface ReopenResourceInput {
  source_event_id: string;
  result_refs: ResultRefs;
  reason: Reason;
}

export interface CasePage {
  items: CaseView[];
  next_cursor: string | null;
  as_of: string;
}

export interface WorkItemPage {
  items: WorkItemView[];
  next_cursor: string | null;
  as_of: string;
}

export interface HandoffPage {
  items: HandoffView[];
  next_cursor: string | null;
  as_of: string;
}
