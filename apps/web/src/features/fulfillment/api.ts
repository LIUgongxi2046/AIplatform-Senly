import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type SubmissionState =
  | "Prepared"
  | "Submitting"
  | "Accepted"
  | "Unknown"
  | "Rejected"
  | "Failed";

export type DocumentState =
  | "PendingOutbound"
  | "Shipped"
  | "PartiallyReceived"
  | "Received"
  | "Completed"
  | "Cancelled";

export type FulfillmentStatus =
  | "Pending"
  | "Shipped"
  | "PartiallyReceived"
  | "Received"
  | "Completed"
  | "Cancelled"
  | "Differenced";

export type DifferenceKind = "Quantity" | "Quality" | "Cancel";
export type DifferenceStatus = "Pending" | "InReview" | "Resolved" | "Rejected";
export type AcceptanceDecision = "Accepted" | "Deferred";

export interface CheckView {
  name: string;
  detail: string;
  passed: boolean;
}

export interface SourceDocumentView {
  document_id: string;
  document_number: string;
  source_system: string;
  source_event_id: string;
  source_version: string;
  state: DocumentState;
  state_label: string;
  quantity: string;
  unit: string;
  issued_at: string;
}

export interface ReceiptCheckView {
  name: string;
  passed: boolean;
  detail: string;
}

export interface ReceiptEvidenceView {
  evidence_id: string;
  request_id: string;
  document_id: string | null;
  source_event_id: string;
  request_number: string;
  input_summary: string;
  output_summary: string;
  result_at: string;
  checks: ReceiptCheckView[];
  passed_count: number;
  total_count: number;
  integrity_state: string;
  integrity_label: string;
  evidence_ref: string;
}

export interface SubmissionView {
  environment_id: string;
  organization_id: string;
  request_id: string | null;
  request_number: string;
  version: string;
  created_at: string | null;
  created_by: string | null;
  updated_at: string | null;
  state: SubmissionState;
  state_label: string;
  case_id: string;
  case_number: string;
  approval_id: string;
  approval_number: string;
  approval_status: string;
  approval_status_label: string;
  approval_parameter_digest: string;
  approval_valid_until: string;
  approval_decided_at: string;
  approver_id: string;
  approver_name: string;
  sku: string;
  product_name: string;
  store_id: string;
  store_name: string;
  quantity: string;
  unit: string;
  unit_price: string;
  amount: string;
  current_stock: string;
  current_stock_unit: string;
  stock_source_version: string;
  idempotency_key: string;
  parameter_digest: string;
  attempt_count: number;
  run_ref: string | null;
  submitted_at: string | null;
  last_error_code: string | null;
  last_error_message: string | null;
  checks: CheckView[];
  can_submit: boolean;
  duplicate: boolean;
  document: SourceDocumentView | null;
  latest_receipt: ReceiptEvidenceView | null;
}

export interface ExecutionEventView {
  event_id: string;
  sequence: string;
  kind: string;
  title: string;
  detail: string;
  state_label: string;
  occurred_at: string;
  actor_id: string;
  source_event_id: string | null;
  source_version: string | null;
  applied: boolean;
  evidence_ref: string | null;
}

export interface ExecutionRecordView {
  request: SubmissionView;
  events: ExecutionEventView[];
  receipt: ReceiptEvidenceView | null;
}

export interface DifferenceView {
  difference_id: string;
  difference_number: string;
  kind: DifferenceKind;
  kind_label: string;
  quantity: string;
  unit: string;
  reason: string;
  status: DifferenceStatus;
  status_label: string;
  responsible_id: string;
  responsible_name: string;
  created_at: string;
  resolved_at: string | null;
  source_flow: string;
}

export interface FulfillmentEventView {
  event_id: string;
  source_event_id: string;
  source_version: string;
  kind: string;
  kind_label: string;
  shipped_quantity: string | null;
  received_quantity: string | null;
  occurred_at: string;
  detail: string;
  applied: boolean;
  ignore_reason: string | null;
}

