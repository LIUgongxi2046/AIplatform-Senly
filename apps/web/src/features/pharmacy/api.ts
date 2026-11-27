import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface TaskView {
  task_id: string;
  task_number: string;
  subject: string;
  purpose: string;
  material_id: string | null;
  case_id?: string | null;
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

export interface ExtractedMedication {
  name: string;
  dosage: string;
  frequency: string;
  duration: string;
}

export interface PharmacyExtractionFields {
  patient_name?: string;
  diagnosis?: string;
  medications?: ExtractedMedication[];
  prescriber?: string;
  prescription_date?: string;
  gaps?: string[];
  risk_level?: string;
  summary?: string;
  model_run_id?: string;
  model_call_id?: string;
  model_version?: string;
  provider_request_id?: string | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  total_tokens?: number | null;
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
  extracted_fields?: PharmacyExtractionFields | Record<string, unknown> | null;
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

export interface IntakeInput {
  subject: string;
  material_kind: "商品说明书审核资料" | "处方材料完整性记录";
  document_id: string;
  filename?: string | null;
  notes?: string | null;
}

export interface IntakeResult {
  task: TaskView;
  material: MaterialView;
}

export interface UploadCreateResponse {
  upload_id: string;
  write_url: string;
  expires_at: string;
}

export interface UploadCompleteResponse {
  document_id: string;
  version: string;
  job_id: string;
}

export interface UploadedDocumentResult {
  upload_id: string;
  document_id: string;
  version: string;
  job_id: string;
  filename: string;
  media_type: string;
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
    (value.case_id === undefined || nullableText(value.case_id)) &&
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
    (value.extracted_fields === undefined ||
      value.extracted_fields === null ||
      isRecord(value.extracted_fields)) &&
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

const uploadCreateResponse = validated<UploadCreateResponse>(
  (value) =>
    isRecord(value) &&
    text(value.upload_id) &&
    text(value.write_url) &&
    text(value.expires_at),
);

const uploadCompleteResponse = validated<UploadCompleteResponse>(
  (value) =>
    isRecord(value) &&
    text(value.document_id) &&
    text(value.version) &&
    text(value.job_id),
);

const intakeResult = validated<IntakeResult>(
  (value) =>
    isRecord(value) && taskView(value.task) && materialView(value.material),
);

export function createReview(
  api: ApiClient,
  body: ReviewCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ReviewView> {
  return api.write("/api/v1/pharmacy/reviews", body, key, reviewView, signal);
}

function resolveMediaType(file: File): string {
  const name = file.name.toLowerCase();
  if (file.type === "application/pdf" || name.endsWith(".pdf")) {
    return "application/pdf";
  }
  if (file.type === "text/markdown" || name.endsWith(".md")) {
    return "text/markdown";
  }
  return "text/plain";
}

async function sha256Hex(bytes: Uint8Array): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new Uint8Array(bytes));
  return Array.from(new Uint8Array(digest))
    .map((item) => item.toString(16).padStart(2, "0"))
    .join("");
}

export async function uploadContentFile(
  api: ApiClient,
  file: File,
  purpose: string,
  signal: AbortSignal,
): Promise<UploadedDocumentResult> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const media_type = resolveMediaType(file);
  const checksum = await sha256Hex(bytes);
  const filename = file.name || "prescription.txt";
  const created = await api.write(
    "/api/v1/uploads",
    {
      name: filename,
      media_type,
      size: String(bytes.byteLength),
      checksum,
      purpose,
    },
    idempotencyKey("pharm-upload-create"),
    uploadCreateResponse,
    signal,
  );
  await api.putBinary(
    `/api/v1/uploads/${encodeURIComponent(created.upload_id)}/content`,
    bytes,
    media_type,
    signal,
  );
  const completed = await api.write(
    `/api/v1/uploads/${encodeURIComponent(created.upload_id)}/complete`,
    { checksum },
    idempotencyKey("pharm-upload-complete"),
    uploadCompleteResponse,
    signal,
  );
  return {
    upload_id: created.upload_id,
    document_id: completed.document_id,
    version: completed.version,
    job_id: completed.job_id,
    filename,
    media_type,
  };
}

export function intakePharmacyMaterial(
  api: ApiClient,
  body: IntakeInput,
  key: string,
  signal: AbortSignal,
): Promise<IntakeResult> {
  return api.write("/api/v1/pharmacy/intake", body, key, intakeResult, signal);
}

export function archivePharmacyTask(
  api: ApiClient,
  taskId: string,
  key: string,
  signal: AbortSignal,
): Promise<TaskView> {
  return api.write(
    `/api/v1/pharmacy/tasks/${encodeURIComponent(taskId)}/archive`,
    {},
    key,
    taskView,
    signal,
  );
}
