import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type KnowledgeScope = "PERSONAL" | "ENTERPRISE";
export type DocumentStatus =
  | "Draft"
  | "Submitted"
  | "Approved"
  | "Indexing"
  | "Published"
  | "Rejected"
  | "Revoked"
  | "Deleted"
  | "Failed";
export type SubmissionStatus = "pending" | "approved" | "returned" | "withdrawn";
export type TaskStatus = "Pending" | "Running" | "Ready" | "Failed" | "Cancelled";
export type IndexState = "NotStarted" | "Building" | "Ready" | "Failed" | "Unknown";
export type ParseState = "Pending" | "Ready" | "Failed" | "Unknown";
export type PipelineFormat =
  | "Wiki"
  | "Graph"
  | "Tree"
  | "PageIndex"
  | "思维导图"
  | "时间线"
  | "Skills";

export interface DocumentView {
  environment_id: string;
  organization_id: string;
  doc_id: string;
  scope: KnowledgeScope;
  owner_id: string;
  owner_name: string;
  title: string;
  category: string;
  department_id: string | null;
  department_label: string;
  classification: string;
  folder: string;
  tags: string[];
  status: DocumentStatus;
  review_state: "Draft" | "PendingReview" | "Approved" | "Rejected";
  parse_state: ParseState;
  index_state: IndexState;
  doc_version: string;
  published_version: string | null;
  source_name: string;
  source_version: string;
  source_locator: string;
  source_import_id: string | null;
  valid_from: string | null;
  valid_until: string | null;
  search_enabled: boolean;
  download_enabled: boolean;
  allowed_roles: string;
  license: string;
  submission_id: string | null;
  body: string;
  published_at: string | null;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
  can_review: boolean;
  can_publish: boolean;
}

export interface DocumentSummary {
  total: number;
  draft: number;
  pending: number;
  returned: number;
  published: number;
  revoked: number;
}

export interface DocumentPage {
  items: DocumentView[];
  next_cursor: string | null;
  as_of: string;
  summary: DocumentSummary;
}

export interface SubmissionEventView {
  action: string;
  detail: string;
  actor_id: string;
  actor_name: string;
  occurred_at: string;
}

export interface SubmissionView {
  environment_id: string;
  organization_id: string;
  submission_id: string;
  doc_id: string;
  doc_version: string;
  snapshot_version: string;
  title: string;
  category: string;
  body: string;
  tags: string[];
  source_name: string;
  source_version: string;
  source_locator: string;
  audience: string;
  effective_from: string;
  effective_until: string;
  purpose: string;
  status: SubmissionStatus;
  submitted_by: string;
  submitted_by_name: string;
  department_label: string;
  submitted_at: string;
  reviewer_id: string | null;
  review_decision: string | null;
  review_reason: string | null;
  reviewed_at: string | null;
  published_doc_id: string | null;
  published_version: string | null;
  events: SubmissionEventView[];
}

export interface SubmissionPage {
  items: SubmissionView[];
  next_cursor: string | null;
  as_of: string;
  total_count: string;
  summary: DocumentSummary;
}

export interface ChunkView {
  chunk_id: string;
  doc_id: string;
  doc_version: string;
  ordinal: number;
  section_path: string[];
  locator: Record<string, string | number>;
  text: string;
  checksum: string;
  parser_version: string;
  chunker_version: string;
}

export interface ChunkPage {
  items: ChunkView[];
  as_of: string;
}

export interface IndexView {
  doc_id: string;
  doc_version: string;
  state: IndexState;
  manifest_id: string | null;
  profile_version: string | null;
  chunk_count: number;
  error_message: string | null;
  built_at: string | null;
}

export interface ImportView {
  import_id: string;
  name: string;
  collection: string;
  source_type: string;
  source_ref: string;
  source_version: string;
  owner_label: string;
  organization_scope: string;
  license: string;
  region: string;
  file_name: string;
  media_type: string;
  status: string;
  content: string;
  matrix: Record<string, string>[];
  created_at: string;
  updated_at: string;
}

