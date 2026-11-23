import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface ProfileView {
  supplier_id: string;
  supplier_name: string;
  archive_number: string;
  material_count: number;
  qualification_expiry: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface ProfilePage {
  items: ProfileView[];
  next_cursor: string | null;
  total: number;
}

export interface MaterialView {
  material_id: string;
  supplier_id: string;
  supplier_name: string;
  archive_number: string;
  material_type: string;
  material_version: string;
  expiry: string;
  check_result: string;
  source_location: string;
  extracted_value: string;
  audited_value: string;
  created_at: string;
  updated_at: string;
}

export interface MaterialPage {
  items: MaterialView[];
  next_cursor: string | null;
  total: number;
}

export interface ReviewView {
  review_id: string;
  supplier_id: string;
  material_id: string;
  decision: string;
  basis: string;
  reviewer_id: string;
  reviewer_name: string;
  reviewed_at: string;
}

export interface SubmissionView {
  submission_id: string;
  supplier_id: string;
  supplier_name: string;
  material_id: string;
  material_version: string;
  confirmant_name: string;
  conclusion: string;
  original_application: string;
  request_number: string;
  scope: string;
  condition: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface SubmissionContext {
  profile: ProfileView;
  material: MaterialView;
  review: ReviewView | null;
  submission: SubmissionView | null;
}

export interface ProfileCreateInput {
  supplier_name: string;
  archive_number: string;
  material_count: number;
  qualification_expiry: string;
}

export interface MaterialCreateInput {
  supplier_id: string;
  material_type: string;
  material_version: string;
  expiry: string;
  check_result: string;
  source_location: string;
  extracted_value: string;
  audited_value: string;
}

export interface ReviewCreateInput {
  material_id: string;
  decision: string;
  basis: string;
}

export interface SubmissionCreateInput {
  supplier_id: string;
  material_id: string;
  scope: string;
  condition: string;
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

const profileView = validated<ProfileView>(
  (value) =>
    isRecord(value) &&
    text(value.supplier_id) &&
    text(value.supplier_name) &&
    text(value.archive_number) &&
    typeof value.material_count === "number" &&
    text(value.qualification_expiry) &&
    text(value.status) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const profilePage = validated<ProfilePage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => profileView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number",
);

const materialView = validated<MaterialView>(
  (value) =>
    isRecord(value) &&
    text(value.material_id) &&
    text(value.supplier_id) &&
    text(value.supplier_name) &&
    text(value.archive_number) &&
    text(value.material_type) &&
    text(value.material_version) &&
    text(value.expiry) &&
    text(value.check_result) &&
    text(value.source_location) &&
    text(value.extracted_value) &&
    text(value.audited_value) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const materialPage = validated<MaterialPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => materialView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number",
);

const reviewView = validated<ReviewView>(
  (value) =>
    isRecord(value) &&
    text(value.review_id) &&
    text(value.supplier_id) &&
    text(value.material_id) &&
    text(value.decision) &&
    text(value.basis) &&
    text(value.reviewer_id) &&
    text(value.reviewer_name) &&
    text(value.reviewed_at),
);

const submissionView = validated<SubmissionView>(
  (value) =>
    isRecord(value) &&
    text(value.submission_id) &&
    text(value.supplier_id) &&
    text(value.supplier_name) &&
    text(value.material_id) &&
    text(value.material_version) &&
    text(value.confirmant_name) &&
    text(value.conclusion) &&
    text(value.original_application) &&
    text(value.request_number) &&
    text(value.scope) &&
    text(value.condition) &&
    text(value.status) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const submissionContext = validated<SubmissionContext>(
  (value) =>
    isRecord(value) &&
    profileView(value.profile) &&
    materialView(value.material) &&
    (value.review === null || reviewView(value.review)) &&
    (value.submission === null || submissionView(value.submission)),
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listProfiles(
  api: ApiClient,
  input: {
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<ProfilePage> {
  return api.read(
    `/api/v1/suppliers/profiles?${search({
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    profilePage,
    signal,
  );
}

export function getProfile(
  api: ApiClient,
  supplierId: string,
  signal: AbortSignal,
): Promise<ProfileView> {
  return api.read(
    `/api/v1/suppliers/profiles/${encodeURIComponent(supplierId)}`,
    profileView,
    signal,
  );
}

export function createProfile(
  api: ApiClient,
  body: ProfileCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ProfileView> {
  return api.write("/api/v1/suppliers/profiles", body, key, profileView, signal);
}

export function listMaterials(
  api: ApiClient,
  supplierId: string,
  signal: AbortSignal,
): Promise<MaterialPage> {
  return api.read(
    `/api/v1/suppliers/materials?${search({ supplier_id: supplierId, limit: 50 })}`,
    materialPage,
    signal,
  );
}

export function createMaterial(
  api: ApiClient,
  body: MaterialCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<MaterialView> {
  return api.write("/api/v1/suppliers/materials", body, key, materialView, signal);
}

export function createReview(
  api: ApiClient,
  body: ReviewCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ReviewView> {
  return api.write("/api/v1/suppliers/reviews", body, key, reviewView, signal);
}

export function getSubmissionContext(
  api: ApiClient,
  supplierId: string,
  materialId: string,
  signal: AbortSignal,
): Promise<SubmissionContext> {
  return api.read(
    `/api/v1/suppliers/submissions?${search({
      supplier_id: supplierId,
      material_id: materialId,
    })}`,
    submissionContext,
    signal,
  );
}

export function createSubmission(
  api: ApiClient,
  body: SubmissionCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.write("/api/v1/suppliers/submissions", body, key, submissionView, signal);
}
