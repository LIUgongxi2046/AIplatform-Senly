export type KnowledgeStatus =
  | "Draft"
  | "Submitted"
  | "Approved"
  | "Indexing"
  | "Published"
  | "Rejected"
  | "Revoked"
  | "Deleted"
  | "Failed";
export type KnowledgeContentStatus =
  | "Draft"
  | "Submitted"
  | "Approved"
  | "Indexing"
  | "Published"
  | "Rejected"
  | "Revoked"
  | "Failed";
export type KnowledgeScope = "PERSONAL" | "ENTERPRISE";
export type KnowledgeProcessingState =
  | "Pending"
  | "Ready"
  | "Failed"
  | "Unknown";
export type KnowledgeIndexState =
  | "NotStarted"
  | "Building"
  | "Ready"
  | "Failed"
  | "Unknown";
export type KnowledgeReviewState =
  | "Draft"
  | "PendingReview"
  | "Approved"
  | "Rejected";
export type KnowledgeRefs = string[];
export type KnowledgeConsumers = [string, ...string[]];
export type KnowledgeReason = string;
export type KnowledgeDocumentDataView = {
  environment_id: string;
  organization_id: string;
  doc_id: string;
  doc_version: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  owner_id: string;
  definition: KnowledgeDefinition;
  checksum: string;
  acl_version: string;
  status: KnowledgeContentStatus;
  parse_state: KnowledgeProcessingState;
  parsed_content_ref: string | null;
  index_state: KnowledgeIndexState;
  index_manifest_id: string | null;
  review_state: KnowledgeReviewState;
  review_ref: string | null;
  submission_id: string | null;
  snapshot_version: string | null;
  active_doc_version: string | null;
  processing_result_ref: string | null;
  propagation_result_ref: string | null;
};
export type KnowledgeDocumentView =
  | KnowledgeDocumentDataView
  | KnowledgeDocumentDeletedView;
export type KnowledgeSubmissionDataView = {
  environment_id: string;
  organization_id: string;
  submission_id: string;
  version: string;
  doc_id: string;
  doc_version: string;
  snapshot_version: string;
  snapshot_ref: string;
  definition: KnowledgeDefinition;
  checksum: string;
  submitted_by: string;
  submitted_at: string | null;
  scope_ref: string;
  policy_ref: string;
  status: KnowledgeContentStatus;
  review_state: KnowledgeReviewState;
  review_ref: string | null;
  index_state: KnowledgeIndexState;
  index_manifest_id: string | null;
  published_doc_id: string | null;
  published_doc_version: string | null;
  processing_result_ref: string | null;
  propagation_result_ref: string | null;
};
export type KnowledgeSubmissionView =
  | KnowledgeSubmissionDataView
  | KnowledgeSubmissionDeletedView;
export type KnowledgeConsumerReceipt = {
  consumer_ref: string;
  status:
    | "Pending"
    | "Restricted"
    | "Deleted"
    | "Retained"
    | "Failed"
    | "Unknown";
  confirmed_at: string | null;
  evidence_refs: KnowledgeRefs;
  retention_decision_ref: string | null;
  error: KnowledgeError | null;
};

export interface KnowledgeError {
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
}

export interface KnowledgeDefinition {
  title: string;
  scope: KnowledgeScope;
  scope_ref: string;
  department_id: string | null;
  category: string;
  classification_ref: string;
  folder_ref: string | null;
  tags: string[];
  source_id: string;
  source_version: string;
  original_object_ref: string;
  license_ref: string;
  retention_policy_id: string;
  acl_policy_ref: string;
  valid_from: string | null;
  valid_until: string | null;
}

export interface KnowledgeDocumentDeletedView {
  environment_id: string;
  organization_id: string;
  doc_id: string;
  doc_version: string;
  version: string;
  status: "Deleted";
  tombstone_id: string;
  deleted_at: string;
  deleted_by: string;
  policy_ref: string;
  propagation_result_ref: string;
}

export interface KnowledgeSubmissionDeletedView {
  environment_id: string;
  organization_id: string;
  submission_id: string;
  snapshot_version: string;
  version: string;
  status: "Deleted";
  tombstone_id: string;
  deleted_at: string;
  deleted_by: string;
  policy_ref: string;
  propagation_result_ref: string;
}

export interface KnowledgeDocumentCreateInput {
  doc_id: string | null;
  definition: KnowledgeDefinition;
}

export interface KnowledgeDocumentPatchInput {
  definition: KnowledgeDefinition;
}

export interface KnowledgeSubmissionCreateInput {
  doc_id: string;
  doc_version: string;
  scope_ref: string;
  policy_ref: string;
  reason: KnowledgeReason;
}

export interface KnowledgeDocumentSubmitInput {
  doc_version: string;
  scope_ref: string;
  policy_ref: string;
  reason: KnowledgeReason;
}

export interface KnowledgeSubmissionSubmitInput {
  snapshot_version: string;
  scope_ref: string;
  policy_ref: string;
  reason: KnowledgeReason;
}

export interface KnowledgeReviewInput {
  submission_id: string;
  snapshot_version: string;
  scope_ref: string;
  decision: "APPROVE" | "REJECT";
  policy_ref: string;
  reason: KnowledgeReason;
  evidence_refs: [string, ...string[]];
}

export interface KnowledgePublishInput {
  submission_id: string;
  snapshot_version: string;
  scope_ref: string;
  review_ref: string;
  policy_ref: string;
  index_profile_ref: string;
  consumer_set: KnowledgeConsumers;
}

export interface KnowledgeDocumentRemovalInput {
  doc_version: string;
  scope_ref: string;
  policy_ref: string;
  reason: KnowledgeReason;
  consumer_set: KnowledgeConsumers;
}

export interface KnowledgeSubmissionRemovalInput {
  snapshot_version: string;
  scope_ref: string;
  policy_ref: string;
  reason: KnowledgeReason;
  consumer_set: KnowledgeConsumers;
}

export interface KnowledgePropagationResult {
  environment_id: string;
  organization_id: string;
  propagation_id: string;
  resource_id: string;
  resource_version: string;
  kind: "REVOCATION" | "DELETION";
  policy_ref: string;
  consumer_set: KnowledgeConsumers;
  status: "Pending" | "Complete" | "Failed" | "Unknown";
  receipts: KnowledgeConsumerReceipt[];
  result_ref: string;
  error: KnowledgeError | null;
}

export interface KnowledgeDocumentPage {
  items: KnowledgeDocumentView[];
  next_cursor: string | null;
  as_of: string;
}

export interface KnowledgeSubmissionPage {
  items: KnowledgeSubmissionView[];
  next_cursor: string | null;
  as_of: string;
}