export interface ImportPage {
  items: ImportView[];
  as_of: string;
}

export interface ParseTaskView {
  task_id: string;
  import_id: string;
  status: TaskStatus;
  progress: number;
  parser: string;
  result_ref: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  fields: {
    field: string;
    original_locator: string;
    extracted_value: string;
    reviewed_value: string;
    basis: string;
  }[];
}

export interface ParseTaskPage {
  items: ParseTaskView[];
  as_of: string;
}

export interface PipelineConfig {
  parser: string;
  chunk_size: number;
  chunk_overlap: number;
  embedding_model: string;
  rerank_model: string;
  metadata_mapping: string;
}

export interface StageView {
  stage: string;
  input_ref: string;
  status: string;
  source: string;
}

export interface PipelineView {
  pipeline_id: string;
  doc_id: string;
  doc_version: string;
  config: PipelineConfig;
  stages: StageView[];
  created_at: string;
}

export interface CompilationView {
  compilation_id: string;
  doc_id: string;
  doc_version: string;
  format: PipelineFormat;
  content: string;
  checksum: string;
  created_at: string;
}

export interface CompilationPage {
  items: CompilationView[];
  as_of: string;
}

export interface PermissionView {
  doc_id: string;
  organization_scope: string;
  allowed_roles: string;
  owner_name: string;
  doc_version: string;
  valid_from: string | null;
  valid_until: string | null;
  license: string;
  source_file: string;
  search_enabled: boolean;
  download_enabled: boolean;
  acl_policy_ref: string;
}

export interface ReferenceEntry {
  reference_id: string;
  submission_id: string | null;
  doc_id: string;
  doc_version: string;
  chunk_id: string | null;
  checksum: string;
  version: string;
  quote: string;
  locator: string;
  used_by: string;
  used_at: string;
  authorized: boolean;
}

export interface ReferencePage {
  items: ReferenceEntry[];
  as_of: string;
}

export interface VersionEntry {
  doc_version: string;
  title: string;
  status: DocumentStatus;
  created_by: string;
  created_at: string;
  reason: string;
}

export interface VersionPage {
  items: VersionEntry[];
  as_of: string;
}

