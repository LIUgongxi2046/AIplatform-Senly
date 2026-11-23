import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface SourceView {
  source_id: string;
  name: string;
  kind: string;
  kind_label: string;
  system: string;
  owner_name: string;
  scope: string;
  frequency: string;
  watermark_field: string;
  key_fields: string[];
  license: string;
  api_id: string;
  credential_ref: string;
  schema_version: string;
  last_batch_id: string | null;
  status: string;
  status_label: string;
  read_count: number;
  rejected_count: number;
  validation_state: string;
  validation_label: string;
  validated_at: string | null;
  updated_at: string;
  version: string;
  can_configure: boolean;
}

export interface SourcePage {
  items: SourceView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface SourceSummaryView {
  counts: Record<string, number>;
  total: number;
  incremental_batches: number;
  quarantined_rows: number;
  pending_changes: number;
  as_of: string;
}

export interface SourcePatchInput {
  name: string;
  kind: string;
  license: string;
  api_id: string;
  credential_ref: string;
  owner_name: string;
  scope: string;
  frequency: string;
}

export interface QualityRuleView {
  source_id: string;
  frequency: string;
  watermark_field: string;
  key_fields: string[];
  null_ratio_limit: string;
  duplicate_ratio_limit: string;
  maximum_age_seconds: number;
  maximum_age_label: string;
  deletion_policy: string;
  updated_at: string;
  updated_by: string;
  version: string;
}

export interface QualityRuleInput {
  frequency: string;
  watermark_field: string;
  key_fields: string;
  null_ratio_limit: string;
  duplicate_ratio_limit: string;
  maximum_age_seconds: number;
  deletion_policy: string;
}

export interface BatchStepView {
  label: string;
  detail: string;
  state: string;
}

export interface BatchEvidenceView {
  rule: string;
  target: string;
  expected: string;
  handling: string;
  state: string;
}

export interface BatchRejectionView {
  rejection_id: string;
  subject: string;
  field: string;
  handling: string;
  state: string;
}

export interface SyncBatchView {
  batch_id: string;
  source_id: string;
  source_name: string;
  source_protocol: string;
  source_schema: string;
  source_owner: string;
  mode: string;
  read: number;
  accepted: number;
  quarantined: number;
  deduplicated: number;
  status: string;
  status_label: string;
  started_at: string;
  finished_at: string;
  watermark: string;
  reason: string;
  run_id: string | null;
  parent_batch_id: string | null;
  counts_reconciled: boolean;
  steps: BatchStepView[];
  evidence: BatchEvidenceView[];
  rejections: BatchRejectionView[];
  version: string;
}

export interface SyncBatchPage {
  items: SyncBatchView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
  reconciliation: string;
}

export interface ConsumerView {
  consumer_id: string;
  name: string;
  kind: string;
  revision: string;
  owner_name: string;
  open_work_ref: string | null;
  impact: string;
}

export interface StructureChangeView {
  change_id: string;
  source_id: string;
  field: string;
  change: string;
  compatibility: string;
  impact: string;
  batch_id: string;
  status: string;
}

export interface SourceDependencyView {
  source: SourceView;
  consumers: ConsumerView[];
  changes: StructureChangeView[];
  batches: SyncBatchView[];
  as_of: string;
}

export interface LineageNodeView {
  node_id: string;
  label: string;
  kind: string;
  detail: string;
  status: string;
}

export interface LineageEdgeView {
  source: string;
  target: string;
  label: string;
  cardinality: string;
  constraint: string;
}

export interface LineageInstanceView {
  relation: string;
  subject: string;
  object: string;
  constraint: string;
  impact: string;
}

export interface LineageView {
  nodes: LineageNodeView[];
  edges: LineageEdgeView[];
  instances: LineageInstanceView[];
  changes: StructureChangeView[];
  as_of: string;
}

export interface TableFieldView {
  name: string;
  type: string;
  required: boolean;
  description: string;
}

export interface AppTableView {
  table_id: string;
  name: string;
  owner_name: string;
  scope: string;
  source_id: string;
  source_name: string;
  version: string;
  record_count: number;
  field_count: number;
  primary_key: string;
  row_policy: string;
  fields: TableFieldView[];
  updated_at: string;
}

export interface AppTablePage {
  items: AppTableView[];
  as_of: string;
}

export interface RecordView {
  record_id: string;
  table_id: string;
  values: Record<string, string>;
  status: string;
  source_version: string;
  version: string;
  updated_at: string;
}

export interface RecordPage {
  items: RecordView[];
  total: number;
  as_of: string;
  fields: TableFieldView[];
}

export interface RecordPatchInput {
  values: Record<string, string>;
  status: string;
}

export interface StructureCandidateInput {
  primary_key: string;
  row_policy: string;
  field_definitions: string;
}

export interface StructureCandidateView {
  candidate_id: string;
  table_id: string;
  primary_key: string;
  row_policy: string;
  field_definitions: string;
  created_at: string;
  created_by: string;
  version: string;
}

export interface RecoveryRunView {
  run_id: string;
  purpose: string;
  execution_status: string;
  business_state: string;
  started_at: string;
}

export interface RecoveryRecordView {
  recovery_id: string;
  run_id: string;
  task_title: string;
  execution_status: string;
  business_status: string;
  decision: string;
  decision_label: string;
  reason: string;
  checked: boolean;
  created_at: string;
  created_by: string;
}

export interface RecoveryPage {
  runs: RecoveryRunView[];
  records: RecoveryRecordView[];
  as_of: string;
}

export interface RecoveryCreateInput {
  run_id: string;
  decision: string;
  reason: string;
  checked: boolean;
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

function numberValue(value: unknown): boolean {
  return typeof value === "number";
}

function booleanValue(value: unknown): boolean {
  return typeof value === "boolean";
}

function list(value: unknown, check: (item: unknown) => boolean): boolean {
  return Array.isArray(value) && value.every(check);
}

function recordMap(value: unknown): boolean {
  return isRecord(value) && Object.values(value).every((item) => text(item));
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

const sourceView = validated<SourceView>(
  (value) =>
    isRecord(value) &&
    text(value.source_id) &&
    text(value.name) &&
    text(value.kind) &&
    text(value.kind_label) &&
    text(value.system) &&
    text(value.owner_name) &&
    text(value.scope) &&
    text(value.frequency) &&
    text(value.watermark_field) &&
    list(value.key_fields, text) &&
    text(value.license) &&
    text(value.api_id) &&
    text(value.credential_ref) &&
    text(value.schema_version) &&
    nullableText(value.last_batch_id) &&
    text(value.status) &&
    text(value.status_label) &&
    numberValue(value.read_count) &&
    numberValue(value.rejected_count) &&
    text(value.validation_state) &&
    text(value.validation_label) &&
    nullableText(value.validated_at) &&
    text(value.updated_at) &&
    text(value.version) &&
    booleanValue(value.can_configure),
);

const sourcePage = validated<SourcePage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => sourceView(item)) &&
    nullableText(value.next_cursor) &&
    numberValue(value.total) &&
    text(value.as_of),
);

const sourceSummary = validated<SourceSummaryView>(
  (value) =>
    isRecord(value) &&
    isRecord(value.counts) &&
    Object.values(value.counts).every((item) => numberValue(item)) &&
    numberValue(value.total) &&
    numberValue(value.incremental_batches) &&
    numberValue(value.quarantined_rows) &&
    numberValue(value.pending_changes) &&
    text(value.as_of),
);

const qualityRuleView = validated<QualityRuleView>(
  (value) =>
    isRecord(value) &&
    text(value.source_id) &&
    text(value.frequency) &&
    text(value.watermark_field) &&
    list(value.key_fields, text) &&
    text(value.null_ratio_limit) &&
    text(value.duplicate_ratio_limit) &&
    numberValue(value.maximum_age_seconds) &&
    text(value.maximum_age_label) &&
    text(value.deletion_policy) &&
    text(value.updated_at) &&
    text(value.updated_by) &&
    text(value.version),
);

const batchStepView = validated<BatchStepView>(
  (value) =>
    isRecord(value) && text(value.label) && text(value.detail) && text(value.state),
);

const batchEvidenceView = validated<BatchEvidenceView>(
  (value) =>
    isRecord(value) &&
    text(value.rule) &&
    text(value.target) &&
    text(value.expected) &&
    text(value.handling) &&
    text(value.state),
);

const batchRejectionView = validated<BatchRejectionView>(
  (value) =>
    isRecord(value) &&
    text(value.rejection_id) &&
    text(value.subject) &&
    text(value.field) &&
    text(value.handling) &&
    text(value.state),
);

const syncBatchView = validated<SyncBatchView>(
  (value) =>
    isRecord(value) &&
    text(value.batch_id) &&
    text(value.source_id) &&
    text(value.source_name) &&
    text(value.source_protocol) &&
    text(value.source_schema) &&
    text(value.source_owner) &&
    text(value.mode) &&
    numberValue(value.read) &&
    numberValue(value.accepted) &&
    numberValue(value.quarantined) &&
    numberValue(value.deduplicated) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.started_at) &&
    text(value.finished_at) &&
    text(value.watermark) &&
    text(value.reason) &&
    nullableText(value.run_id) &&
    nullableText(value.parent_batch_id) &&
    booleanValue(value.counts_reconciled) &&
    list(value.steps, (item) => batchStepView(item)) &&
    list(value.evidence, (item) => batchEvidenceView(item)) &&
    list(value.rejections, (item) => batchRejectionView(item)) &&
    text(value.version),
);