export interface FulfillmentView {
  environment_id: string;
  organization_id: string;
  fulfillment_id: string;
  version: string;
  fulfillment_number: string;
  request_id: string | null;
  document_id: string | null;
  document_number: string;
  case_id: string | null;
  case_number: string | null;
  sku: string;
  product_name: string;
  store_id: string;
  store_name: string;
  warehouse: string;
  unit: string;
  ordered_quantity: string;
  shipped_quantity: string;
  received_quantity: string;
  status: FulfillmentStatus;
  status_label: string;
  quality_state: string;
  quality_label: string;
  quality_note: string | null;
  expected_arrival: string | null;
  source_version: string;
  source_system: string;
  responsible_id: string;
  responsible_name: string;
  cancel_requested: boolean;
  open_difference_count: number;
  created_at: string;
  updated_at: string;
  last_event_at: string;
  differences: DifferenceView[];
  events: FulfillmentEventView[];
  can_receive: boolean;
  can_apply_difference: boolean;
}

export interface FulfillmentPage {
  items: FulfillmentView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface PartialCompletionPage {
  items: FulfillmentView[];
  pending_items: string[];
  as_of: string;
}

export interface RecoveryRecordView {
  record_id: string;
  subject_type: string;
  subject_id: string;
  reason: string;
  result: string;
  actor_id: string;
  actor_name: string;
  created_at: string;
}

export interface DuplicateCheckView {
  request: SubmissionView;
  documents: SourceDocumentView[];
  events: ExecutionEventView[];
  same_key_count: number;
  write_attempts: number;
  duplicate: boolean;
  records: RecoveryRecordView[];
}

export interface BusinessObjectPage {
  items: SubmissionView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface AcceptanceRecordView {
  acceptance_id: string;
  run_ref: string;
  request_id: string | null;
  decision: AcceptanceDecision;
  decision_label: string;
  reason: string;
  evidence: string[];
  confirmed_by: string;
  confirmed_name: string;
  created_at: string;
}

export interface BusinessAcceptanceView {
  run_ref: string;
  execution_state: string | null;
  execution_label: string;
  business_state: string | null;
  business_label: string;
  metering_state: string | null;
  metering_label: string;
  audit_state: string | null;
  audit_label: string;
  not_available_reason: string | null;
  request: SubmissionView | null;
  acceptance: AcceptanceRecordView | null;
  evidence_refs: string[];
  can_confirm: boolean;
}

export interface SubmissionCreateInput {
  case_number: string;
  approval_id: string;
  approval_parameter_digest: string;
  reason: string;
  verified: boolean;
  run_ref?: string | null;
}

export interface FulfillmentCreateInput {
  document_number: string;
  warehouse: string;
  ordered_quantity: string;
  expected_arrival?: string | null;
  responsible_id: string;
  responsible_name: string;
  source_system: string;
}

export interface ReceiptCreateInput {
  received_quantity: string;
  reason: string;
  verified: boolean;
  quality_state?: string | null;
  quality_note?: string | null;
  expected_version: string;
}

export interface DifferenceCreateInput {
  kind: DifferenceKind;
  quantity: string;
  unit: string;
  reason: string;
  verified: boolean;
  expected_version: string;
}

export interface SourceEventInput {
  source_event_id: string;
  source_version: number;
  kind: "shipped" | "received" | "completed" | "cancelled";
  shipped_quantity?: string | null;
  received_quantity?: string | null;
  occurred_at: string;
  detail: string;
  source_system: string;
  quality_state?: string | null;
  quality_note?: string | null;
  payload?: Record<string, unknown>;
}

export interface AcceptanceCreateInput {
  run_ref: string;
  request_id: string;
  decision: AcceptanceDecision;
  reason: string;
  verified: boolean;
}

export interface RecoveryRecordInput {
  reason: string;
  verified: boolean;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): boolean {
  return typeof value === "string";
}

function nullableText(value: unknown): boolean {
  return value === null || typeof value === "string";
}

function list(value: unknown, check: (item: unknown) => boolean): boolean {
  return Array.isArray(value) && value.every(check);
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

function search(input: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) {
    if (value === undefined || value === "") continue;
    query.set(key, String(value));
  }
  return query.toString();
}

const checkView = (value: unknown): boolean =>
  isRecord(value) && text(value.name) && text(value.detail) && typeof value.passed === "boolean";

const receiptEvidenceView = validated<ReceiptEvidenceView>(
  (value) =>
    isRecord(value) &&
    text(value.evidence_id) &&
    text(value.request_id) &&
    nullableText(value.document_id) &&
    text(value.source_event_id) &&
    text(value.request_number) &&
    text(value.input_summary) &&
    text(value.output_summary) &&
    text(value.result_at) &&
    list(value.checks, checkView) &&
    typeof value.passed_count === "number" &&
    typeof value.total_count === "number" &&
    text(value.integrity_state) &&
    text(value.integrity_label) &&
    text(value.evidence_ref),
);

const sourceDocumentView = validated<SourceDocumentView>(
  (value) =>
    isRecord(value) &&
    text(value.document_id) &&
    text(value.document_number) &&
    text(value.source_system) &&
    text(value.source_event_id) &&
    text(value.source_version) &&
    text(value.state) &&
    text(value.state_label) &&
    text(value.quantity) &&
    text(value.unit) &&
    text(value.issued_at),
);

const submissionView = validated<SubmissionView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    nullableText(value.request_id) &&
    text(value.request_number) &&
    text(value.version) &&
    text(value.state) &&
    text(value.state_label) &&
    text(value.case_id) &&
    text(value.case_number) &&
    text(value.approval_id) &&
    text(value.approval_number) &&
    text(value.approval_status) &&
    text(value.approval_status_label) &&
    text(value.approval_parameter_digest) &&
    text(value.approval_valid_until) &&
    text(value.approval_decided_at) &&
    text(value.approver_id) &&
    text(value.approver_name) &&
    text(value.sku) &&
    text(value.product_name) &&
    text(value.store_id) &&
    text(value.store_name) &&
    text(value.quantity) &&
    text(value.unit) &&
    text(value.unit_price) &&
    text(value.amount) &&
    text(value.current_stock) &&
    text(value.current_stock_unit) &&
    text(value.stock_source_version) &&
    text(value.idempotency_key) &&
    text(value.parameter_digest) &&
    typeof value.attempt_count === "number" &&
    nullableText(value.run_ref) &&
    nullableText(value.submitted_at) &&
    nullableText(value.last_error_code) &&
    nullableText(value.last_error_message) &&
    list(value.checks, checkView) &&
    typeof value.can_submit === "boolean" &&
    typeof value.duplicate === "boolean" &&
    (value.document === null || sourceDocumentView(value.document)) &&
    (value.latest_receipt === null || receiptEvidenceView(value.latest_receipt)),
);

const executionEventView = validated<ExecutionEventView>(
  (value) =>
    isRecord(value) &&
    text(value.event_id) &&
    text(value.sequence) &&
    text(value.kind) &&
    text(value.title) &&
    text(value.detail) &&
    text(value.state_label) &&
    text(value.occurred_at) &&
    text(value.actor_id) &&
    nullableText(value.source_event_id) &&
    nullableText(value.source_version) &&
    typeof value.applied === "boolean" &&
    nullableText(value.evidence_ref),
);

const executionRecordView = validated<ExecutionRecordView>(
  (value) =>
    isRecord(value) &&
    submissionView(value.request) &&
    list(value.events, (item) => executionEventView(item)) &&
    (value.receipt === null || receiptEvidenceView(value.receipt)),
);

const differenceView = validated<DifferenceView>(
  (value) =>
    isRecord(value) &&
    text(value.difference_id) &&
    text(value.difference_number) &&
    text(value.kind) &&
    text(value.kind_label) &&
    text(value.quantity) &&
    text(value.unit) &&
    text(value.reason) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.responsible_id) &&
    text(value.responsible_name) &&
    text(value.created_at) &&
    nullableText(value.resolved_at) &&
    text(value.source_flow),
);

