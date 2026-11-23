import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type AcceptanceState =
  | "Draft"
  | "Running"
  | "ReviewPending"
  | "Passed"
  | "Conditional"
  | "Rejected"
  | "Blocked";

export type ItemState =
  | "Passed"
  | "Failed"
  | "NOT_RUN"
  | "PendingReview"
  | "Blocked"
  | "NOT_APPLICABLE";

export type Independence =
  | "Independent"
  | "Assisted"
  | "SharedAccount"
  | "Unknown"
  | "NOT_RUN";

export type SupportTerm = "FIXED_TERM" | "ONGOING";

export interface AcceptanceView {
  acceptance_id: string;
  version: string;
  scene_id: string;
  scene_title: string;
  name: string;
  approved_scope: string;
  owner_id: string;
  owner_name: string;
  config_version: string;
  fixed_count: number;
  target_environment: string;
  task_set_source: string;
  expected_conditions: string;
  review_decision: string | null;
  result_diff: string | null;
  evidence_ref: string | null;
  handling_basis: string | null;
  state: string;
  state_label: string;
  full_scope_received: boolean;
  remaining_conditions: string | null;
  created_at: string;
  created_by: string;
  updated_at: string;
}

export interface AcceptancePage {
  items: AcceptanceView[];
  next_cursor: string | null;
}

export interface VerificationItemView {
  item_id: string;
  acceptance_id: string;
  version: string;
  assertion: string;
  requested_result: string;
  requested_result_label: string;
  actual_result_ref: string | null;
  evidence_refs: string[];
  notes: string | null;
  independence: string;
  recorded_by: string;
  recorded_at: string;
}

export interface VerificationItemPage {
  items: VerificationItemView[];
  next_cursor: string | null;
  original_denominator: number;
}

export interface HandoverView {
  handover_id: string;
  acceptance_id: string;
  version: string;
  receiver_team: string;
  asset_package: string;
  independent_operations: string;
  support_term: string;
  support_ends_at: string | null;
  evidence_ref: string;
  handling_basis: string;
  state: string;
  state_label: string;
  created_at: string;
  created_by: string;
  updated_at: string;
}

export interface AcceptanceInput {
  scene_id: string;
  scene_title: string;
  name: string;
  approved_scope: string;
  config_version: string;
  fixed_count: number;
  target_environment: string;
  task_set_source: string;
  expected_conditions: string;
}

export interface AcceptanceReviewInput {
  review_decision: string;
  result_diff: string;
  evidence_ref: string;
  handling_basis: string;
  remaining_conditions?: string | null;
}

export interface VerificationItemInput {
  item_id?: string | null;
  assertion: string;
  requested_result: ItemState;
  actual_result_ref?: string | null;
  evidence_refs: string[];
  notes?: string | null;
  independence: Independence;
}

export interface HandoverInput {
  receiver_team: string;
  asset_package: string;
  independent_operations: string;
  support_term: SupportTerm;
  support_ends_at: string | null;
  evidence_ref: string;
  handling_basis: string;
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

const acceptanceView = validated<AcceptanceView>(
  (value) =>
    isRecord(value) &&
    text(value.acceptance_id) &&
    text(value.version) &&
    text(value.scene_id) &&
    text(value.scene_title) &&
    text(value.name) &&
    text(value.approved_scope) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.config_version) &&
    typeof value.fixed_count === "number" &&
    text(value.target_environment) &&
    text(value.task_set_source) &&
    text(value.expected_conditions) &&
    nullableText(value.review_decision) &&
    nullableText(value.result_diff) &&
    nullableText(value.evidence_ref) &&
    nullableText(value.handling_basis) &&
    text(value.state) &&
    text(value.state_label) &&
    typeof value.full_scope_received === "boolean" &&
    nullableText(value.remaining_conditions) &&
    text(value.created_at) &&
    text(value.created_by) &&
    text(value.updated_at),
);