const syncBatchPage = validated<SyncBatchPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => syncBatchView(item)) &&
    nullableText(value.next_cursor) &&
    numberValue(value.total) &&
    text(value.as_of) &&
    text(value.reconciliation),
);

const consumerView = validated<ConsumerView>(
  (value) =>
    isRecord(value) &&
    text(value.consumer_id) &&
    text(value.name) &&
    text(value.kind) &&
    text(value.revision) &&
    text(value.owner_name) &&
    nullableText(value.open_work_ref) &&
    text(value.impact),
);

const structureChangeView = validated<StructureChangeView>(
  (value) =>
    isRecord(value) &&
    text(value.change_id) &&
    text(value.source_id) &&
    text(value.field) &&
    text(value.change) &&
    text(value.compatibility) &&
    text(value.impact) &&
    text(value.batch_id) &&
    text(value.status),
);

const sourceDependencyView = validated<SourceDependencyView>(
  (value) =>
    isRecord(value) &&
    sourceView(value.source) &&
    list(value.consumers, (item) => consumerView(item)) &&
    list(value.changes, (item) => structureChangeView(item)) &&
    list(value.batches, (item) => syncBatchView(item)) &&
    text(value.as_of),
);

const lineageNodeView = validated<LineageNodeView>(
  (value) =>
    isRecord(value) &&
    text(value.node_id) &&
    text(value.label) &&
    text(value.kind) &&
    text(value.detail) &&
    text(value.status),
);

