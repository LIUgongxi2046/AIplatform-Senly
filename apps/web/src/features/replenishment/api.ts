import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface ForecastProfileView {
  profile_id: string;
  profile_code: string;
  service_status: string;
  reason: string;
  updated_at: string;
}

export interface PlanView {
  plan_id: string;
  plan_code: string;
  case_number: string;
  sku: string;
  product_name: string;
  store_id: string;
  store_name: string;
  unit: string;
  unit_price_cny: string;
  lead_time_days: number;
  daily_sales: string;
  current_stock: number;
  in_transit_stock: number;
  safety_stock: number;
  pack_size: number;
  min_order_qty: number;
  budget_limit_cny: string;
  recommended_qty: number;
  estimated_cost_cny: string;
  constraint_feasible: boolean;
  constraint_message: string;
  calculation_basis: string;
  stock_snapshot_version: number;
  baseline_version: string;
  adjustment_reason: string | null;
  status: string;
  status_label: string;
  adopted_approval_id: string | null;
  adopted_fulfillment_id: string | null;
  model_run_id: string | null;
  model_call_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface PlanPage {
  items: PlanView[];
  next_cursor: string | null;
  total: number;
}

export interface PlanCreateInput {
  case_number: string;
  sku: string;
  product_name: string;
  store_id: string;
  store_name: string;
  unit: string;
  unit_price_cny: string;
  lead_time_days: number;
  daily_sales: string;
  current_stock: number;
  in_transit_stock: number;
  safety_stock: number;
  pack_size: number;
  min_order_qty: number;
  budget_limit_cny: string;
  baseline_version: string;
  use_independent_forecast_service: boolean;
  use_model: boolean;
}

export interface PlanUpdateInput {
  recommended_qty: number;
  adjustment_reason: string;
  expected_snapshot_version: number;
}

export interface SnapshotRefreshInput {
  current_stock: number;
  in_transit_stock: number;
  lead_time_days?: number | null;
}

export interface PlanAdoptInput {
  expected_snapshot_version: number;
  approval_id?: string | null;
  note: string;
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

function num(value: unknown): boolean {
  return typeof value === "number";
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

const forecastProfileView = validated<ForecastProfileView>(
  (value) =>
    isRecord(value) &&
    text(value.profile_id) &&
    text(value.profile_code) &&
    text(value.service_status) &&
    text(value.reason) &&
    text(value.updated_at),
);

const planView = validated<PlanView>(
  (value) =>
    isRecord(value) &&
    text(value.plan_id) &&
    text(value.plan_code) &&
    text(value.case_number) &&
    text(value.sku) &&
    text(value.product_name) &&
    text(value.store_id) &&
    text(value.store_name) &&
    text(value.unit) &&
    text(value.unit_price_cny) &&
    num(value.lead_time_days) &&
    text(value.daily_sales) &&
    num(value.current_stock) &&
    num(value.in_transit_stock) &&
    num(value.safety_stock) &&
    num(value.pack_size) &&
    num(value.min_order_qty) &&
    text(value.budget_limit_cny) &&
    num(value.recommended_qty) &&
    text(value.estimated_cost_cny) &&
    typeof value.constraint_feasible === "boolean" &&
    text(value.constraint_message) &&
    text(value.calculation_basis) &&
    num(value.stock_snapshot_version) &&
    text(value.baseline_version) &&
    nullableText(value.adjustment_reason) &&
    text(value.status) &&
    text(value.status_label) &&
    nullableText(value.adopted_approval_id) &&
    nullableText(value.adopted_fulfillment_id) &&
    nullableText(value.model_run_id) &&
    nullableText(value.model_call_id) &&
    num(value.version),
);

const planPage = validated<PlanPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => planView(item)) &&
    nullableText(value.next_cursor) &&
    num(value.total),
);

function search(input: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  return query.toString();
}

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function getForecastProfile(
  api: ApiClient,
  signal: AbortSignal,
): Promise<ForecastProfileView> {
  return api.read(
    "/api/v1/replenishment/forecast-profile",
    forecastProfileView,
    signal,
  );
}

export function listPlans(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<PlanPage> {
  const qs = search({ limit: input.limit ?? 20, ...input });
  return api.read(`/api/v1/replenishment/plans?${qs}`, planPage, signal);
}

export function getPlan(
  api: ApiClient,
  planId: string,
  signal: AbortSignal,
): Promise<PlanView> {
  return api.read(
    `/api/v1/replenishment/plans/${encodeURIComponent(planId)}`,
    planView,
    signal,
  );
}

export function createPlan(
  api: ApiClient,
  body: PlanCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<PlanView> {
  return api.write("/api/v1/replenishment/plans", body, key, planView, signal);
}

export function updatePlan(
  api: ApiClient,
  planId: string,
  currentVersion: number,
  body: PlanUpdateInput,
  key: string,
  signal: AbortSignal,
): Promise<PlanView> {
  return api.patchVersioned(
    `/api/v1/replenishment/plans/${encodeURIComponent(planId)}`,
    body,
    key,
    String(currentVersion),
    planView,
    signal,
  );
}

export function refreshPlanSnapshot(
  api: ApiClient,
  planId: string,
  body: SnapshotRefreshInput,
  key: string,
  signal: AbortSignal,
): Promise<PlanView> {
  return api.write(
    `/api/v1/replenishment/plans/${encodeURIComponent(planId)}/refresh-snapshot`,
    body,
    key,
    planView,
    signal,
  );
}

export function adoptPlan(
  api: ApiClient,
  planId: string,
  body: PlanAdoptInput,
  key: string,
  signal: AbortSignal,
): Promise<PlanView> {
  return api.write(
    `/api/v1/replenishment/plans/${encodeURIComponent(planId)}/adopt`,
    body,
    key,
    planView,
    signal,
  );
}

export function invokeInactiveForecast(
  api: ApiClient,
  key: string,
  signal: AbortSignal,
): Promise<unknown> {
  return api.write(
    "/api/v1/forecast/invoke",
    {},
    key,
    validated<unknown>(() => true),
    signal,
  );
}