export interface ConflictView {
  conflict_id: string;
  doc_id: string;
  base_version: string;
  incoming_version: string;
  published_version: string;
  status: "Open" | "DraftKept" | "PublishedKept" | "Resolved";
  resolution: string | null;
  reason: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface ConflictPage {
  items: ConflictView[];
  as_of: string;
}

export interface ConsumerReceiptView {
  consumer_ref: string;
  status: string;
  detail: string | null;
}

export interface RemovalResult {
  doc_id: string;
  status: DocumentStatus;
  tombstone_id: string | null;
  removed_admin: boolean;
  receipts: ConsumerReceiptView[];
}

export interface DocumentFilters {
  scope?: KnowledgeScope | null;
  status?: DocumentStatus | null;
  category?: string | null;
  query?: string | null;
  mine?: boolean;
  favorites?: boolean;
  contributed?: boolean;
  cursor?: string | null;
  limit?: number;
}

type RecordValue = Record<string, unknown>;

function record(value: unknown): value is RecordValue {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): value is string {
  return typeof value === "string";
}

function nullableText(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function array(value: unknown): value is unknown[] {
  return Array.isArray(value);
}

function validator<T>(guard: (value: unknown) => value is T): ValidateFunction<T> {
  return guard as unknown as ValidateFunction<T>;
}

function document(value: unknown): value is DocumentView {
  return (
    record(value) &&
    text(value.doc_id) &&
    text(value.title) &&
    text(value.status) &&
    text(value.doc_version) &&
    array(value.tags) &&
    typeof value.can_edit === "boolean"
  );
}

function submission(value: unknown): value is SubmissionView {
  return (
    record(value) &&
    text(value.submission_id) &&
    text(value.doc_id) &&
    text(value.status) &&
    text(value.snapshot_version) &&
    array(value.events)
  );
}

function importRecord(value: unknown): value is ImportView {
  return (
    record(value) &&
    text(value.import_id) &&
    text(value.source_ref) &&
    text(value.status) &&
    array(value.matrix)
  );
}

function parseTask(value: unknown): value is ParseTaskView {
  return (
    record(value) &&
    text(value.task_id) &&
    text(value.status) &&
    typeof value.progress === "number" &&
    array(value.fields)
  );
}

function summary(value: unknown): value is DocumentSummary {
  return (
    record(value) &&
    typeof value.total === "number" &&
    typeof value.draft === "number" &&
    typeof value.pending === "number" &&
    typeof value.returned === "number" &&
    typeof value.published === "number" &&
    typeof value.revoked === "number"
  );
}

async function readJson<T>(
  api: ApiClient,
  path: string,
  signal: AbortSignal,
  guard: (value: unknown) => value is T,
): Promise<T> {
  const response = await api.response(path, signal);
  const value: unknown = await response.json();
  if (!guard(value)) throw new Error("接口返回结构不符合当前页面要求");
  return value;
}

function query(parameters: Record<string, string | number | boolean | null | undefined>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(parameters))
    if (value !== null && value !== undefined && value !== "" && value !== false)
      search.set(key, String(value));
  return search.toString();
}

const documentListGuard = (value: unknown): value is DocumentPage =>
  record(value) &&
  array(value.items) &&
  value.items.every(document) &&
  nullableText(value.next_cursor) &&
  text(value.as_of) &&
  summary(value.summary);

const submissionListGuard = (value: unknown): value is SubmissionPage =>
  record(value) &&
  array(value.items) &&
  value.items.every(submission) &&
  nullableText(value.next_cursor) &&
  text(value.as_of) &&
  typeof value.total_count === "string" &&
  /^(0|[1-9][0-9]*)$/.test(value.total_count) &&
  summary(value.summary);

export function listDocuments(
  api: ApiClient,
  signal: AbortSignal,
  filters: DocumentFilters = {},
): Promise<DocumentPage> {
  const search = query({ ...filters });
  return readJson(
    api,
    `/api/v1/knowledge/documents${search ? "?" + search : ""}`,
    signal,
    documentListGuard,
  );
}

export function getDocument(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}`,
    signal,
    document,
  );
}

export function createDocument(
  api: ApiClient,
  body: {
    scope: KnowledgeScope;
    title: string;
    category: string;
    body: string;
    folder?: string;
    tags?: string[];
    owner_name?: string;
    department_label?: string;
    classification?: string;
    source_name?: string;
    source_version?: string;
    source_locator?: string;
    valid_from?: string | null;
    valid_until?: string | null;
    search_enabled?: boolean;
    download_enabled?: boolean;
  },
  key: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return api.write(
    "/api/v1/knowledge/documents",
    body,
    key,
    validator(document),
    signal,
  ) as Promise<DocumentView>;
}

export function updateDocument(
  api: ApiClient,
  doc_id: string,
  body: {
    doc_version: string;
    title: string;
    category: string;
    body: string;
    folder: string;
    tags: string[];
    source_name: string;
    source_version: string;
    source_locator: string;
    reason?: string;
  },
  key: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return api.patchVersioned(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}`,
    body,
    key,
    body.doc_version,
    validator(document),
    signal,
  ) as Promise<DocumentView>;
}

export function submitDocument(
  api: ApiClient,
  doc_id: string,
  body: {
    doc_version: string;
    audience: string;
    effective_from: string;
    effective_until: string;
    purpose: string;
  },
  key: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/submit`,
    body,
    key,
    validator(submission),
    signal,
  ) as Promise<SubmissionView>;
}

export function revokeDocument(
  api: ApiClient,
  doc_id: string,
  body: { doc_version: string; reason: string; consumer_set?: string[] },
  key: string,
  signal: AbortSignal,
): Promise<RemovalResult> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/revoke`,
    body,
    key,
    validator(
      (value): value is RemovalResult =>
        record(value) && text(value.doc_id) && text(value.status) && array(value.receipts),
    ),
    signal,
  ) as Promise<RemovalResult>;
}