const lineageEdgeView = validated<LineageEdgeView>(
  (value) =>
    isRecord(value) &&
    text(value.source) &&
    text(value.target) &&
    text(value.label) &&
    text(value.cardinality) &&
    text(value.constraint),
);

const lineageInstanceView = validated<LineageInstanceView>(
  (value) =>
    isRecord(value) &&
    text(value.relation) &&
    text(value.subject) &&
    text(value.object) &&
    text(value.constraint) &&
    text(value.impact),
);

const lineageView = validated<LineageView>(
  (value) =>
    isRecord(value) &&
    list(value.nodes, (item) => lineageNodeView(item)) &&
    list(value.edges, (item) => lineageEdgeView(item)) &&
    list(value.instances, (item) => lineageInstanceView(item)) &&
    list(value.changes, (item) => structureChangeView(item)) &&
    text(value.as_of),
);

const tableFieldView = validated<TableFieldView>(
  (value) =>
    isRecord(value) &&
    text(value.name) &&
    text(value.type) &&
    booleanValue(value.required) &&
    text(value.description),
);

const appTableView = validated<AppTableView>(
  (value) =>
    isRecord(value) &&
    text(value.table_id) &&
    text(value.name) &&
    text(value.owner_name) &&
    text(value.scope) &&
    text(value.source_id) &&
    text(value.source_name) &&
    text(value.version) &&
    numberValue(value.record_count) &&
    numberValue(value.field_count) &&
    text(value.primary_key) &&
    text(value.row_policy) &&
    list(value.fields, (item) => tableFieldView(item)) &&
    text(value.updated_at),
);