const itemView = validated<VerificationItemView>(
  (value) =>
    isRecord(value) &&
    text(value.item_id) &&
    text(value.acceptance_id) &&
    text(value.version) &&
    text(value.assertion) &&
    text(value.requested_result) &&
    text(value.requested_result_label) &&
    nullableText(value.actual_result_ref) &&
    list(value.evidence_refs, text) &&
    nullableText(value.notes) &&
    text(value.independence) &&
    text(value.recorded_by) &&
    text(value.recorded_at),
);

const handoverView = validated<HandoverView>(
  (value) =>
    isRecord(value) &&
    text(value.handover_id) &&
    text(value.acceptance_id) &&
    text(value.version) &&
    text(value.receiver_team) &&
    text(value.asset_package) &&
    text(value.independent_operations) &&
    text(value.support_term) &&
    nullableText(value.support_ends_at) &&
    text(value.evidence_ref) &&
    text(value.handling_basis) &&
    text(value.state) &&
    text(value.state_label) &&
    text(value.created_at) &&
    text(value.created_by) &&
    text(value.updated_at),
);

function pageOf(checkItem: (value: unknown) => boolean): (value: unknown) => boolean {
  return (value) =>
    isRecord(value) && list(value.items, checkItem) && nullableText(value.next_cursor);
}

const acceptancePage = validated<AcceptancePage>(pageOf((item) => acceptanceView(item)));
const itemPage = validated<VerificationItemPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => itemView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.original_denominator === "number",
);

function search(parameters: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(parameters)) {
    if (value !== undefined && value !== "") query.set(name, String(value));
  }
  return query.toString();
}

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listAcceptances(
  api: ApiClient,
  input: {
    state?: AcceptanceState | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<AcceptancePage> {
  return api.read(`/api/v1/acceptances?${search(input)}`, acceptancePage, signal);
}

export function getAcceptance(
  api: ApiClient,
  acceptance_id: string,
  signal: AbortSignal,
): Promise<AcceptanceView> {
  return api.read(
    `/api/v1/acceptances/${encodeURIComponent(acceptance_id)}`,
    acceptanceView,
    signal,
  );
}

export function createAcceptance(
  api: ApiClient,
  body: AcceptanceInput,
  key: string,
  signal: AbortSignal,
): Promise<AcceptanceView> {
  return api.write("/api/v1/acceptances", body, key, acceptanceView, signal);
}

export function reviewAcceptance(
  api: ApiClient,
  acceptance_id: string,
  body: AcceptanceReviewInput,
  key: string,
  signal: AbortSignal,
): Promise<AcceptanceView> {
  return api.write(
    `/api/v1/acceptances/${encodeURIComponent(acceptance_id)}/review`,
    body,
    key,
    acceptanceView,
    signal,
  );
}

export function listItems(
  api: ApiClient,
  acceptance_id: string,
  signal: AbortSignal,
): Promise<VerificationItemPage> {
  return api.read(
    `/api/v1/acceptances/${encodeURIComponent(acceptance_id)}/items`,
    itemPage,
    signal,
  );
}

export function recordItems(
  api: ApiClient,
  acceptance_id: string,
  body: { items: VerificationItemInput[] },
  key: string,
  signal: AbortSignal,
): Promise<VerificationItemPage> {
  return api.write(
    `/api/v1/acceptances/${encodeURIComponent(acceptance_id)}/items`,
    body,
    key,
    itemPage,
    signal,
  );
}

export function getHandover(
  api: ApiClient,
  acceptance_id: string,
  signal: AbortSignal,
): Promise<HandoverView | null> {
  return api.read(
    `/api/v1/acceptances/${encodeURIComponent(acceptance_id)}/handover`,
    validated<HandoverView | null>(
      (value) => value === null || handoverView(value),
    ),
    signal,
  );
}

export function createHandover(
  api: ApiClient,
  acceptance_id: string,
  body: HandoverInput,
  key: string,
  signal: AbortSignal,
): Promise<HandoverView> {
  return api.write(
    `/api/v1/acceptances/${encodeURIComponent(acceptance_id)}/handover`,
    body,
    key,
    handoverView,
    signal,
  );
}
