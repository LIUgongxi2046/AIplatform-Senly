import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type MetricStatus = "Draft" | "Published" | "Disabled";
export type MappingStatus = "PendingVerification" | "Verified" | "Published";

export interface MetricView {
  metric_id: string;
  version: string;
  name: string;
  identifier: string;
  formula: string;
  dimensions: string;
  unit: string;
  currency: string;
  time_boundary: string;
  timezone: string;
  owner_id: string;
  owner_name: string;
  source_ref: string;
  source_version: string;
  calculation_scope: string;
  status: MetricStatus;
  status_label: string;
  created_at: string;
  updated_at: string;
}

export interface MetricPage {
  items: MetricView[];
  next_cursor: string | null;
  total: number;
}

export interface DirectoryItemView {
  ref: string;
  kind: string;
  kind_label: string;
  name: string;
  identifier: string;
  unit: string;
  constraint_text: string;
  source_version: string;
  owner_name: string;
  version: string;
  status: string;
  status_label: string;
}

export interface DirectoryPage {
  items: DirectoryItemView[];
  next_cursor: string | null;
  total: number;
}

export interface MetricCreateInput {
  name: string;
  identifier: string;
  formula: string;
  dimensions: string;
  unit: string;
  currency: string;
  time_boundary: string;
  timezone: string;
  owner_id: string;
  owner_name: string;
  source_ref: string;
  source_version: string;
  calculation_scope: string;
}

export interface MappingView {
  mapping_id: string;
  version: string;
  name: string;
  identifier: string;
  source_id: string;
  unified_id: string;
  unit_rule: string;
  constraint_text: string;
  valid_from: string;
  valid_until: string | null;
  source_ref: string;
  source_version: string;
  status: MappingStatus;
  status_label: string;
  owner_id: string;
  owner_name: string;
  created_at: string;
  updated_at: string;
}

export interface MappingPage {
  items: MappingView[];
  next_cursor: string | null;
  total: number;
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

const metricView = validated<MetricView>(
  (value) =>
    isRecord(value) &&
    text(value.metric_id) &&
    text(value.version) &&
    text(value.name) &&
    text(value.identifier) &&
    text(value.formula) &&
    text(value.dimensions) &&
    text(value.unit) &&
    text(value.currency) &&
    text(value.time_boundary) &&
    text(value.timezone) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.source_ref) &&
    text(value.source_version) &&
    text(value.calculation_scope) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const metricPage = validated<MetricPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => metricView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number",
);

const directoryItem = validated<DirectoryItemView>(
  (value) =>
    isRecord(value) &&
    text(value.ref) &&
    text(value.kind) &&
    text(value.kind_label) &&
    text(value.name) &&
    text(value.identifier) &&
    text(value.unit) &&
    text(value.constraint_text) &&
    text(value.source_version) &&
    text(value.owner_name) &&
    text(value.version) &&
    text(value.status) &&
    text(value.status_label),
);

const directoryPage = validated<DirectoryPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => directoryItem(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number",
);

const mappingView = validated<MappingView>(
  (value) =>
    isRecord(value) &&
    text(value.mapping_id) &&
    text(value.version) &&
    text(value.name) &&
    text(value.identifier) &&
    text(value.source_id) &&
    text(value.unified_id) &&
    text(value.unit_rule) &&
    text(value.constraint_text) &&
    text(value.valid_from) &&
    nullableText(value.valid_until) &&
    text(value.source_ref) &&
    text(value.source_version) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const mappingPage = validated<MappingPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => mappingView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number",
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listDirectory(
  api: ApiClient,
  input: {
    query?: string | undefined;
    kind?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<DirectoryPage> {
  return api.read(
    `/api/v1/semantics/directory?${search({
      query: input.query,
      kind: input.kind,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    directoryPage,
    signal,
  );
}

export function listMetrics(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<MetricPage> {
  return api.read(
    `/api/v1/semantics/metrics?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    metricPage,
    signal,
  );
}

export function getMetric(
  api: ApiClient,
  metricId: string,
  signal: AbortSignal,
): Promise<MetricView> {
  return api.read(
    `/api/v1/semantics/metrics/${encodeURIComponent(metricId)}`,
    metricView,
    signal,
  );
}

export function createMetric(
  api: ApiClient,
  body: MetricCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<MetricView> {
  return api.write(
    "/api/v1/semantics/metrics",
    body,
    key,
    metricView,
    signal,
  );
}

export function updateMetric(
  api: ApiClient,
  metricId: string,
  body: MetricCreateInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<MetricView> {
  return api.patchVersioned(
    `/api/v1/semantics/metrics/${encodeURIComponent(metricId)}`,
    body,
    key,
    version,
    metricView,
    signal,
  );
}

export function publishMetric(
  api: ApiClient,
  metricId: string,
  reason: string,
  key: string,
  signal: AbortSignal,
): Promise<MetricView> {
  return api.write(
    `/api/v1/semantics/metrics/${encodeURIComponent(metricId)}/publish`,
    { reason },
    key,
    metricView,
    signal,
  );
}

export function disableMetric(
  api: ApiClient,
  metricId: string,
  reason: string,
  impactSnapshot: string,
  key: string,
  signal: AbortSignal,
): Promise<MetricView> {
  return api.write(
    `/api/v1/semantics/metrics/${encodeURIComponent(metricId)}/disable`,
    { reason, impact_snapshot: impactSnapshot },
    key,
    metricView,
    signal,
  );
}

export function listMappings(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<MappingPage> {
  return api.read(
    `/api/v1/semantics/object-mappings?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    mappingPage,
    signal,
  );
}