const appTablePage = validated<AppTablePage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => appTableView(item)) &&
    text(value.as_of),
);

const recordView = validated<RecordView>(
  (value) =>
    isRecord(value) &&
    text(value.record_id) &&
    text(value.table_id) &&
    recordMap(value.values) &&
    text(value.status) &&
    text(value.source_version) &&
    text(value.version) &&
    text(value.updated_at),
);

const recordPage = validated<RecordPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => recordView(item)) &&
    numberValue(value.total) &&
    text(value.as_of) &&
    list(value.fields, (item) => tableFieldView(item)),
);

const structureCandidateView = validated<StructureCandidateView>(
  (value) =>
    isRecord(value) &&
    text(value.candidate_id) &&
    text(value.table_id) &&
    text(value.primary_key) &&
    text(value.row_policy) &&
    text(value.field_definitions) &&
    text(value.created_at) &&
    text(value.created_by) &&
    text(value.version),
);

const recoveryRunView = validated<RecoveryRunView>(
  (value) =>
    isRecord(value) &&
    text(value.run_id) &&
    text(value.purpose) &&
    text(value.execution_status) &&
    text(value.business_state) &&
    text(value.started_at),
);

const recoveryRecordView = validated<RecoveryRecordView>(
  (value) =>
    isRecord(value) &&
    text(value.recovery_id) &&
    text(value.run_id) &&
    text(value.task_title) &&
    text(value.execution_status) &&
    text(value.business_status) &&
    text(value.decision) &&
    text(value.decision_label) &&
    text(value.reason) &&
    booleanValue(value.checked) &&
    text(value.created_at) &&
    text(value.created_by),
);