const fulfillmentEventView = validated<FulfillmentEventView>(
  (value) =>
    isRecord(value) &&
    text(value.event_id) &&
    text(value.source_event_id) &&
    text(value.source_version) &&
    text(value.kind) &&
    text(value.kind_label) &&
    nullableText(value.shipped_quantity) &&
    nullableText(value.received_quantity) &&
    text(value.occurred_at) &&
    text(value.detail) &&
    typeof value.applied === "boolean" &&
    nullableText(value.ignore_reason),
);

const fulfillmentView = validated<FulfillmentView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.fulfillment_id) &&
    text(value.version) &&
    text(value.fulfillment_number) &&
    nullableText(value.request_id) &&
    nullableText(value.document_id) &&
    text(value.document_number) &&
    nullableText(value.case_id) &&
    nullableText(value.case_number) &&
    text(value.sku) &&
    text(value.product_name) &&
    text(value.store_id) &&
    text(value.store_name) &&
    text(value.warehouse) &&
    text(value.unit) &&
    text(value.ordered_quantity) &&
    text(value.shipped_quantity) &&
    text(value.received_quantity) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.quality_state) &&
    text(value.quality_label) &&
    nullableText(value.quality_note) &&
    nullableText(value.expected_arrival) &&
    text(value.source_version) &&
    text(value.source_system) &&
    text(value.responsible_id) &&
    text(value.responsible_name) &&
    typeof value.cancel_requested === "boolean" &&
    typeof value.open_difference_count === "number" &&
    text(value.created_at) &&
    text(value.updated_at) &&
    text(value.last_event_at) &&
    list(value.differences, (item) => differenceView(item)) &&
    list(value.events, (item) => fulfillmentEventView(item)) &&
    typeof value.can_receive === "boolean" &&
    typeof value.can_apply_difference === "boolean",
);

