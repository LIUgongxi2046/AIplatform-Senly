import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type MessageRole = "User" | "Assistant";
export type MessageStatus = "Completed" | "NoEvidence" | "Interrupted";
export type RetrievalStatus =
  | "Waiting"
  | "Completed"
  | "NoEvidence"
  | "AccessDenied"
  | "Conflict"
  | "Cancelled"
  | "Failed";
export type FeedbackDecision = "Adopted" | "NotAdopted";
export type FeedbackStatus = "Open" | "Closed";
export type HandoffStatus =
  | "AwaitingReceipt"
  | "Accepted"
  | "Returned"
  | "Completed"
  | "Cancelled";
export type SearchHitKind = "Knowledge" | "Thread" | "Retrieval" | "Handoff";

export interface Citation {
  reference_id: string;
  doc_id: string;
  doc_version: string;
  chunk_id: string;
  title: string;
  section_path: string[];
  locator: Record<string, string | number>;
  excerpt: string;
  source_ref: string;
  score: number;
  locator_label: string;
}

export interface ConversationMessage {
  environment_id: string;
  organization_id: string;
  thread_id: string;
  message_id: string;
  ordinal: number;
  role: MessageRole;
  text: string;
  status: MessageStatus;
  retrieval_id: string | null;
  citations: Citation[];
  verified: boolean;
  created_at: string;
  version: string;
}

export interface ConversationThread {
  environment_id: string;
  organization_id: string;
  thread_id: string;
  principal_id: string;
  title: string;
  capability: string;
  application_version: string;
  status: "Active" | "Archived";
  message_count: number;
  current_retrieval_id: string | null;
  created_at: string;
  updated_at: string;
  version: string;
}

export interface ThreadPage {
  items: ConversationThread[];
  next_cursor: string | null;
  as_of: string;
}

export interface ThreadDetail {
  thread: ConversationThread;
  messages: ConversationMessage[];
}

export interface RetrievalStep {
  name: string;
  status: "completed" | "waiting" | "failed";
  detail: string;
  at: string;
  metadata?: Record<string, string | number | null> | null;
}

export interface ConversationModelUsage {
  run_id: string;
  call_id: string;
  model_version: string;
  provider_request_id: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
}

export interface RetrievalResult {
  reference_id: string;
  doc_id: string;
  doc_version: string;
  chunk_id: string;
  title: string;
  excerpt: string;
  section_path: string[];
  locator: Record<string, string | number>;
  locator_label: string;
  score: number;
}

export interface Retrieval {
  environment_id: string;
  organization_id: string;
  retrieval_id: string;
  thread_id: string | null;
  principal_id: string;
  question: string;
  status: RetrievalStatus;
  answer: string | null;
  evidence_sufficient: boolean;
  top_k: number;
  document_id: string | null;
  requested_version: string | null;
  profile_version: string;
  citations: Citation[];
  results: RetrievalResult[];
  steps: RetrievalStep[];
  usage?: ConversationModelUsage | null;
  created_at: string;
  completed_at: string | null;
  version: string;
}

export interface RetrievalPage {
  items: Retrieval[];
  next_cursor: string | null;
  as_of: string;
}

export interface TurnResult {
  thread: ConversationThread;
  user_message: ConversationMessage;
  assistant_message: ConversationMessage;
  retrieval: Retrieval;
}

export interface Reference {
  environment_id: string;
  organization_id: string;
  reference_id: string;
  doc_id: string;
  doc_version: string;
  version: string;
  title: string;
  category: string;
  source_name: string;
  source_version: string;
  source_locator: string;
  section_path: string[];
  locator: Record<string, string | number>;
  locator_label: string;
  excerpt: string;
  body: string;
  acl_version: string;
  retrieved_at: string;
  effective_from: string | null;
  effective_until: string | null;
  download_available: boolean;
  status: "Valid";
}

export interface KnowledgeSource {
  doc_id: string;
  title: string;
  category: string;
  department_label: string;
  published_version: string;
  source_name: string;
  source_version: string;
  effective_from: string | null;
  effective_until: string | null;
}

export interface SourcePage {
  items: KnowledgeSource[];
  as_of: string;
}

export interface Feedback {
  environment_id: string;
  organization_id: string;
  feedback_id: string;
  retrieval_id: string;
  message_id: string;
  principal_id: string;
  decision: FeedbackDecision;
  status: FeedbackStatus;
  reason: string | null;
  created_at: string;
  closed_at: string | null;
  closed_by: string | null;
  close_reason: string | null;
  version: string;
}

export interface HandoffRecipient {
  principal_id: string;
  display_name: string;
  position_id: string | null;
  membership_id: string;
}

export interface HandoffRecipientPage {
  items: HandoffRecipient[];
  as_of: string;
}

