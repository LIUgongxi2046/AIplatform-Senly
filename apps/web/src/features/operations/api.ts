import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface MetricValue {
  code: string;
  label: string;
  unit: string;
  precision: number;
  formula: string;
  source: string;
  value: string;
  numerator: string | null;
  denominator: string | null;
  delta: string | null;
  quality_state: string;
}

export interface MetricRanking {
  store_id: string;
  store_name: string;
  value: string;
  order_value: string;
  delta: string | null;
  status: string;
}

export interface MetricPoint {
  label: string;
  value: string;
}

export interface MetricStore {
  store_id: string;
  store_name: string;
}

export interface MetricReport {
  query_id: string;
  scope_label: string;
  store_ids: string[];
  from_date: string;
  to_date: string;
  data_as_of: string;
  source_version: string;
  metric_version: string;
  mapping_version: string;
  quality_state: string;
  quality_label: string;
  missing_reason: string | null;
  conclusion_allowed: boolean;
  stores: MetricStore[];
  metrics: MetricValue[];
  ranking: MetricRanking[];
  trend: MetricPoint[];
  can_create_issue: boolean;
}

export interface MetricDetail {
  query_id: string;
  metric_code: string;
  name: string;
  unit: string;
  precision: number;
  formula: string;
  dimensions: string[];
  metric_version: string;
  mapping_version: string;
  source: string;
  data_as_of: string;
  quality_state: string;
  quality_label: string;
  missing_reason: string | null;
  conclusion_allowed: boolean;
  values: MetricRanking[];
  trend: MetricPoint[];
}

export interface MetricQueryInput {
  metric_codes: string[];
  scope_label: string;
  store_ids: string[];
  from_date: string;
  to_date: string;
}

export interface AnalysisIssueInput {
  query_id: string;
  name: string;
  evidence_ref: string;
  hypothesis: string;
  owner_id: string;
  owner_name: string;
  due_date: string;
  metric_code: string;
  metric_version: string;
  priority: "高" | "中" | "低";
  scope: string;
  verification_materials: string[];
}

export interface AnalysisIssue {
  environment_id: string;
  organization_id: string;
  issue_id: string;
  issue_number: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  query_id: string;
  name: string;
  evidence_ref: string;
  hypothesis: string;
  owner_id: string;
  owner_name: string;
  due_date: string;
  metric_code: string;
  metric_version: string;
  priority: string;
  scope: string;
  verification_materials: string[];
  status: string;
  status_label: string;
  can_assign: boolean;
}

