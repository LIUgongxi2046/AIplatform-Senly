import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface FollowupSummaryView {
  followup_id: string;
  followup_number: string;
  patient_name: string;
  subject: string;
  consent_scope: string;
  consent_active: boolean;
  assignee_name: string;
  status: string;
  status_label: string;
  updated_at: string;
}

export interface FollowupEventView {
  event_id: string;
  sequence: number;
  kind: string;
  title: string;
  detail: string;
  occurred_at: string;
  actor_id: string;
}

export interface FollowupView {
  followup_id: string;
  followup_number: string;
  patient_name: string;
  subject: string;
  purpose: string;
  consent_scope: string;
  consent_active: boolean;
  assignee_id: string;
  assignee_name: string;
  source_doc_ref: string;
  facts_summary: string;
  pending_checks: string[];
  model_run_id: string | null;
  model_call_id: string | null;
  draft_version: number;
  channel: string | null;
  review_decision: string | null;
  review_basis: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  approved_draft_version: number | null;
  outreach_request_id: string | null;
  channel_receipt_state: string | null;
  service_outcome: string | null;
  case_id: string | null;
  status: string;
  status_label: string;
  events: FollowupEventView[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface FollowupPage {
  items: FollowupSummaryView[];
  next_cursor: string | null;
  total: number;
}

export interface FollowupCreateInput {
  patient_name: string;
  subject: string;
  purpose: string;
  consent_scope: string;
  source_doc_ref: string;
  facts_summary: string;
  pending_checks: string[];
}

export interface FollowupFactsInput {
  facts_summary: string;
  pending_checks: string[];
  use_model: boolean;
}

export interface FollowupReviewInput {
  channel: "电话" | "企业微信";
  decision: "通过" | "补充材料" | "退回";
  basis: string;
  verified: boolean;
}

export interface FollowupResultInput {
  outcome: "Connected" | "Unreachable" | "Stopped";
  detail: string;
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

function nullableNum(value: unknown): boolean {
  return value === null || typeof value === "number";
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

const summaryView = validated<FollowupSummaryView>(
  (value) =>
    isRecord(value) &&
    text(value.followup_id) &&
    text(value.followup_number) &&
    text(value.patient_name) &&
    text(value.subject) &&
    text(value.consent_scope) &&
    typeof value.consent_active === "boolean" &&
    text(value.assignee_name) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.updated_at),
);

const followupView = validated<FollowupView>(
  (value) =>
    isRecord(value) &&
    text(value.followup_id) &&
    text(value.followup_number) &&
    text(value.patient_name) &&
    text(value.subject) &&
    text(value.purpose) &&
    text(value.consent_scope) &&
    typeof value.consent_active === "boolean" &&
    text(value.assignee_id) &&
    text(value.assignee_name) &&
    text(value.source_doc_ref) &&
    text(value.facts_summary) &&
    Array.isArray(value.pending_checks) &&
    nullableText(value.model_run_id) &&
    nullableText(value.model_call_id) &&
    num(value.draft_version) &&
    nullableText(value.channel) &&
    nullableText(value.review_decision) &&
    nullableText(value.review_basis) &&
    nullableText(value.reviewed_by) &&
    nullableText(value.reviewed_at) &&
    nullableNum(value.approved_draft_version) &&
    nullableText(value.outreach_request_id) &&
    nullableText(value.channel_receipt_state) &&
    nullableText(value.service_outcome) &&
    nullableText(value.case_id) &&
    text(value.status) &&
    text(value.status_label) &&
    Array.isArray(value.events) &&
    num(value.version),
);

const followupPage = validated<FollowupPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => summaryView(item)) &&
    nullableText(value.next_cursor) &&
    num(value.total),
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

export function listFollowupTasks(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<FollowupPage> {
  const qs = search({ limit: input.limit ?? 20, ...input });
  return api.read(`/api/v1/followup/tasks?${qs}`, followupPage, signal);
}

export function getFollowupTask(
  api: ApiClient,
  followupId: string,
  signal: AbortSignal,
): Promise<FollowupView> {
  return api.read(
    `/api/v1/followup/tasks/${encodeURIComponent(followupId)}`,
    followupView,
    signal,
  );
}

export function createFollowupTask(
  api: ApiClient,
  body: FollowupCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<FollowupView> {
  return api.write("/api/v1/followup/tasks", body, key, followupView, signal);
}

export function organizeFollowupFacts(
  api: ApiClient,
  followupId: string,
  body: FollowupFactsInput,
  key: string,
  signal: AbortSignal,
): Promise<FollowupView> {
  return api.write(
    `/api/v1/followup/tasks/${encodeURIComponent(followupId)}/facts`,
    body,
    key,
    followupView,
    signal,
  );
}

export function reviewFollowupTask(
  api: ApiClient,
  followupId: string,
  body: FollowupReviewInput,
  key: string,
  signal: AbortSignal,
): Promise<FollowupView> {
  return api.write(
    `/api/v1/followup/tasks/${encodeURIComponent(followupId)}/review`,
    body,
    key,
    followupView,
    signal,
  );
}

export function submitFollowupOutreach(
  api: ApiClient,
  followupId: string,
  note: string,
  key: string,
  signal: AbortSignal,
): Promise<FollowupView> {
  return api.write(
    `/api/v1/followup/tasks/${encodeURIComponent(followupId)}/outreach`,
    { note },
    key,
    followupView,
    signal,
  );
}

export function recordFollowupResult(
  api: ApiClient,
  followupId: string,
  body: FollowupResultInput,
  key: string,
  signal: AbortSignal,
): Promise<FollowupView> {
  return api.write(
    `/api/v1/followup/tasks/${encodeURIComponent(followupId)}/result`,
    body,
    key,
    followupView,
    signal,
  );
}

export function revokeFollowupConsent(
  api: ApiClient,
  followupId: string,
  reason: string,
  key: string,
  signal: AbortSignal,
): Promise<FollowupSummaryView> {
  return api.write(
    `/api/v1/followup/tasks/${encodeURIComponent(followupId)}/revoke-consent`,
    { reason },
    key,
    summaryView,
    signal,
  );
}