export interface Handoff {
  environment_id: string;
  organization_id: string;
  handoff_id: string;
  thread_id: string;
  retrieval_id: string;
  sender_id: string;
  receiver_id: string;
  receiver_name: string;
  receiver_role: string;
  reason: string;
  deadline_at: string;
  status: HandoffStatus;
  accepted_at: string | null;
  returned_at: string | null;
  decision_reason: string | null;
  created_at: string;
  updated_at: string;
  version: string;
}

export interface HandoffPage {
  items: Handoff[];
  next_cursor: string | null;
  as_of: string;
}

export interface SearchHit {
  kind: SearchHitKind;
  object_id: string;
  title: string;
  detail: string;
  href: string;
}

export interface SearchPage {
  query: string;
  items: SearchHit[];
  as_of: string;
}

export interface ConversationSummary {
  threads: number;
  messages: number;
  retrievals: number;
  handoffs: number;
  feedback: number;
  as_of: string;
}

export interface CreateThreadInput {
  title: string;
  capability: string;
  application_version: string;
}

export interface TurnInput {
  question: string;
  capability: string;
  top_k: number;
  document_id: string | null;
  doc_version: string | null;
  expected_thread_version: string | null;
}

export interface RetrievalInput {
  query: string;
  top_k: number;
  document_id: string | null;
  doc_version: string | null;
}

export interface FeedbackInput {
  message_id: string;
  decision: FeedbackDecision;
  reason: string | null;
}

export interface HandoffInput {
  retrieval_id: string;
  receiver_id: string;
  receiver_role: string;
  deadline_at: string;
  reason: string;
}

export interface HandoffDecisionInput {
  expected_version: string;
  reason: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isCitation(value: unknown): value is Citation {
  return (
    isRecord(value) &&
    typeof value.reference_id === "string" &&
    typeof value.doc_id === "string" &&
    typeof value.doc_version === "string" &&
    typeof value.chunk_id === "string" &&
    typeof value.title === "string" &&
    isStringArray(value.section_path) &&
    isRecord(value.locator) &&
    typeof value.excerpt === "string" &&
    typeof value.source_ref === "string" &&
    typeof value.score === "number" &&
    typeof value.locator_label === "string"
  );
}

function isMessage(value: unknown): value is ConversationMessage {
  return (
    isRecord(value) &&
    typeof value.environment_id === "string" &&
    typeof value.organization_id === "string" &&
    typeof value.thread_id === "string" &&
    typeof value.message_id === "string" &&
    typeof value.ordinal === "number" &&
    ["User", "Assistant"].includes(String(value.role)) &&
    typeof value.text === "string" &&
    ["Completed", "NoEvidence", "Interrupted"].includes(String(value.status)) &&
    Array.isArray(value.citations) &&
    value.citations.every(isCitation) &&
    typeof value.verified === "boolean" &&
    typeof value.created_at === "string" &&
    typeof value.version === "string"
  );
}

function isThread(value: unknown): value is ConversationThread {
  return (
    isRecord(value) &&
    typeof value.environment_id === "string" &&
    typeof value.organization_id === "string" &&
    typeof value.thread_id === "string" &&
    typeof value.principal_id === "string" &&
    typeof value.title === "string" &&
    typeof value.capability === "string" &&
    typeof value.application_version === "string" &&
    ["Active", "Archived"].includes(String(value.status)) &&
    typeof value.message_count === "number" &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string" &&
    typeof value.version === "string"
  );
}

function isStep(value: unknown): value is RetrievalStep {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    ["completed", "waiting", "failed"].includes(String(value.status)) &&
    typeof value.detail === "string" &&
    typeof value.at === "string"
  );
}

function isResult(value: unknown): value is RetrievalResult {
  return (
    isRecord(value) &&
    typeof value.reference_id === "string" &&
    typeof value.doc_id === "string" &&
    typeof value.doc_version === "string" &&
    typeof value.chunk_id === "string" &&
    typeof value.title === "string" &&
    typeof value.excerpt === "string" &&
    isStringArray(value.section_path) &&
    isRecord(value.locator) &&
    typeof value.locator_label === "string" &&
    typeof value.score === "number"
  );
}

function isRetrieval(value: unknown): value is Retrieval {
  return (
    isRecord(value) &&
    typeof value.environment_id === "string" &&
    typeof value.organization_id === "string" &&
    typeof value.retrieval_id === "string" &&
    typeof value.principal_id === "string" &&
    typeof value.question === "string" &&
    typeof value.status === "string" &&
    typeof value.evidence_sufficient === "boolean" &&
    typeof value.top_k === "number" &&
    typeof value.profile_version === "string" &&
    Array.isArray(value.citations) &&
    value.citations.every(isCitation) &&
    Array.isArray(value.results) &&
    value.results.every(isResult) &&
    Array.isArray(value.steps) &&
    value.steps.every(isStep) &&
    typeof value.created_at === "string" &&
    typeof value.version === "string"
  );
}