export interface AnalysisIssuePage {
  items: AnalysisIssue[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface MetricExplainView {
  query_id: string;
  metric_code: string;
  metric_name: string;
  metric_version: string;
  data_as_of: string;
  summary: string;
  drivers: string[];
  recommended_actions: string[];
  model_version: string;
  model_call_id: string | null;
  provider_request_id: string | null;
}

export interface InventoryException {
  environment_id: string;
  organization_id: string;
  case_id: string;
  case_number: string;
  version: string;
  sku: string;
  product_name: string;
  store_id: string;
  store_name: string;
  exception_type: string;
  current_stock: string;
  safety_stock: string;
  unit: string;
  batch: string;
  daily_sales: string;
  unit_price: string;
  data_as_of: string;
  source: string;
  source_version: string;
  rule_version: string;
  status: string;
  status_label: string;
  owner_id: string;
  owner_name: string;
  next_step: string;
  latest_recommendation_id: string | null;
  can_recommend: boolean;
}

export interface InventoryExceptionPage {
  items: InventoryException[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface InventorySummary {
  counts: Record<string, number>;
  total: number;
  low_stock: number;
  pending_recommendations: number;
  in_fulfillment: number;
  as_of: string;
}

export interface InventorySyncResult {
  synced: number;
  as_of: string;
  source_version: string;
}

export interface Recommendation {
  environment_id: string;
  organization_id: string;
  recommendation_id: string;
  case_id: string;
  version: string;
  revision: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  quantity: string;
  unit: string;
  basis: string;
  rule_version: string;
  snapshot_version: string;
  source_as_of: string;
  valid_until: string;
  status: string;
  status_label: string;
  modification_reason: string;
  confirmed_by: string | null;
  confirmed_name: string | null;
  confirmed_at: string | null;
  current_stock: string;
  safety_stock: string;
  can_confirm: boolean;
  can_apply: boolean;
}

export interface RecommendationPatchInput {
  quantity: string;
  reason: string;
  intent: "save" | "confirm";
}

export interface ApproverOption {
  approver_id: string;
  approver_name: string;
  position: string;
}

export interface ApprovalCreateInput {
  recommendation_id: string;
  recommendation_version: string;
  approver_id: string;
  approver_name: string;
  title?: string | null;
  valid_until: string;
  original_flow: string;
  reason: string;
}

export interface Approval {
  environment_id: string;
  organization_id: string;
  approval_id: string;
  case_id: string;
  recommendation_id: string;
  recommendation_revision: string;
  approval_number: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  quantity: string;
  unit: string;
  unit_price: string;
  amount: string;
  applicant_id: string;
  applicant_name: string;
  approver_id: string;
  approver_name: string;
  title?: string | null;
  original_flow: string;
  reason: string;
  valid_until: string;
  parameter_digest: string;
  status: string;
  status_label: string;
  decision: string | null;
  decision_reason: string | null;
  decided_at: string | null;
  decided_by: string | null;
  decided_name: string | null;
  authority_ref: string | null;
  external_ref: string;
  resource_check: string;
  submitted_at: string;
  timeliness: string;
  timeliness_label: string;
  can_decide: boolean;
  can_cancel: boolean;
  can_resubmit: boolean;
  current_stock: string;
  safety_stock: string;
  approved_quantity: string | null;
  case_number?: string | null;
  run_id?: string | null;
  wait_id?: string | null;
}

export interface Timeliness {
  environment_id: string;
  organization_id: string;
  approval_id: string;
  case_id: string;
  recommendation_id: string;
  state: string;
  label: string;
  description: string;
  approval_number: string;
  approved_quantity: string | null;
  current_stock: string;
  safety_stock: string;
  expires_at: string;
  parameter_digest: string;
  current_digest: string | null;
  recovery_route: string;
  can_resubmit: boolean;
  checked_at: string;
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

function list(value: unknown, check: (item: unknown) => boolean): boolean {
  return Array.isArray(value) && value.every(check);
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

function metricValue(value: unknown): boolean {
  return (
    isRecord(value) &&
    text(value.code) &&
    text(value.label) &&
    text(value.unit) &&
    typeof value.precision === "number" &&
    text(value.formula) &&
    text(value.source) &&
    text(value.value) &&
    nullableText(value.numerator) &&
    nullableText(value.denominator) &&
    nullableText(value.delta) &&
    text(value.quality_state)
  );
}

function metricRanking(value: unknown): boolean {
  return (
    isRecord(value) &&
    text(value.store_id) &&
    text(value.store_name) &&
    text(value.value) &&
    text(value.order_value) &&
    nullableText(value.delta) &&
    text(value.status)
  );
}

function metricPoint(value: unknown): boolean {
  return isRecord(value) && text(value.label) && text(value.value);
}

function metricStore(value: unknown): boolean {
  return isRecord(value) && text(value.store_id) && text(value.store_name);
}

const metricReport = validated<MetricReport>(
  (value) =>
    isRecord(value) &&
    text(value.query_id) &&
    text(value.scope_label) &&
    list(value.store_ids, text) &&
    text(value.from_date) &&
    text(value.to_date) &&
    text(value.data_as_of) &&
    text(value.source_version) &&
    text(value.metric_version) &&
    text(value.mapping_version) &&
    text(value.quality_state) &&
    text(value.quality_label) &&
    nullableText(value.missing_reason) &&
    typeof value.conclusion_allowed === "boolean" &&
    list(value.stores, metricStore) &&
    list(value.metrics, metricValue) &&
    list(value.ranking, metricRanking) &&
    list(value.trend, metricPoint) &&
    typeof value.can_create_issue === "boolean",
);

const metricDetail = validated<MetricDetail>(
  (value) =>
    isRecord(value) &&
    text(value.query_id) &&
    text(value.metric_code) &&
    text(value.name) &&
    text(value.unit) &&
    typeof value.precision === "number" &&
    text(value.formula) &&
    list(value.dimensions, text) &&
    text(value.metric_version) &&
    text(value.mapping_version) &&
    text(value.source) &&
    text(value.data_as_of) &&
    text(value.quality_state) &&
    text(value.quality_label) &&
    nullableText(value.missing_reason) &&
    typeof value.conclusion_allowed === "boolean" &&
    list(value.values, metricRanking) &&
    list(value.trend, metricPoint),
);

const analysisIssue = validated<AnalysisIssue>(
  (value) =>
    isRecord(value) &&
    text(value.issue_id) &&
    text(value.issue_number) &&
    text(value.version) &&
    text(value.query_id) &&
    text(value.name) &&
    text(value.evidence_ref) &&
    text(value.hypothesis) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.due_date) &&
    text(value.metric_code) &&
    text(value.metric_version) &&
    text(value.priority) &&
    text(value.scope) &&
    list(value.verification_materials, text) &&
    text(value.status) &&
    text(value.status_label),
);

const analysisIssuePage = validated<AnalysisIssuePage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => analysisIssue(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const metricExplainView = validated<MetricExplainView>(
  (value) =>
    isRecord(value) &&
    text(value.query_id) &&
    text(value.metric_code) &&
    text(value.metric_name) &&
    text(value.metric_version) &&
    text(value.data_as_of) &&
    text(value.summary) &&
    list(value.drivers, text) &&
    list(value.recommended_actions, text) &&
    text(value.model_version) &&
    nullableText(value.model_call_id) &&
    nullableText(value.provider_request_id),
);

function inventoryException(value: unknown): boolean {
  return (
    isRecord(value) &&
    text(value.case_id) &&
    text(value.case_number) &&
    text(value.version) &&
    text(value.sku) &&
    text(value.product_name) &&
    text(value.store_id) &&
    text(value.store_name) &&
    text(value.exception_type) &&
    text(value.current_stock) &&
    text(value.safety_stock) &&
    text(value.unit) &&
    text(value.batch) &&
    text(value.daily_sales) &&
    text(value.unit_price) &&
    text(value.data_as_of) &&
    text(value.source) &&
    text(value.source_version) &&
    text(value.rule_version) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.next_step) &&
    nullableText(value.latest_recommendation_id) &&
    typeof value.can_recommend === "boolean"
  );
}

const inventoryPage = validated<InventoryExceptionPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, inventoryException) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const inventorySummary = validated<InventorySummary>(
  (value) =>
    isRecord(value) &&
    isRecord(value.counts) &&
    Object.values(value.counts).every((item) => typeof item === "number") &&
    typeof value.total === "number" &&
    typeof value.low_stock === "number" &&
    typeof value.pending_recommendations === "number" &&
    typeof value.in_fulfillment === "number" &&
    text(value.as_of),
);

const recommendation = validated<Recommendation>(
  (value) =>
    isRecord(value) &&
    text(value.recommendation_id) &&
    text(value.case_id) &&
    text(value.version) &&
    text(value.revision) &&
    text(value.quantity) &&
    text(value.unit) &&
    text(value.basis) &&
    text(value.rule_version) &&
    text(value.snapshot_version) &&
    text(value.source_as_of) &&
    text(value.valid_until) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.modification_reason) &&
    nullableText(value.confirmed_by) &&
    nullableText(value.confirmed_name) &&
    nullableText(value.confirmed_at) &&
    text(value.current_stock) &&
    text(value.safety_stock) &&
    typeof value.can_confirm === "boolean" &&
    typeof value.can_apply === "boolean",
);

const approverOption = validated<ApproverOption>(
  (value) =>
    isRecord(value) &&
    text(value.approver_id) &&
    text(value.approver_name) &&
    text(value.position),
);

const approval = validated<Approval>(
  (value) =>
    isRecord(value) &&
    text(value.approval_id) &&
    text(value.case_id) &&
    text(value.recommendation_id) &&
    text(value.recommendation_revision) &&
    text(value.approval_number) &&
    text(value.version) &&
    text(value.quantity) &&
    text(value.unit) &&
    text(value.unit_price) &&
    text(value.amount) &&
    text(value.applicant_id) &&
    text(value.applicant_name) &&
    text(value.approver_id) &&
    text(value.approver_name) &&
    text(value.original_flow) &&
    text(value.reason) &&
    text(value.valid_until) &&
    text(value.parameter_digest) &&
    text(value.status) &&
    text(value.status_label) &&
    nullableText(value.decision) &&
    nullableText(value.decision_reason) &&
    nullableText(value.decided_at) &&
    nullableText(value.decided_by) &&
    nullableText(value.decided_name) &&
    nullableText(value.authority_ref) &&
    text(value.external_ref) &&
    text(value.resource_check) &&
    text(value.submitted_at) &&
    text(value.timeliness) &&
    text(value.timeliness_label) &&
    typeof value.can_decide === "boolean" &&
    typeof value.can_cancel === "boolean" &&
    typeof value.can_resubmit === "boolean" &&
    text(value.current_stock) &&
    text(value.safety_stock) &&
    nullableText(value.approved_quantity) &&
    (value.case_number === undefined || nullableText(value.case_number)) &&
    (value.run_id === undefined || nullableText(value.run_id)) &&
    (value.wait_id === undefined || nullableText(value.wait_id)) &&
    (value.title === undefined || nullableText(value.title)),
);

const timeliness = validated<Timeliness>(
  (value) =>
    isRecord(value) &&
    text(value.approval_id) &&
    text(value.case_id) &&
    text(value.recommendation_id) &&
    text(value.state) &&
    text(value.label) &&
    text(value.description) &&
    text(value.approval_number) &&
    nullableText(value.approved_quantity) &&
    text(value.current_stock) &&
    text(value.safety_stock) &&
    text(value.expires_at) &&
    text(value.parameter_digest) &&
    nullableText(value.current_digest) &&
    text(value.recovery_route) &&
    typeof value.can_resubmit === "boolean" &&
    text(value.checked_at),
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

export function queryMetrics(
  api: ApiClient,
  input: MetricQueryInput,
  signal: AbortSignal,
): Promise<MetricReport> {
  return api.write(
    "/api/v1/metrics/query",
    input,
    idempotencyKey("metric-query"),
    metricReport,
    signal,
  );
}

export function getMetric(
  api: ApiClient,
  code: string,
  queryId: string | undefined,
  signal: AbortSignal,
): Promise<MetricDetail> {
  return api.read(
    `/api/v1/metrics/${encodeURIComponent(code)}?${search({ query: queryId })}`,
    metricDetail,
    signal,
  );
}

export function createIssue(
  api: ApiClient,
  body: AnalysisIssueInput,
  key: string,
  signal: AbortSignal,
): Promise<AnalysisIssue> {
  return api.write("/api/v1/analysis/issues", body, key, analysisIssue, signal);
}

export function getIssue(
  api: ApiClient,
  issueId: string,
  signal: AbortSignal,
): Promise<AnalysisIssue> {
  return api.read(
    `/api/v1/analysis/issues/${encodeURIComponent(issueId)}`,
    analysisIssue,
    signal,
  );
}

export function listIssues(
  api: ApiClient,
  input: {
    status?: string | undefined;
    metric_code?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<AnalysisIssuePage> {
  const qs = search({
    status: input.status,
    metric_code: input.metric_code,
    query: input.query,
    cursor: input.cursor,
    limit: input.limit ?? 20,
  });
  return api.read(`/api/v1/analysis/issues?${qs}`, analysisIssuePage, signal);
}

export function explainMetric(
  api: ApiClient,
  input: { query_id: string; metric_code: string },
  signal: AbortSignal,
): Promise<MetricExplainView> {
  return api.write(
    "/api/v1/metrics/explain",
    input,
    idempotencyKey("metric-explain"),
    metricExplainView,
    signal,
  );
}

export function syncInventory(
  api: ApiClient,
  signal: AbortSignal,
): Promise<InventorySyncResult> {
  return api.write(
    "/api/v1/inventory/exceptions/sync",
    {},
    idempotencyKey("inventory-sync"),
    validated<InventorySyncResult>(
      (value) =>
        isRecord(value) &&
        typeof value.synced === "number" &&
        text(value.as_of) &&
        text(value.source_version),
    ),
    signal,
  );
}

export function listInventory(
  api: ApiClient,
  input: { status?: string | undefined; query?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<InventoryExceptionPage> {
  const query = search({
    status: input.status,
    query: input.query,
    cursor: input.cursor,
    limit: input.limit ?? 8,
  });
  return api.read(`/api/v1/inventory/exceptions?${query}`, inventoryPage, signal);
}

export function inventorySummaryOf(
  api: ApiClient,
  signal: AbortSignal,
): Promise<InventorySummary> {
  return api.read(
    "/api/v1/inventory/exceptions/summary",
    inventorySummary,
    signal,
  );
}

export function getInventory(
  api: ApiClient,
  caseId: string,
  signal: AbortSignal,
): Promise<InventoryException> {
  return api.read(
    `/api/v1/inventory/exceptions/${encodeURIComponent(caseId)}`,
    validated<InventoryException>(inventoryException),
    signal,
  );
}

export function createRecommendation(
  api: ApiClient,
  caseId: string,
  body: { reason?: string | undefined },
  key: string,
  signal: AbortSignal,
): Promise<Recommendation> {
  return api.write(
    `/api/v1/inventory/exceptions/${encodeURIComponent(caseId)}/recommendations`,
    body,
    key,
    recommendation,
    signal,
  );
}

export function getRecommendation(
  api: ApiClient,
  recommendationId: string,
  signal: AbortSignal,
): Promise<Recommendation> {
  return api.read(
    `/api/v1/inventory/recommendations/${encodeURIComponent(recommendationId)}`,
    recommendation,
    signal,
  );
}

export function patchRecommendation(
  api: ApiClient,
  recommendationId: string,
  body: RecommendationPatchInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<Recommendation> {
  return api.patchVersioned(
    `/api/v1/inventory/recommendations/${encodeURIComponent(recommendationId)}`,
    body,
    key,
    version,
    recommendation,
    signal,
  );
}

export function listApprovers(
  api: ApiClient,
  caseId: string,
  signal: AbortSignal,
): Promise<ApproverOption[]> {
  return api.read(
    `/api/v1/inventory/exceptions/${encodeURIComponent(caseId)}/approvers`,
    validated<ApproverOption[]>((value) => list(value, approverOption)),
    signal,
  );
}

export function createApproval(
  api: ApiClient,
  body: ApprovalCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<Approval> {
  return api.write(
    "/api/v1/inventory/approvals",
    body,
    key,
    approval,
    signal,
  );
}

export function getApproval(
  api: ApiClient,
  approvalId: string,
  signal: AbortSignal,
): Promise<Approval> {
  return api.read(
    `/api/v1/inventory/approvals/${encodeURIComponent(approvalId)}`,
    approval,
    signal,
  );
}

export function getTimeliness(
  api: ApiClient,
  approvalId: string,
  signal: AbortSignal,
): Promise<Timeliness> {
  return api.read(
    `/api/v1/inventory/approvals/${encodeURIComponent(approvalId)}/timeliness`,
    timeliness,
    signal,
  );
}

export function decideApproval(
  api: ApiClient,
  approvalId: string,
  body: { decision: "approve" | "reject"; reason: string; authority_ref: string },
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<Approval> {
  return api.writeVersioned(
    `/api/v1/inventory/approvals/${encodeURIComponent(approvalId)}/decisions`,
    body,
    key,
    version,
    approval,
    signal,
  );
}

export function cancelApproval(
  api: ApiClient,
  approvalId: string,
  body: { reason: string },
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<Approval> {
  return api.writeVersioned(
    `/api/v1/inventory/approvals/${encodeURIComponent(approvalId)}/cancel`,
    body,
    key,
    version,
    approval,
    signal,
  );
}
