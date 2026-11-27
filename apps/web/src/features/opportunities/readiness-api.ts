import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type ReadinessCheckKind =
  | "ACCOUNT_ENVIRONMENT"
  | "DATA_LICENSE"
  | "INTERFACE"
  | "BUSINESS_BASELINE"
  | "REAL_SAMPLES"
  | "ACCEPTANCE_THRESHOLDS"
  | "SUPPORT_PERSONNEL"
  | "BUSINESS_RECEIVER"
  | "COMMITTED_RESOURCES";

export type ReadinessCheckStatus =
  | "MISSING"
  | "VERIFYING"
  | "SATISFIED"
  | "FAILED"
  | "STALE";

export type ReadinessDecision =
  | "PENDING_EVIDENCE"
  | "PENDING_REVIEW"
  | "APPROVED"
  | "REJECTED";

export interface FiveElements {
  user_type: string | null;
  interface: string | null;
  decision: string | null;
  decision_inputs: string[] | null;
  action: string | null;
}

export interface DiagnosticFinding {
  state: "Known" | "Unknown";
  finding: string | null;
  evidence_refs: string[];
}

export interface UseCaseDiagnosis {
  personnel: DiagnosticFinding;
  collaboration: DiagnosticFinding;
  technology: DiagnosticFinding;
}

export interface UseCaseDefinition {
  five_elements: FiveElements;
  trigger: string;
  process_ref: string | null;
  exception_rules_ref: string | null;
  final_receiver_id: string | null;
  business_completion_ref: string | null;
  diagnosis: UseCaseDiagnosis | null;
  baseline_ref: string | null;
  sample_dataset_ref: string | null;
  acceptance_scope_ref: string | null;
  responsibility_ref: string | null;
  resource_plan_ref: string | null;
  dev_maintainer: string | null;
  receiver_scope: string | null;
  monthly_budget_yuan: string | number | null;
  budget_basis: string | null;
  evidence_ref: string | null;
  notes: string | null;
}

export interface UseCaseCreateInput {
  opportunity_id: string;
  scene_code: string | null;
  title: string;
  owner_id: string;
  scope_ref: string;
  definition: UseCaseDefinition;
}

export interface UseCasePatchInput {
  scene_code?: string | null;
  title?: string | null;
  owner_id?: string | null;
  scope_ref?: string | null;
  definition?: UseCaseDefinition | null;
}

export interface UseCaseView {
  environment_id: string;
  organization_id: string;
  use_case_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  opportunity_id: string;
  scene_code: string | null;
  title: string;
  owner_id: string;
  owner_name: string;
  scope_ref: string;
  status: string;
  status_label: string;
  definition: UseCaseDefinition;
  readiness_ref: string | null;
  decision_ref: string | null;
  exit_request_ref: string | null;
}

export interface UseCasePage {
  items: UseCaseView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ReadinessCheckInput {
  kind: ReadinessCheckKind;
  evidence_refs: string[];
  owner_id?: string | null;
  expires_at?: string | null;
  reason?: string | null;
  status?: ReadinessCheckStatus | null;
}

export interface ReadinessCheckResult {
  kind: ReadinessCheckKind;
  kind_label: string;
  status: ReadinessCheckStatus;
  evidence_refs: string[];
  owner_id: string | null;
  checked_at: string | null;
  expires_at: string | null;
  reason: string;
}

export interface ReadinessCreateInput {
  use_case_id: string;
  revision: string;
  owner_id: string;
  scope_ref: string;
  evidence_ref: string;
  checks: ReadinessCheckInput[];
  scope_version_label?: string | null;
  valid_until?: string | null;
}

export interface ReadinessPatchInput {
  owner_id?: string | null;
  scope_ref?: string | null;
  evidence_ref?: string | null;
  checks?: ReadinessCheckInput[] | null;
  scope_version_label?: string | null;
  valid_until?: string | null;
}

export interface ReadinessView {
  environment_id: string;
  organization_id: string;
  readiness_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  use_case_id: string;
  revision: string;
  owner_id: string;
  owner_name: string;
  scope_ref: string;
  evidence_ref: string;
  checks: ReadinessCheckResult[];
  decision: ReadinessDecision;
  decision_label: string;
  decision_ref: string | null;
  effective: boolean;
  valid_until: string | null;
  scope_version_label: string | null;
  reason: string | null;
  missing_conditions: string[];
  exit_request_ref: string | null;
}

export interface ReadinessPage {
  items: ReadinessView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface PlanningReviewInput {
  decision: "CONTINUE" | "REQUEST_CHANGES" | "DEFER" | "REJECT";
  evidence_refs: string[];
  owner_id: string;
  scope_ref: string;
  reason: string;
}

export interface PlanningApproveInput {
  readiness_ref?: string | null;
  readiness_revision?: string | null;
  evidence_refs: string[];
  owner_id: string;
  scope_ref: string;
  reason: string;
  scope_version_label?: string | null;
  valid_until?: string | null;
}

export interface ResourceDecisionInput {
  affected_use_case_ids: string[];
  decision_type: string;
  allocation_summary: string;
  reason: string;
  evidence_refs: string[];
}

export interface ResourceDecisionView {
  environment_id: string;
  organization_id: string;
  decision_id: string;
  use_case_id: string;
  affected_use_case_ids: string[];
  decision_type: string;
  allocation_summary: string;
  reason: string;
  evidence_refs: string[];
  decided_by: string;
  decided_by_name: string;
  decided_at: string;
}

export interface ResourceDecisionPage {
  items: ResourceDecisionView[];
  total: number;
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

const useCaseView = validated<UseCaseView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.use_case_id) &&
    text(value.version) &&
    text(value.created_at) &&
    text(value.updated_at) &&
    text(value.opportunity_id) &&
    nullableText(value.scene_code) &&
    text(value.title) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.scope_ref) &&
    text(value.status) &&
    text(value.status_label) &&
    isRecord(value.definition),
);