function isHandoff(value: unknown): value is Handoff {
  return (
    isRecord(value) &&
    typeof value.environment_id === "string" &&
    typeof value.organization_id === "string" &&
    typeof value.handoff_id === "string" &&
    typeof value.thread_id === "string" &&
    typeof value.retrieval_id === "string" &&
    typeof value.sender_id === "string" &&
    typeof value.receiver_id === "string" &&
    typeof value.receiver_name === "string" &&
    typeof value.receiver_role === "string" &&
    typeof value.reason === "string" &&
    typeof value.deadline_at === "string" &&
    typeof value.status === "string" &&
    typeof value.created_at === "string" &&
    typeof value.updated_at === "string" &&
    typeof value.version === "string"
  );
}

function shape<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as ValidateFunction<T>;
}

const threadPageValidator = shape<ThreadPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(isThread) &&
    typeof value.as_of === "string",
);
const threadValidator = shape<ConversationThread>(isThread);
const threadDetailValidator = shape<ThreadDetail>(
  (value) =>
    isRecord(value) &&
    isThread(value.thread) &&
    Array.isArray(value.messages) &&
    value.messages.every(isMessage),
);
const turnValidator = shape<TurnResult>(
  (value) =>
    isRecord(value) &&
    isThread(value.thread) &&
    isMessage(value.user_message) &&
    isMessage(value.assistant_message) &&
    isRetrieval(value.retrieval),
);
const retrievalValidator = shape<Retrieval>(isRetrieval);
const retrievalPageValidator = shape<RetrievalPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(isRetrieval) &&
    typeof value.as_of === "string",
);
const referenceValidator = shape<Reference>(
  (value) =>
    isRecord(value) &&
    typeof value.reference_id === "string" &&
    typeof value.doc_id === "string" &&
    typeof value.doc_version === "string" &&
    typeof value.title === "string" &&
    typeof value.body === "string" &&
    typeof value.locator_label === "string" &&
    typeof value.retrieved_at === "string" &&
    typeof value.download_available === "boolean" &&
    value.status === "Valid",
);
const sourcePageValidator = shape<SourcePage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(
      (item) =>
        isRecord(item) &&
        typeof item.doc_id === "string" &&
        typeof item.title === "string" &&
        typeof item.published_version === "string",
    ) &&
    typeof value.as_of === "string",
);
const feedbackValidator = shape<Feedback>(
  (value) =>
    isRecord(value) &&
    typeof value.feedback_id === "string" &&
    typeof value.message_id === "string" &&
    typeof value.decision === "string" &&
    typeof value.status === "string" &&
    typeof value.version === "string",
);
const recipientPageValidator = shape<HandoffRecipientPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(
      (item) =>
        isRecord(item) &&
        typeof item.principal_id === "string" &&
        typeof item.display_name === "string",
    ) &&
    typeof value.as_of === "string",
);
const handoffValidator = shape<Handoff>(isHandoff);
const handoffPageValidator = shape<HandoffPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(isHandoff) &&
    typeof value.as_of === "string",
);
const searchPageValidator = shape<SearchPage>(
  (value) =>
    isRecord(value) &&
    typeof value.query === "string" &&
    Array.isArray(value.items) &&
    value.items.every(
      (item) =>
        isRecord(item) &&
        typeof item.kind === "string" &&
        typeof item.object_id === "string" &&
        typeof item.title === "string" &&
        typeof item.href === "string",
    ) &&
    typeof value.as_of === "string",
);
const summaryValidator = shape<ConversationSummary>(
  (value) =>
    isRecord(value) &&
    typeof value.threads === "number" &&
    typeof value.messages === "number" &&
    typeof value.retrievals === "number" &&
    typeof value.handoffs === "number" &&
    typeof value.feedback === "number",
);

export function idempotencyKey(): string {
  return crypto.randomUUID();
}

function queryString(values: Record<string, string | null | undefined>): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(values)) {
    if (value !== null && value !== undefined && value.length > 0)
      query.set(name, value);
  }
  const result = query.toString();
  return result.length > 0 ? `?${result}` : "";
}

export function listThreads(
  api: ApiClient,
  signal: AbortSignal,
  options: { query?: string; cursor?: string | null; limit?: number } = {},
) {
  return api.read(
    `/api/v1/conversation/threads${queryString({
      query: options.query,
      cursor: options.cursor,
      limit: String(options.limit ?? 8),
    })}`,
    threadPageValidator,
    signal,
  );
}

export function createThread(
  api: ApiClient,
  body: CreateThreadInput,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/conversation/threads",
    body,
    idempotencyKey(),
    threadValidator,
    signal,
  );
}