const recoveryPage = validated<RecoveryPage>(
  (value) =>
    isRecord(value) &&
    list(value.runs, (item) => recoveryRunView(item)) &&
    list(value.records, (item) => recoveryRecordView(item)) &&
    text(value.as_of),
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listSources(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<SourcePage> {
  return api.read(
    `/api/v1/data/sources?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 50,
    })}`,
    sourcePage,
    signal,
  );
}

export function getSourceSummary(
  api: ApiClient,
  signal: AbortSignal,
): Promise<SourceSummaryView> {
  return api.read("/api/v1/data/sources/summary", sourceSummary, signal);
}

export function getSource(
  api: ApiClient,
  sourceId: string,
  signal: AbortSignal,
): Promise<SourceView> {
  return api.read(
    `/api/v1/data/sources/${encodeURIComponent(sourceId)}`,
    sourceView,
    signal,
  );
}

export function updateSource(
  api: ApiClient,
  sourceId: string,
  body: SourcePatchInput,
  key: string,
  currentVersion: string,
  signal: AbortSignal,
): Promise<SourceView> {
  return api.patchVersioned(
    `/api/v1/data/sources/${encodeURIComponent(sourceId)}`,
    body,
    key,
    currentVersion,
    sourceView,
    signal,
  );
}

export function validateSource(
  api: ApiClient,
  sourceId: string,
  key: string,
  signal: AbortSignal,
): Promise<SourceView> {
  return api.write(
    `/api/v1/data/sources/${encodeURIComponent(sourceId)}/validate`,
    {},
    key,
    sourceView,
    signal,
  );
}

export function getQualityRule(
  api: ApiClient,
  sourceId: string,
  signal: AbortSignal,
): Promise<QualityRuleView> {
  return api.read(
    `/api/v1/data/sources/${encodeURIComponent(sourceId)}/quality-rule`,
    qualityRuleView,
    signal,
  );
}

export function saveQualityRule(
  api: ApiClient,
  sourceId: string,
  body: QualityRuleInput,
  key: string,
  currentVersion: string,
  signal: AbortSignal,
): Promise<QualityRuleView> {
  return api.writeVersioned(
    `/api/v1/data/sources/${encodeURIComponent(sourceId)}/quality-rule`,
    body,
    key,
    currentVersion,
    qualityRuleView,
    signal,
  );
}

export function listBatches(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    source_id?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<SyncBatchPage> {
  return api.read(
    `/api/v1/data/batches?${search({
      status: input.status,
      query: input.query,
      source_id: input.source_id,
      cursor: input.cursor,
      limit: input.limit ?? 50,
    })}`,
    syncBatchPage,
    signal,
  );
}

export function getBatch(
  api: ApiClient,
  batchId: string,
  signal: AbortSignal,
): Promise<SyncBatchView> {
  return api.read(
    `/api/v1/data/batches/${encodeURIComponent(batchId)}`,
    syncBatchView,
    signal,
  );
}

export function getSourceDependencies(
  api: ApiClient,
  sourceId: string,
  signal: AbortSignal,
): Promise<SourceDependencyView> {
  return api.read(
    `/api/v1/data/sources/${encodeURIComponent(sourceId)}/dependencies`,
    sourceDependencyView,
    signal,
  );
}

export function getLineage(
  api: ApiClient,
  signal: AbortSignal,
): Promise<LineageView> {
  return api.read("/api/v1/data/lineage", lineageView, signal);
}

export function listTables(
  api: ApiClient,
  signal: AbortSignal,
): Promise<AppTablePage> {
  return api.read("/api/v1/data/tables", appTablePage, signal);
}

export function getTable(
  api: ApiClient,
  tableId: string,
  signal: AbortSignal,
): Promise<AppTableView> {
  return api.read(
    `/api/v1/data/tables/${encodeURIComponent(tableId)}`,
    appTableView,
    signal,
  );
}

export function listRecords(
  api: ApiClient,
  tableId: string,
  signal: AbortSignal,
): Promise<RecordPage> {
  return api.read(
    `/api/v1/data/tables/${encodeURIComponent(tableId)}/records`,
    recordPage,
    signal,
  );
}

export function updateRecord(
  api: ApiClient,
  tableId: string,
  recordId: string,
  body: RecordPatchInput,
  key: string,
  currentVersion: string,
  signal: AbortSignal,
): Promise<RecordView> {
  return api.patchVersioned(
    `/api/v1/data/tables/${encodeURIComponent(tableId)}/records/${encodeURIComponent(recordId)}`,
    body,
    key,
    currentVersion,
    recordView,
    signal,
  );
}

export function saveStructureCandidate(
  api: ApiClient,
  tableId: string,
  body: StructureCandidateInput,
  key: string,
  signal: AbortSignal,
): Promise<StructureCandidateView> {
  return api.write(
    `/api/v1/data/tables/${encodeURIComponent(tableId)}/structure-candidates`,
    body,
    key,
    structureCandidateView,
    signal,
  );
}

export function getRecovery(
  api: ApiClient,
  runId: string | null,
  signal: AbortSignal,
): Promise<RecoveryPage> {
  return api.read(
    `/api/v1/data/recovery?${search({ run_id: runId ?? undefined })}`,
    recoveryPage,
    signal,
  );
}

export function createRecovery(
  api: ApiClient,
  body: RecoveryCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<RecoveryRecordView> {
  return api.write("/api/v1/data/recovery", body, key, recoveryRecordView, signal);
}