const useCasePage = validated<UseCasePage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => useCaseView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const readinessCheckResult = (value: unknown): boolean =>
  isRecord(value) &&
  text(value.kind) &&
  text(value.kind_label) &&
  text(value.status) &&
  list(value.evidence_refs, text) &&
  nullableText(value.owner_id) &&
  nullableText(value.checked_at) &&
  nullableText(value.expires_at) &&
  text(value.reason);

const readinessView = validated<ReadinessView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.readiness_id) &&
    text(value.version) &&
    text(value.use_case_id) &&
    text(value.revision) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.scope_ref) &&
    text(value.evidence_ref) &&
    list(value.checks, readinessCheckResult) &&
    text(value.decision) &&
    text(value.decision_label) &&
    typeof value.effective === "boolean" &&
    list(value.missing_conditions, text),
);

const readinessPage = validated<ReadinessPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => readinessView(item)) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const resourceDecisionView = validated<ResourceDecisionView>(
  (value) =>
    isRecord(value) &&
    text(value.decision_id) &&
    text(value.use_case_id) &&
    list(value.affected_use_case_ids, text) &&
    text(value.decision_type) &&
    text(value.allocation_summary) &&
    text(value.reason) &&
    list(value.evidence_refs, text) &&
    text(value.decided_by) &&
    text(value.decided_by_name) &&
    text(value.decided_at),
);

const resourceDecisionPage = validated<ResourceDecisionPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, (item) => resourceDecisionView(item)) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

function buildSearch(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export function listUseCases(
  api: ApiClient,
  query: {
    opportunity_id?: string | undefined;
    status?: string | undefined;
    scene_code?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<UseCasePage> {
  return api.read(
    `/api/v1/use-cases${buildSearch({
      opportunity_id: query.opportunity_id,
      status: query.status,
      scene_code: query.scene_code,
      query: query.query,
      cursor: query.cursor,
      limit: query.limit ?? 50,
    })}`,
    useCasePage,
    signal,
  );
}

export function getUseCase(
  api: ApiClient,
  useCaseId: string,
  signal: AbortSignal,
): Promise<UseCaseView> {
  return api.read(
    `/api/v1/use-cases/${encodeURIComponent(useCaseId)}`,
    useCaseView,
    signal,
  );
}

export function createUseCase(
  api: ApiClient,
  body: UseCaseCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<UseCaseView> {
  return api.write("/api/v1/use-cases", body, key, useCaseView, signal);
}

export function patchUseCase(
  api: ApiClient,
  useCaseId: string,
  body: UseCasePatchInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<UseCaseView> {
  return api.patchVersioned(
    `/api/v1/use-cases/${encodeURIComponent(useCaseId)}`,
    body,
    key,
    version,
    useCaseView,
    signal,
  );
}

export function listResourceDecisions(
  api: ApiClient,
  useCaseId: string,
  signal: AbortSignal,
): Promise<ResourceDecisionPage> {
  return api.read(
    `/api/v1/use-cases/${encodeURIComponent(useCaseId)}/resource-decisions`,
    resourceDecisionPage,
    signal,
  );
}

export function createResourceDecision(
  api: ApiClient,
  useCaseId: string,
  body: ResourceDecisionInput,
  key: string,
  signal: AbortSignal,
): Promise<ResourceDecisionView> {
  return api.write(
    `/api/v1/use-cases/${encodeURIComponent(useCaseId)}/resource-decisions`,
    body,
    key,
    resourceDecisionView,
    signal,
  );
}

export function listReadiness(
  api: ApiClient,
  query: {
    use_case_id?: string | undefined;
    decision?: ReadinessDecision | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<ReadinessPage> {
  return api.read(
    `/api/v1/readiness${buildSearch({
      use_case_id: query.use_case_id,
      decision: query.decision,
      cursor: query.cursor,
      limit: query.limit ?? 50,
    })}`,
    readinessPage,
    signal,
  );
}

export function createReadiness(
  api: ApiClient,
  body: ReadinessCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ReadinessView> {
  return api.write("/api/v1/readiness", body, key, readinessView, signal);
}

export function reviewReadiness(
  api: ApiClient,
  readinessId: string,
  body: PlanningReviewInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ReadinessView> {
  return api.writeVersioned(
    `/api/v1/readiness/${encodeURIComponent(readinessId)}/review`,
    body,
    key,
    version,
    readinessView,
    signal,
  );
}

export function approveReadiness(
  api: ApiClient,
  readinessId: string,
  body: PlanningApproveInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ReadinessView> {
  return api.writeVersioned(
    `/api/v1/readiness/${encodeURIComponent(readinessId)}/approve`,
    body,
    key,
    version,
    readinessView,
    signal,
  );
}