const fulfillmentPage = validated<FulfillmentPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => fulfillmentView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const partialCompletionPage = validated<PartialCompletionPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => fulfillmentView(item)) &&
    list(value.pending_items, text) &&
    text(value.as_of),
);

const recoveryRecordView = validated<RecoveryRecordView>(
  (value) =>
    isRecord(value) &&
    text(value.record_id) &&
    text(value.subject_type) &&
    text(value.subject_id) &&
    text(value.reason) &&
    text(value.result) &&
    text(value.actor_id) &&
    text(value.actor_name) &&
    text(value.created_at),
);

const duplicateCheckView = validated<DuplicateCheckView>(
  (value) =>
    isRecord(value) &&
    submissionView(value.request) &&
    list(value.documents, (item) => sourceDocumentView(item)) &&
    list(value.events, (item) => executionEventView(item)) &&
    typeof value.same_key_count === "number" &&
    typeof value.write_attempts === "number" &&
    typeof value.duplicate === "boolean" &&
    list(value.records, (item) => recoveryRecordView(item)),
);

const businessObjectPage = validated<BusinessObjectPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => submissionView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const acceptanceRecordView = validated<AcceptanceRecordView>(
  (value) =>
    isRecord(value) &&
    text(value.acceptance_id) &&
    text(value.run_ref) &&
    nullableText(value.request_id) &&
    text(value.decision) &&
    text(value.decision_label) &&
    text(value.reason) &&
    list(value.evidence, text) &&
    text(value.confirmed_by) &&
    text(value.confirmed_name) &&
    text(value.created_at),
);