export function removeDocument(
  api: ApiClient,
  doc_id: string,
  body: { doc_version: string; reason: string; consumer_set?: string[] },
  key: string,
  signal: AbortSignal,
): Promise<RemovalResult> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/remove`,
    body,
    key,
    validator(
      (value): value is RemovalResult =>
        record(value) && text(value.doc_id) && text(value.status) && array(value.receipts),
    ),
    signal,
  ) as Promise<RemovalResult>;
}

export function restoreDocument(
  api: ApiClient,
  doc_id: string,
  body: { doc_version: string; reason: string },
  key: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/restore`,
    body,
    key,
    validator(document),
    signal,
  ) as Promise<DocumentView>;
}

export function getDocumentVersion(
  api: ApiClient,
  doc_id: string,
  version: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/versions/${encodeURIComponent(version)}`,
    signal,
    document,
  );
}

export function listVersions(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<VersionPage> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/versions`,
    signal,
    (value): value is VersionPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(
        (item) => record(item) && text(item.doc_version) && text(item.title),
      ) &&
      text(value.as_of),
  );
}

export function listChunks(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
  docVersion?: string | null,
): Promise<ChunkPage> {
  const search = query({ doc_version: docVersion });
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/chunks${search ? "?" + search : ""}`,
    signal,
    (value): value is ChunkPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(
        (item) =>
          record(item) &&
          text(item.chunk_id) &&
          text(item.text) &&
          record(item.locator),
      ) &&
      text(value.as_of),
  );
}

export function getIndex(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<IndexView> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/index`,
    signal,
    (value): value is IndexView =>
      record(value) && text(value.doc_id) && text(value.state),
  );
}

export function rebuildIndex(
  api: ApiClient,
  doc_id: string,
  body: { doc_version: string; profile_version?: string },
  key: string,
  signal: AbortSignal,
): Promise<IndexView> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/index`,
    body,
    key,
    validator(
      (value): value is IndexView =>
        record(value) && text(value.doc_id) && text(value.state),
    ),
    signal,
  ) as Promise<IndexView>;
}

export function getPermissions(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<PermissionView> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/permissions`,
    signal,
    (value): value is PermissionView =>
      record(value) &&
      text(value.doc_id) &&
      text(value.organization_scope) &&
      text(value.allowed_roles) &&
      typeof value.search_enabled === "boolean",
  );
}

export function updatePermissions(
  api: ApiClient,
  doc_id: string,
  body: {
    doc_version: string;
    organization_scope: string;
    allowed_roles: string;
    source_file: string;
    license: string;
    valid_from: string | null;
    valid_until: string | null;
    search_enabled: boolean;
    download_enabled: boolean;
  },
  key: string,
  signal: AbortSignal,
): Promise<PermissionView> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/permissions`,
    body,
    key,
    validator(
      (value): value is PermissionView =>
        record(value) && text(value.doc_id) && text(value.allowed_roles),
    ),
    signal,
  ) as Promise<PermissionView>;
}

export function listReferences(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<ReferencePage> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/references`,
    signal,
    (value): value is ReferencePage =>
      record(value) &&
      array(value.items) &&
      value.items.every(
        (item) =>
          record(item) &&
          text(item.reference_id) &&
          text(item.doc_version) &&
          text(item.checksum) &&
          typeof item.authorized === "boolean",
      ) &&
      text(value.as_of),
  );
}

export function getPipeline(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<PipelineView> {
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/pipeline`,
    signal,
    (value): value is PipelineView =>
      record(value) &&
      text(value.pipeline_id) &&
      text(value.doc_version) &&
      record(value.config) &&
      array(value.stages),
  );
}

export function savePipeline(
  api: ApiClient,
  doc_id: string,
  body: { doc_version: string; config: PipelineConfig },
  key: string,
  signal: AbortSignal,
): Promise<PipelineView> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/pipeline`,
    body,
    key,
    validator(
      (value): value is PipelineView =>
        record(value) && text(value.pipeline_id) && array(value.stages),
    ),
    signal,
  ) as Promise<PipelineView>;
}

