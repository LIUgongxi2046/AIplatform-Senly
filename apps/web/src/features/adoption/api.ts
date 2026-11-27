import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type AdoptionKind =
  | "UNUSED"
  | "ORIGINAL"
  | "MODIFIED"
  | "ABANDONED"
  | "REFUSED"
  | "ASSISTED";

export type ValueDecision = "CONFIRM" | "NEED_EVIDENCE" | "REJECT";

export interface AdoptionSummary {
  task_set_snapshot_ref: string;
  all_tasks: string | null;
  eligible: string | null;
  entered_ai: string | null;
  adopted_original: string | null;
  adopted_modified: string | null;
  adopted_completed: string | null;
  completed: string | null;
  quality_accepted: string | null;
  unused: string | null;
  abandoned: string | null;
  refused: string | null;
  assisted: string | null;
  cancelled: string | null;
  failed: string | null;
  waiting: string | null;
  timed_out: string | null;
  unknown: string | null;
  metric_result_ref: string | null;
}

export interface AdoptionCohortDefinition {
  name: string;
  scope_ref: string;
  use_case_id: string | null;
  start_at: string;
  end_at: string;
  task_set_snapshot_ref: string;
  eligibility_rule_version: string;
  baseline_ref: string | null;
  comparison_ref: string | null;
  measurement_policy_ref: string;
}

export interface AdoptionView {
  environment_id: string;
  organization_id: string;
  resource_id: string;
  version: string;
  created_by: string;
  created_at: string;
  definition: AdoptionCohortDefinition;
  summary: AdoptionSummary;
  verification_ref: string | null;
  business_confirmation_ref: string | null;
}

export interface AdoptionTaskObservation {
  business_key: string;
  source_task_ref: string;
  run_id: string | null;
  eligible: boolean;
  entered_ai: boolean;
  adoption: AdoptionKind;
  business_complete: boolean;
  quality_accepted: boolean;
  reason: string;
  evidence_refs: string[];
  occurred_at: string;
}

export interface AdoptionTaskRecord {
  record_id: string;
  task_cohort_id: string;
  recorded_by: string;
  recorded_at: string;
  observation: AdoptionTaskObservation;
}

export interface AdoptionTaskPage {
  items: AdoptionTaskRecord[];
  next_cursor: string | null;
  as_of: string;
}

export interface ValueRecordDefinition {
  task_cohort_id: string;
  scope_ref: string;
  start_at: string;
  end_at: string;
  baseline_ref: string | null;
  comparison_ref: string | null;
  full_time_ref: string | null;
  cost_ref: string | null;
  attribution_limits: string;
  measurement_kind: "ACTUAL" | "ESTIMATE";
}

export interface ValueRecordView {
  environment_id: string;
  organization_id: string;
  resource_id: string;
  version: string;
  created_by: string;
  created_at: string;
  definition: ValueRecordDefinition;
  calculation_state: "INSUFFICIENT_EVIDENCE" | "OBSERVED" | "CONFIRMED" | "REJECTED";
  calculation_result_ref: string | null;
  verification_ref: string | null;
  finance_decision_ref: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
}

export interface ExpansionReviewView {
  environment_id: string;
  organization_id: string;
  expansion_review_id: string;
  version: string;
  created_by: string;
  created_at: string;
  scene_id: string | null;
  new_scope: string;
  differences: string;
  tests_and_receivers: string;
  budget: string;
  evidence_refs: string[];
  reason: string;
  decision: string;
  decision_label: string;
  confirmed: boolean;
}

export interface ExpansionReviewInput {
  scene_id?: string | null;
  new_scope: string;
  differences: string;
  tests_and_receivers: string;
  budget: string;
  evidence_refs: string[];
  reason: string;
  decision: string;
  confirmed: boolean;
}

export type SupportCategory =
  | "CONTENT"
  | "DATA"
  | "RULE"
  | "INTERFACE"
  | "PERMISSION"
  | "PRODUCT"
  | "DEVICE"
  | "VOICE"
  | "USAGE"
  | "TRAINING";

export type SupportItemState =
  | "Open"
  | "Assigned"
  | "Resolved"
  | "VerificationFailed"
  | "Verified"
  | "Closed";

export interface SupportDefinition {
  category: SupportCategory;
  description: string;
  scope_ref: string;
  run_id: string | null;
  device_id: string | null;
  task_cohort_id: string | null;
  evidence_permission_ref: string | null;
  contact_ref: string;
}

export interface SupportItemView {
  environment_id: string;
  organization_id: string;
  resource_id: string;
  version: string;
  created_by: string;
  created_at: string;
  definition: SupportDefinition;
  requester_id: string;
  owner_id: string | null;
  state: SupportItemState;
  resolution_ref: string | null;
  asset_version_ref: string | null;
  support_effort_ref: string | null;
  notification_ref: string | null;
  verification_ref: string | null;
  confirmation_ref: string | null;
  confirmed_by: string | null;
}

export interface SupportItemPage {
  items: SupportItemView[];
  next_cursor: string | null;
  as_of: string;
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

const adoptionView = validated<AdoptionView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.resource_id) &&
    text(value.version) &&
    text(value.created_by) &&
    text(value.created_at) &&
    isRecord(value.definition) &&
    isRecord(value.summary) &&
    nullableText(value.verification_ref) &&
    nullableText(value.business_confirmation_ref),
);

const adoptionPage = validated<{ items: AdoptionView[]; next_cursor: string | null; as_of: string }>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => adoptionView(item)) &&
    nullableText(value.next_cursor) &&
    text(value.as_of),
);