const businessAcceptanceView = validated<BusinessAcceptanceView>(
  (value) =>
    isRecord(value) &&
    text(value.run_ref) &&
    nullableText(value.execution_state) &&
    text(value.execution_label) &&
    nullableText(value.business_state) &&
    text(value.business_label) &&
    nullableText(value.metering_state) &&
    text(value.metering_label) &&
    nullableText(value.audit_state) &&
    text(value.audit_label) &&
    nullableText(value.not_available_reason) &&
    (value.request === null || submissionView(value.request)) &&
    (value.acceptance === null || acceptanceRecordView(value.acceptance)) &&
    list(value.evidence_refs, text) &&
    typeof value.can_confirm === "boolean",
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function preflightSubmission(
  api: ApiClient,
  caseNumber: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.read(
    `/api/v1/fulfillment/submissions?${search({ case_number: caseNumber })}`,
    submissionView,
    signal,
  );
}

export function getSubmission(
  api: ApiClient,
  requestId: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.read(
    `/api/v1/fulfillment/submissions/${encodeURIComponent(requestId)}`,
    submissionView,
    signal,
  );
}

export function submitDocument(
  api: ApiClient,
  body: SubmissionCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.write("/api/v1/fulfillment/submissions", body, key, submissionView, signal);
}

export function queryDocument(
  api: ApiClient,
  requestId: string,
  body: { reason: string },
  key: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.write(
    `/api/v1/fulfillment/submissions/${encodeURIComponent(requestId)}/query`,
    body,
    key,
    submissionView,
    signal,
  );
}

export function getExecution(
  api: ApiClient,
  requestId: string,
  signal: AbortSignal,
): Promise<ExecutionRecordView> {
  return api.read(
    `/api/v1/fulfillment/submissions/${encodeURIComponent(requestId)}/execution`,
    executionRecordView,
    signal,
  );
}

export function getEvidence(
  api: ApiClient,
  requestId: string,
  signal: AbortSignal,
): Promise<ReceiptEvidenceView> {
  return api.read(
    `/api/v1/fulfillment/submissions/${encodeURIComponent(requestId)}/evidence`,
    receiptEvidenceView,
    signal,
  );
}

export function listBusinessObjects(
  api: ApiClient,
  input: { status?: string | undefined; query?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<BusinessObjectPage> {
  return api.read(
    `/api/v1/fulfillment/business-objects?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    businessObjectPage,
    signal,
  );
}

export function getDuplicateCheck(
  api: ApiClient,
  requestId: string,
  signal: AbortSignal,
): Promise<DuplicateCheckView> {
  return api.read(
    `/api/v1/fulfillment/duplicate-checks/${encodeURIComponent(requestId)}`,
    duplicateCheckView,
    signal,
  );
}

export function recordDuplicateCheck(
  api: ApiClient,
  requestId: string,
  body: RecoveryRecordInput,
  key: string,
  signal: AbortSignal,
): Promise<DuplicateCheckView> {
  return api.write(
    `/api/v1/fulfillment/duplicate-checks/${encodeURIComponent(requestId)}/records`,
    body,
    key,
    duplicateCheckView,
    signal,
  );
}

export function getBusinessAcceptance(
  api: ApiClient,
  runRef: string,
  signal: AbortSignal,
): Promise<BusinessAcceptanceView> {
  return api.read(
    `/api/v1/fulfillment/business-acceptances?${search({ run_ref: runRef })}`,
    businessAcceptanceView,
    signal,
  );
}

export function confirmBusinessAcceptance(
  api: ApiClient,
  body: AcceptanceCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<BusinessAcceptanceView> {
  return api.write(
    "/api/v1/fulfillment/business-acceptances",
    body,
    key,
    businessAcceptanceView,
    signal,
  );
}

export function listFulfillments(
  api: ApiClient,
  input: { status?: string | undefined; query?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<FulfillmentPage> {
  return api.read(
    `/api/v1/fulfillment/fulfillments?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    fulfillmentPage,
    signal,
  );
}

export function getFulfillment(
  api: ApiClient,
  fulfillmentId: string,
  signal: AbortSignal,
): Promise<FulfillmentView> {
  return api.read(
    `/api/v1/fulfillment/fulfillments/${encodeURIComponent(fulfillmentId)}`,
    fulfillmentView,
    signal,
  );
}

export function registerFulfillment(
  api: ApiClient,
  body: FulfillmentCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<FulfillmentView> {
  return api.write(
    "/api/v1/fulfillment/fulfillments",
    body,
    key,
    fulfillmentView,
    signal,
  );
}

export function ingestFulfillmentEvent(
  api: ApiClient,
  fulfillmentId: string,
  body: SourceEventInput,
  key: string,
  signal: AbortSignal,
): Promise<FulfillmentView> {
  return api.write(
    `/api/v1/fulfillment/fulfillments/${encodeURIComponent(fulfillmentId)}/events`,
    body,
    key,
    fulfillmentView,
    signal,
  );
}

export function registerReceipt(
  api: ApiClient,
  fulfillmentId: string,
  body: ReceiptCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<FulfillmentView> {
  return api.write(
    `/api/v1/fulfillment/fulfillments/${encodeURIComponent(fulfillmentId)}/receipts`,
    body,
    key,
    fulfillmentView,
    signal,
  );
}

export function createDifference(
  api: ApiClient,
  fulfillmentId: string,
  body: DifferenceCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<FulfillmentView> {
  return api.write(
    `/api/v1/fulfillment/fulfillments/${encodeURIComponent(fulfillmentId)}/differences`,
    body,
    key,
    fulfillmentView,
    signal,
  );
}

export function listPartialCompletions(
  api: ApiClient,
  input: { status?: string | undefined; query?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<PartialCompletionPage> {
  return api.read(
    `/api/v1/fulfillment/partial-completions?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    partialCompletionPage,
    signal,
  );
}

export function recordPartialCompletion(
  api: ApiClient,
  fulfillmentId: string,
  body: RecoveryRecordInput,
  key: string,
  signal: AbortSignal,
): Promise<PartialCompletionPage> {
  return api.write(
    `/api/v1/fulfillment/partial-completions/${encodeURIComponent(fulfillmentId)}/records`,
    body,
    key,
    partialCompletionPage,
    signal,
  );
}