export function listCompilations(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
  format?: PipelineFormat | null,
): Promise<CompilationPage> {
  const search = query({ format });
  return readJson(
    api,
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/compilations${search ? "?" + search : ""}`,
    signal,
    (value): value is CompilationPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(
        (item) =>
          record(item) &&
          text(item.compilation_id) &&
          text(item.content) &&
          text(item.checksum),
      ) &&
      text(value.as_of),
  );
}

export function compileDocument(
  api: ApiClient,
  doc_id: string,
  body: { doc_version: string; format: PipelineFormat },
  key: string,
  signal: AbortSignal,
): Promise<CompilationView> {
  return api.write(
    `/api/v1/knowledge/documents/${encodeURIComponent(doc_id)}/compile`,
    body,
    key,
    validator(
      (value): value is CompilationView =>
        record(value) &&
        text(value.compilation_id) &&
        text(value.format) &&
        text(value.content) &&
        text(value.checksum),
    ),
    signal,
  ) as Promise<CompilationView>;
}

type SubmissionFilters = {
  status?: string | null;
  category?: string | null;
  query?: string | null;
  cursor?: string | null;
  limit?: number;
};

export function listSubmissions(
  api: ApiClient,
  signal: AbortSignal,
  filters: SubmissionFilters = {},
): Promise<SubmissionPage> {
  const search = query({ ...filters });
  return readJson(
    api,
    `/api/v1/knowledge/submissions${search ? "?" + search : ""}`,
    signal,
    submissionListGuard,
  );
}

export function getSubmission(
  api: ApiClient,
  submission_id: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return readJson(
    api,
    `/api/v1/knowledge/submissions/${encodeURIComponent(submission_id)}`,
    signal,
    submission,
  );
}

export function withdrawSubmission(
  api: ApiClient,
  submission_id: string,
  body: { snapshot_version: string; reason: string },
  key: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.write(
    `/api/v1/knowledge/submissions/${encodeURIComponent(submission_id)}/withdraw`,
    body,
    key,
    validator(submission),
    signal,
  ) as Promise<SubmissionView>;
}

export function listReviewQueue(
  api: ApiClient,
  signal: AbortSignal,
  filters: SubmissionFilters = {},
): Promise<SubmissionPage> {
  const search = query({ ...filters });
  return readJson(
    api,
    `/api/v1/knowledge/review-queue${search ? "?" + search : ""}`,
    signal,
    submissionListGuard,
  );
}

export function getReview(
  api: ApiClient,
  submission_id: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return readJson(
    api,
    `/api/v1/knowledge/review-queue/${encodeURIComponent(submission_id)}`,
    signal,
    submission,
  );
}

export function reviewSubmission(
  api: ApiClient,
  submission_id: string,
  body: {
    snapshot_version: string;
    decision: "approve" | "return";
    reason: string;
    evidence_refs: string[];
  },
  key: string,
  signal: AbortSignal,
): Promise<SubmissionView> {
  return api.write(
    `/api/v1/knowledge/submissions/${encodeURIComponent(submission_id)}/review`,
    body,
    key,
    validator(submission),
    signal,
  ) as Promise<SubmissionView>;
}

export function listImports(
  api: ApiClient,
  signal: AbortSignal,
): Promise<ImportPage> {
  return readJson(
    api,
    "/api/v1/knowledge/imports",
    signal,
    (value): value is ImportPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(importRecord) &&
      text(value.as_of),
  );
}

export function getImport(
  api: ApiClient,
  import_id: string,
  signal: AbortSignal,
): Promise<ImportView> {
  return readJson(
    api,
    `/api/v1/knowledge/imports/${encodeURIComponent(import_id)}`,
    signal,
    importRecord,
  );
}

export function createImport(
  api: ApiClient,
  body: {
    collection: string;
    source_type: string;
    source_ref: string;
    source_version: string;
    owner_label: string;
    organization_scope: string;
    license: string;
    region: string;
    file_name: string;
    media_type: string;
    content?: string | null;
    content_base64?: string | null;
  },
  key: string,
  signal: AbortSignal,
): Promise<ImportView> {
  return api.write(
    "/api/v1/knowledge/imports",
    body,
    key,
    validator(importRecord),
    signal,
  ) as Promise<ImportView>;
}

export function listParseTasks(
  api: ApiClient,
  import_id: string,
  signal: AbortSignal,
): Promise<ParseTaskPage> {
  return readJson(
    api,
    `/api/v1/knowledge/imports/${encodeURIComponent(import_id)}/parse-tasks`,
    signal,
    (value): value is ParseTaskPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(parseTask) &&
      text(value.as_of),
  );
}

export function startParse(
  api: ApiClient,
  import_id: string,
  body: { parser: string },
  key: string,
  signal: AbortSignal,
): Promise<ParseTaskView> {
  return api.write(
    `/api/v1/knowledge/imports/${encodeURIComponent(import_id)}/parse`,
    body,
    key,
    validator(parseTask),
    signal,
  ) as Promise<ParseTaskView>;
}

export function cancelParse(
  api: ApiClient,
  task_id: string,
  key: string,
  signal: AbortSignal,
): Promise<ParseTaskView> {
  return api.write(
    `/api/v1/knowledge/parse-tasks/${encodeURIComponent(task_id)}/cancel`,
    {},
    key,
    validator(parseTask),
    signal,
  ) as Promise<ParseTaskView>;
}

export function reviewExtraction(
  api: ApiClient,
  import_id: string,
  body: { fields: ParseTaskView["fields"]; confirmed: boolean },
  key: string,
  signal: AbortSignal,
): Promise<ImportView> {
  return api.write(
    `/api/v1/knowledge/imports/${encodeURIComponent(import_id)}/extraction`,
    body,
    key,
    validator(importRecord),
    signal,
  ) as Promise<ImportView>;
}

export function promoteImport(
  api: ApiClient,
  import_id: string,
  body: {
    scope: KnowledgeScope;
    folder: string;
    department_label?: string;
    classification?: string;
    allowed_roles?: string;
  },
  key: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return api.write(
    `/api/v1/knowledge/imports/${encodeURIComponent(import_id)}/document`,
    body,
    key,
    validator(document),
    signal,
  ) as Promise<DocumentView>;
}

export function listConflicts(
  api: ApiClient,
  signal: AbortSignal,
): Promise<ConflictPage> {
  return readJson(
    api,
    "/api/v1/knowledge/conflicts",
    signal,
    (value): value is ConflictPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(
        (item) => record(item) && text(item.conflict_id) && text(item.status),
      ) &&
      text(value.as_of),
  );
}

export function resolveConflict(
  api: ApiClient,
  conflict_id: string,
  body: { resolution: "DraftKept" | "PublishedKept"; reason: string },
  key: string,
  signal: AbortSignal,
): Promise<ConflictView> {
  return api.write(
    `/api/v1/knowledge/conflicts/${encodeURIComponent(conflict_id)}/resolve`,
    body,
    key,
    validator(
      (value): value is ConflictView =>
        record(value) && text(value.conflict_id) && text(value.status),
    ),
    signal,
  ) as Promise<ConflictView>;
}

export function addFavorite(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return api.write(
    "/api/v1/knowledge/favorites",
    { doc_id },
    `favorite-${doc_id}`,
    validator(document),
    signal,
  ) as Promise<DocumentView>;
}

export function removeFavorite(
  api: ApiClient,
  doc_id: string,
  signal: AbortSignal,
): Promise<DocumentView> {
  return api.write(
    `/api/v1/knowledge/favorites/${encodeURIComponent(doc_id)}/remove`,
    {},
    `unfavorite-${doc_id}`,
    validator(document),
    signal,
  ) as Promise<DocumentView>;
}