const taskRecordView = validated<AdoptionTaskRecord>(
  (value) =>
    isRecord(value) &&
    text(value.record_id) &&
    text(value.task_cohort_id) &&
    text(value.recorded_by) &&
    text(value.recorded_at) &&
    isRecord(value.observation),
);

const taskPage = validated<AdoptionTaskPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => taskRecordView(item)) &&
    nullableText(value.next_cursor) &&
    text(value.as_of),
);

const valueRecordView = validated<ValueRecordView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.resource_id) &&
    text(value.version) &&
    isRecord(value.definition) &&
    text(value.calculation_state) &&
    nullableText(value.verification_ref) &&
    nullableText(value.finance_decision_ref),
);

const valueRecordPage = validated<{ items: ValueRecordView[]; next_cursor: string | null; as_of: string }>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => valueRecordView(item)) &&
    nullableText(value.next_cursor) &&
    text(value.as_of),
);

const expansionView = validated<ExpansionReviewView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.expansion_review_id) &&
    text(value.version) &&
    text(value.new_scope) &&
    text(value.differences) &&
    text(value.tests_and_receivers) &&
    text(value.budget) &&
    list(value.evidence_refs, text) &&
    text(value.reason) &&
    text(value.decision) &&
    text(value.decision_label) &&
    typeof value.confirmed === "boolean",
);

const expansionPage = validated<{
  items: ExpansionReviewView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => expansionView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

function search(parameters: Record<string, string | number | boolean | undefined>): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(parameters)) {
    if (value !== undefined && value !== "") query.set(name, String(value));
  }
  return query.toString();
}

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listAdoption(
  api: ApiClient,
  input: { search?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<{ items: AdoptionView[]; next_cursor: string | null; as_of: string }> {
  return api.read(
    `/api/v1/adoption?${search({ search: input.search, cursor: input.cursor, limit: input.limit ?? 50 })}`,
    adoptionPage,
    signal,
  );
}

export function getAdoption(api: ApiClient, cohort_id: string, signal: AbortSignal): Promise<AdoptionView> {
  return api.read(`/api/v1/adoption/${encodeURIComponent(cohort_id)}`, adoptionView, signal);
}

export function listAdoptionTasks(
  api: ApiClient,
  cohort_id: string,
  input: {
    entered_ai?: boolean | undefined;
    eligible?: boolean | undefined;
    adoption?: AdoptionKind | undefined;
    business_complete?: boolean | undefined;
    quality_accepted?: boolean | undefined;
    search?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<AdoptionTaskPage> {
  return api.read(
    `/api/v1/adoption/${encodeURIComponent(cohort_id)}/tasks?${search({
      entered_ai: input.entered_ai,
      eligible: input.eligible,
      adoption: input.adoption,
      business_complete: input.business_complete,
      quality_accepted: input.quality_accepted,
      search: input.search,
      cursor: input.cursor,
      limit: input.limit ?? 20,
    })}`,
    taskPage,
    signal,
  );
}

export function listValueRecords(
  api: ApiClient,
  input: { task_cohort_id?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<{ items: ValueRecordView[]; next_cursor: string | null; as_of: string }> {
  return api.read(
    `/api/v1/value-records?${search(input)}`,
    valueRecordPage,
    signal,
  );
}

export function verifyValueRecord(
  api: ApiClient,
  record_id: string,
  body: { expected_version: string; snapshot_ref: string; decision: ValueDecision; reason: string; evidence_refs: string[] },
  key: string,
  signal: AbortSignal,
): Promise<ValueRecordView> {
  return api.write(
    `/api/v1/value-records/${encodeURIComponent(record_id)}/verify`,
    body,
    key,
    valueRecordView,
    signal,
  );
}

export function confirmValueRecord(
  api: ApiClient,
  record_id: string,
  body: { expected_version: string; snapshot_ref: string; decision: ValueDecision; reason: string; evidence_refs: string[] },
  key: string,
  signal: AbortSignal,
): Promise<ValueRecordView> {
  return api.write(
    `/api/v1/value-records/${encodeURIComponent(record_id)}/confirm`,
    body,
    key,
    valueRecordView,
    signal,
  );
}

export function listExpansionReviews(
  api: ApiClient,
  input: { cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<{
  items: ExpansionReviewView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}> {
  return api.read(
    `/api/v1/expansion-reviews?${search(input)}`,
    expansionPage,
    signal,
  );
}

export function createExpansionReview(
  api: ApiClient,
  body: ExpansionReviewInput,
  key: string,
  signal: AbortSignal,
): Promise<ExpansionReviewView> {
  return api.write("/api/v1/expansion-reviews", body, key, expansionView, signal);
}

const supportItemView = validated<SupportItemView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.resource_id) &&
    text(value.version) &&
    text(value.created_by) &&
    text(value.created_at) &&
    isRecord(value.definition) &&
    text(value.definition.category) &&
    text(value.definition.description) &&
    text(value.requester_id) &&
    text(value.state),
);

const supportItemPage = validated<SupportItemPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => supportItemView(item)) &&
    nullableText(value.next_cursor) &&
    text(value.as_of),
);

export function listSupportItems(
  api: ApiClient,
  input: {
    run_id?: string | undefined;
    device_id?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<SupportItemPage> {
  return api.read(
    `/api/v1/support-items?${search({
      run_id: input.run_id,
      device_id: input.device_id,
      cursor: input.cursor,
      limit: input.limit ?? 50,
    })}`,
    supportItemPage,
    signal,
  );
}

export function createSupportItem(
  api: ApiClient,
  body: SupportDefinition,
  key: string,
  signal: AbortSignal,
): Promise<SupportItemView> {
  return api.write("/api/v1/support-items", body, key, supportItemView, signal);
}
