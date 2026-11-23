import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface TaskView {
  task_id: string;
  task_number: string;
  subject: string;
  purpose: string;
  material_id: string | null;
  pharmacist_id: string;
  pharmacist_name: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface TaskPage {
  items: TaskView[];
  next_cursor: string | null;
  total: number;
}

export interface MaterialView {
  material_id: string;
  material_name: string;
  material_version: string;
  kind: string;
  scope: string;
  source: string;
  document_ref: string;
  pharmacist_id: string;
  pharmacist_name: string;
  version_status: string;
  conflict: string;
  updated_at: string;
}

export interface QueryCheck {
  name: string;
  detail: string;
  passed: boolean;
}

export interface QueryResult {
  material: MaterialView | null;
  task: TaskView | null;
  checks: QueryCheck[];
}

export interface ReviewView {
  review_id: string;
  material_id: string;
  task_id: string;
  conclusion: string;
  decision: string;
  basis: string;
  verified: boolean;
  transfer_position: string | null;
  reviewer_id: string;
  reviewer_name: string;
  reviewed_at: string;
}

export interface ReviewContext {
  material: MaterialView;
  task: TaskView;
  review: ReviewView | null;
}

export interface TaskCreateInput {
  task_number: string;
  subject: string;
  purpose: string;
  material_id?: string | null;
  pharmacist_id: string;
  pharmacist_name: string;
}

export interface MaterialCreateInput {
  material_name: string;
  material_version: string;
  kind: string;
  scope: string;
  source: string;
  document_ref: string;
  pharmacist_id: string;
  pharmacist_name: string;
  version_status?: string;
  conflict?: string;
}

export interface QueryInput {
  material_kind: string;
  purpose: string;
  query_text: string;
}

export interface ReviewCreateInput {
  material_id: string;
  conclusion: string;
  decision: string;
  basis: string;
  verified: boolean;
  transfer_position?: string | null;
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

const taskView = validated<TaskView>(
  (value) =>
    isRecord(value) &&
    text(value.task_id) &&
    text(value.task_number) &&
    text(value.subject) &&
    text(value.purpose) &&
    nullableText(value.material_id) &&
    text(value.pharmacist_id) &&
    text(value.pharmacist_name) &&
    text(value.status) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const taskPage = validated<TaskPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => taskView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number",
);

const materialView = validated<MaterialView>(
  (value) =>
    isRecord(value) &&
    text(value.material_id) &&
    text(value.material_name) &&
    text(value.material_version) &&
    text(value.kind) &&
    text(value.scope) &&
    text(value.source) &&
    text(value.document_ref) &&
    text(value.pharmacist_id) &&
    text(value.pharmacist_name) &&
    text(value.version_status) &&
    text(value.conflict) &&
    text(value.updated_at),
);

const queryCheck = validated<QueryCheck>(
  (value) =>
    isRecord(value) &&
    text(value.name) &&
    text(value.detail) &&
    typeof value.passed === "boolean",
);

const queryResult = validated<QueryResult>(
  (value) =>
    isRecord(value) &&
    (value.material === null || materialView(value.material)) &&
    (value.task === null || taskView(value.task)) &&
    Array.isArray(value.checks) &&
    value.checks.every((item) => queryCheck(item)),
);

const reviewView = validated<ReviewView>(
  (value) =>
    isRecord(value) &&
    text(value.review_id) &&
    text(value.material_id) &&
    text(value.task_id) &&
    text(value.conclusion) &&
    text(value.decision) &&
    text(value.basis) &&
    typeof value.verified === "boolean" &&
    nullableText(value.transfer_position) &&
    text(value.reviewer_id) &&
    text(value.reviewer_name) &&
    text(value.reviewed_at),
);

const reviewContext = validated<ReviewContext>(
  (value) =>
    isRecord(value) &&
    materialView(value.material) &&
    taskView(value.task) &&
    (value.review === null || reviewView(value.review)),
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listTasks(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<TaskPage> {
  return api.read(
    `/api/v1/pharmacy/tasks?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    taskPage,
    signal,
  );
}

export function createTask(
  api: ApiClient,
  body: TaskCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<TaskView> {
  return api.write("/api/v1/pharmacy/tasks", body, key, taskView, signal);
}

export function createMaterial(
  api: ApiClient,
  body: MaterialCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<MaterialView> {
  return api.write("/api/v1/pharmacy/materials", body, key, materialView, signal);
}

export function queryMaterial(
  api: ApiClient,
  body: QueryInput,
  signal: AbortSignal,
): Promise<QueryResult> {
  return api.write(
    "/api/v1/pharmacy/queries",
    body,
    idempotencyKey("pharmacy-query"),
    queryResult,
    signal,
  );
}

export function getReviewContext(
  api: ApiClient,
  materialId: string,
  signal: AbortSignal,
): Promise<ReviewContext> {
  return api.read(
    `/api/v1/pharmacy/reviews/${encodeURIComponent(materialId)}`,
    reviewContext,
    signal,
  );
}

export function createReview(
  api: ApiClient,
  body: ReviewCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ReviewView> {
  return api.write("/api/v1/pharmacy/reviews", body, key, reviewView, signal);
}
