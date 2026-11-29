import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface StoreTaskView {
  task_id: string;
  recall_id: string;
  store_id: string;
  store_name: string;
  assignee_name: string | null;
  target_qty: number;
  quarantined_qty: number;
  disposed_qty: number;
  evidence_note: string | null;
  source_disposal_ref: string | null;
  deadline_at: string | null;
  acceptance_status: string;
  disposal_status: string;
  updated_at: string;
}

export interface NoticeView {
  recall_id: string;
  recall_number: string;
  notice_version: string;
  product_name: string;
  sku: string;
  batch_number: string;
  affected_store_count: number;
  pending_task_count: number;
  completed_task_count: number;
  has_trace_gap: boolean;
  trace_gap_detail: string | null;
  scope_confirmed: boolean;
  scope_confirmed_by: string | null;
  scope_confirmed_at: string | null;
  scope_confirm_basis: string | null;
  status: string;
  status_label: string;
  tasks: StoreTaskView[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface NoticePage {
  items: NoticeView[];
  next_cursor: string | null;
  total: number;
}

export interface RecallAnalysisView {
  recall_id: string;
  summary: string;
  unresolved_gaps: string[];
  model_run_id: string | null;
  model_call_id: string | null;
  model_version: string | null;
}

export interface StoreInput {
  store_id: string;
  store_name: string;
  assignee_name: string;
  target_qty: number;
}

export interface NoticeCreateInput {
  recall_number: string;
  notice_version: string;
  product_name: string;
  sku: string;
  batch_number: string;
  has_trace_gap: boolean;
  trace_gap_detail?: string;
  stores: StoreInput[];
}

export interface AssignInput {
  assignee_name: string;
  deadline_at: string;
  requirement: string;
  task_ids?: string[] | null;
}

export interface DisposalInput {
  disposed_qty: number;
  quarantined_qty: number;
  evidence_note: string;
  source_disposal_ref?: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): value is string {
  return typeof value === "string";
}

function nullableText(value: unknown): boolean {
  return value === null || typeof value === "string";
}

function num(value: unknown): boolean {
  return typeof value === "number";
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

function isTask(value: unknown): boolean {
  return (
    isRecord(value) &&
    text(value.task_id) &&
    text(value.recall_id) &&
    text(value.store_id) &&
    text(value.store_name) &&
    nullableText(value.assignee_name) &&
    num(value.target_qty) &&
    num(value.quarantined_qty) &&
    num(value.disposed_qty) &&
    nullableText(value.evidence_note) &&
    nullableText(value.source_disposal_ref) &&
    nullableText(value.deadline_at) &&
    text(value.acceptance_status) &&
    text(value.disposal_status)
  );
}

const noticeView = validated<NoticeView>(
  (value) =>
    isRecord(value) &&
    text(value.recall_id) &&
    text(value.recall_number) &&
    text(value.notice_version) &&
    text(value.product_name) &&
    text(value.sku) &&
    text(value.batch_number) &&
    num(value.affected_store_count) &&
    num(value.pending_task_count) &&
    num(value.completed_task_count) &&
    typeof value.has_trace_gap === "boolean" &&
    nullableText(value.trace_gap_detail) &&
    typeof value.scope_confirmed === "boolean" &&
    nullableText(value.scope_confirmed_by) &&
    nullableText(value.scope_confirmed_at) &&
    nullableText(value.scope_confirm_basis) &&
    text(value.status) &&
    text(value.status_label) &&
    Array.isArray(value.tasks) &&
    value.tasks.every(isTask) &&
    Number.isSafeInteger(value.version),
);

const noticePage = validated<NoticePage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => noticeView(item)) &&
    nullableText(value.next_cursor) &&
    num(value.total),
);

const analysisView = validated<RecallAnalysisView>(
  (value) =>
    isRecord(value) &&
    text(value.recall_id) &&
    text(value.summary) &&
    Array.isArray(value.unresolved_gaps) &&
    nullableText(value.model_run_id) &&
    nullableText(value.model_call_id) &&
    nullableText(value.model_version),
);

function search(input: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  return query.toString();
}

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listNotices(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<NoticePage> {
  const qs = search({ limit: input.limit ?? 20, ...input });
  return api.read(`/api/v1/recall/notices?${qs}`, noticePage, signal);
}

export function getNotice(
  api: ApiClient,
  recallId: string,
  signal: AbortSignal,
): Promise<NoticeView> {
  return api.read(
    `/api/v1/recall/notices/${encodeURIComponent(recallId)}`,
    noticeView,
    signal,
  );
}

export function createNotice(
  api: ApiClient,
  body: NoticeCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<NoticeView> {
  return api.write("/api/v1/recall/notices", body, key, noticeView, signal);
}

export function analyzeNotice(
  api: ApiClient,
  recallId: string,
  key: string,
  signal: AbortSignal,
): Promise<RecallAnalysisView> {
  return api.write(
    `/api/v1/recall/notices/${encodeURIComponent(recallId)}/analyze`,
    {},
    key,
    analysisView,
    signal,
  );
}

export function resolveNoticeGap(
  api: ApiClient,
  recallId: string,
  verificationBasis: string,
  key: string,
  signal: AbortSignal,
): Promise<NoticeView> {
  return api.write(
    `/api/v1/recall/notices/${encodeURIComponent(recallId)}/resolve-gap`,
    { verification_basis: verificationBasis },
    key,
    noticeView,
    signal,
  );
}

export function confirmNoticeScope(
  api: ApiClient,
  recallId: string,
  basis: string,
  key: string,
  signal: AbortSignal,
): Promise<NoticeView> {
  return api.write(
    `/api/v1/recall/notices/${encodeURIComponent(recallId)}/confirm-scope`,
    { basis },
    key,
    noticeView,
    signal,
  );
}

export function assignNoticeTasks(
  api: ApiClient,
  recallId: string,
  body: AssignInput,
  key: string,
  signal: AbortSignal,
): Promise<NoticeView> {
  return api.write(
    `/api/v1/recall/notices/${encodeURIComponent(recallId)}/assign`,
    body,
    key,
    noticeView,
    signal,
  );
}

export function recordTaskDisposal(
  api: ApiClient,
  taskId: string,
  body: DisposalInput,
  key: string,
  signal: AbortSignal,
): Promise<NoticeView> {
  return api.write(
    `/api/v1/recall/tasks/${encodeURIComponent(taskId)}/disposal`,
    body,
    key,
    noticeView,
    signal,
  );
}