export function getThread(
  api: ApiClient,
  threadId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/conversation/threads/${encodeURIComponent(threadId)}`,
    threadDetailValidator,
    signal,
  );
}

export function createTurn(
  api: ApiClient,
  threadId: string,
  body: TurnInput,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/conversation/threads/${encodeURIComponent(threadId)}/turns`,
    body,
    idempotencyKey(),
    turnValidator,
    signal,
  );
}

export function createFirstTurn(api: ApiClient, body: TurnInput, key: string, signal: AbortSignal) {
  return api.write("/api/v1/conversation/threads/first-turn", body, key, turnValidator, signal);
}

export function runRetrieval(
  api: ApiClient,
  body: RetrievalInput,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/conversation/retrievals",
    body,
    idempotencyKey(),
    retrievalValidator,
    signal,
  );
}

export function listRetrievals(
  api: ApiClient,
  signal: AbortSignal,
  options: {
    thread_id?: string | null;
    document_id?: string | null;
    cursor?: string | null;
    limit?: number;
  } = {},
) {
  return api.read(
    `/api/v1/conversation/retrievals${queryString({
      thread_id: options.thread_id,
      document_id: options.document_id,
      cursor: options.cursor,
      limit: String(options.limit ?? 20),
    })}`,
    retrievalPageValidator,
    signal,
  );
}

export function getRetrieval(
  api: ApiClient,
  retrievalId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/conversation/retrievals/${encodeURIComponent(retrievalId)}`,
    retrievalValidator,
    signal,
  );
}

export function cancelRetrieval(
  api: ApiClient,
  retrievalId: string,
  reason: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/conversation/retrievals/${encodeURIComponent(retrievalId)}/cancel`,
    { reason },
    idempotencyKey(),
    retrievalValidator,
    signal,
  );
}

export function readReference(
  api: ApiClient,
  referenceId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/conversation/references/${encodeURIComponent(referenceId)}`,
    referenceValidator,
    signal,
  );
}

export function downloadReferenceUrl(referenceId: string): string {
  return `/api/v1/conversation/references/${encodeURIComponent(referenceId)}/download`;
}

export function submitFeedback(
  api: ApiClient,
  body: FeedbackInput,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/conversation/feedback",
    body,
    idempotencyKey(),
    feedbackValidator,
    signal,
  );
}

export function listSources(api: ApiClient, signal: AbortSignal) {
  return api.read(
    "/api/v1/conversation/sources",
    sourcePageValidator,
    signal,
  );
}

export function listHandoffRecipients(api: ApiClient, signal: AbortSignal) {
  return api.read(
    "/api/v1/conversation/handoff-recipients",
    recipientPageValidator,
    signal,
  );
}

export function listHandoffs(
  api: ApiClient,
  signal: AbortSignal,
  options: {
    view?: "recipient" | "sender";
    status?: string | null;
    cursor?: string | null;
    limit?: number;
  } = {},
) {
  return api.read(
    `/api/v1/conversation/handoffs${queryString({
      view: options.view ?? "recipient",
      status: options.status,
      cursor: options.cursor,
      limit: String(options.limit ?? 20),
    })}`,
    handoffPageValidator,
    signal,
  );
}

export function getHandoff(
  api: ApiClient,
  handoffId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/conversation/handoffs/${encodeURIComponent(handoffId)}`,
    handoffValidator,
    signal,
  );
}

export function createHandoff(
  api: ApiClient,
  body: HandoffInput,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/conversation/handoffs",
    body,
    idempotencyKey(),
    handoffValidator,
    signal,
  );
}

export function acceptHandoff(
  api: ApiClient,
  handoffId: string,
  body: HandoffDecisionInput,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/conversation/handoffs/${encodeURIComponent(handoffId)}/accept`,
    body,
    idempotencyKey(),
    handoffValidator,
    signal,
  );
}

export function returnHandoff(
  api: ApiClient,
  handoffId: string,
  body: HandoffDecisionInput,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/conversation/handoffs/${encodeURIComponent(handoffId)}/return`,
    body,
    idempotencyKey(),
    handoffValidator,
    signal,
  );
}

export function completeHandoff(
  api: ApiClient,
  handoffId: string,
  body: HandoffDecisionInput,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/conversation/handoffs/${encodeURIComponent(handoffId)}/complete`,
    body,
    idempotencyKey(),
    handoffValidator,
    signal,
  );
}

export function searchConversation(
  api: ApiClient,
  query: string,
  signal: AbortSignal,
  limit = 20,
) {
  return api.read(
    `/api/v1/conversation/search${queryString({ q: query, limit: String(limit) })}`,
    searchPageValidator,
    signal,
  );
}

export function conversationSummary(api: ApiClient, signal: AbortSignal) {
  return api.read(
    "/api/v1/conversation/summary",
    summaryValidator,
    signal,
  );
}
