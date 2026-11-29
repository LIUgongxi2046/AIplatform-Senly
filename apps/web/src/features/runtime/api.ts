import type {
  CreateRunRequest,
  OriginalWriteView,
  RunSnapshot,
  RunState,
  RunView,
  StreamEvent,
} from "@senly/contracts";
import type {
  ControlledResult,
  WaitDecisionInput,
  WaitDecisionResult,
} from "@senly/contracts/core";
import type { AuditPage } from "@senly/contracts/governance";
import type {
  StepEvidenceView,
  StepOutputView,
  StepResult,
  StepSpanPage,
  TechnicalRunKind,
  TechnicalRunPage,
  TriggerHistoryPage,
  TriggerPage,
  TriggerScheduleView,
  TriggerView,
  WaitResult,
} from "@senly/contracts/runtime";
import type {
  NotificationMessageView,
  NotificationPage as PersonalNotificationPage,
  NotificationReadState,
  NotificationView as PersonalNotificationView,
} from "@senly/contracts/personal";
import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";
import type { ViewContext } from "../../app/context";
import { runtimeValidator, sharedValidator, validator } from "../../lib/schema";

export type {
  ControlledResult,
  RunSnapshot,
  RunView,
  StepResult,
  StreamEvent,
  TriggerPage,
  TriggerScheduleView,
  TriggerView,
  WaitResult,
};

export interface RunPage {
  items: RunView[];
  next_cursor: string | null;
  as_of: string;
}

export interface StepView {
  environment_id: string;
  organization_id: string;
  run_id: string;
  step_id: string;
  node_key: string;
  activation_no: number;
  status: StepResult["status"];
  version: string;
  queue: string;
  dependencies: string[];
  result_ref: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: StepResult["error"];
  blockers: WaitResult[];
  occurred_at: string | null;
}

export interface StepPage {
  items: StepView[];
  as_of: string;
}

export interface StepDetail {
  step: StepView;
  checkpoint: Record<string, unknown> | null;
  events: StreamEvent[];
  as_of: string;
}

export interface WaitView {
  wait_id: string;
  run_id: string;
  step_id: string;
  kind: WaitResult["kind"];
  status: WaitResult["status"];
  version: string;
  object_id: string;
  object_version: string;
  parameter_hash: string;
  question: string | null;
  responsible_principal_id: string | null;
  responsible_role: string | null;
  expires_at: string;
  resolved_at: string | null;
  decision_ref?: string | null;
  created_at: string;
  run_state: string;
  purpose: string;
}

export interface WaitPage {
  items: WaitView[];
  next_cursor: string | null;
  as_of: string;
}

export interface ArtifactView {
  result_ref: string;
  run_id: string;
  resource_type: string;
  object_id: string;
  version: string;
  schema_id: string;
  schema_version: string;
  created_at: string;
  label: string;
}

export interface ArtifactPage {
  items: ArtifactView[];
  as_of: string;
}

export type NotificationView = NotificationMessageView;
export interface NotificationPage
  extends Omit<PersonalNotificationPage, "items"> {
  items: NotificationMessageView[];
}

export interface NotificationFilters {
  cursor?: string | null;
  limit?: number;
  read_state?: NotificationReadState;
  search?: string;
}

const notificationPageValidator = validator<PersonalNotificationPage>(
  "urn:senly:lld:personal:1.0.0",
  "NotificationPage",
);

const runAuditValidator = validator<AuditPage>(
  "urn:senly:lld:governance:1.0.0",
  "AuditPage",
);

const triggerHistoryValidator = validator<TriggerHistoryPage>(
  "urn:senly:lld:runtime:1.0.0",
  "TriggerHistoryPage",
);

function isNotificationMessage(
  item: PersonalNotificationView,
): item is NotificationMessageView {
  return item.kind === "NOTIFICATION" && typeof item.source_kind === "string";
}

const triggerDispositions = [
  "CREATED",
  "MISSED",
  "REJECTED",
  "SKIPPED_OVERLAP",
  "CANCELLED",
] as const;

function isTrigger(value: unknown): value is TriggerView {
  if (
    !record(value) ||
    !text(value.node_key) ||
    !text(value.application_id) ||
    typeof value.enabled !== "boolean"
  ) {
    return false;
  }
  const schedule = value.schedule;
  return (
    schedule === null ||
    (record(schedule) &&
      text(schedule.trigger_revision) &&
      text(schedule.cron) &&
      text(schedule.timezone) &&
      (schedule.next_run_at === null || text(schedule.next_run_at)) &&
      (schedule.last_scheduled_at === null ||
        text(schedule.last_scheduled_at)) &&
      (schedule.last_disposition === null ||
        triggerDispositions.some(
          (status) => status === schedule.last_disposition,
        )))
  );
}

export interface StatusCheck {
  name: string;
  state: string;
  evidence_ref: string | null;
  detail: string;
}

export interface StatusCheckView {
  run: RunView;
  checks: StatusCheck[];
  checked_at: string;
}

export interface TechnicalView {
  run: RunView;
  application_id: string;
  steps: StepView[];
  waits: WaitView[];
  results: ArtifactView[];
  events: StreamEvent[];
  admission: Record<string, unknown>;
  input: unknown;
  as_of: string;
}

export interface RuntimeSummary {
  total: number;
  states: Record<string, number>;
  pending_waits: number;
  recent_runs: RunView[];
  as_of: string;
}

export interface RunFilters {
  cursor?: string | null;
  limit?: number;
  execution_state?: string | null;
  project_id?: string | null;
  application_id?: string | null;
  parent_run_id?: string | null;
  purpose?: string | null;
  search?: string | null;
  created_after?: string | null;
}

type RecordValue = Record<string, unknown>;

function record(value: unknown): value is RecordValue {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): value is string {
  return typeof value === "string";
}

function array(value: unknown): value is unknown[] {
  return Array.isArray(value);
}

function nullableText(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function writeValidator<T>(
  guard: (value: unknown) => value is T,
): ValidateFunction<T> {
  return guard as unknown as ValidateFunction<T>;
}

function step(value: unknown): value is StepView {
  return (
    record(value) &&
    text(value.step_id) &&
    text(value.run_id) &&
    text(value.node_key) &&
    text(value.status) &&
    text(value.version) &&
    text(value.queue) &&
    array(value.dependencies) &&
    nullableText(value.result_ref) &&
    array(value.blockers)
  );
}

function wait(value: unknown): value is WaitView {
  return (
    record(value) &&
    text(value.wait_id) &&
    text(value.run_id) &&
    text(value.kind) &&
    text(value.status) &&
    (value.decision_ref === undefined || nullableText(value.decision_ref)) &&
    text(value.expires_at) &&
    text(value.created_at) &&
    text(value.run_state)
  );
}

function artifact(value: unknown): value is ArtifactView {
  return (
    record(value) &&
    text(value.result_ref) &&
    text(value.run_id) &&
    text(value.resource_type) &&
    text(value.object_id) &&
    text(value.version) &&
    text(value.schema_id) &&
    text(value.schema_version) &&
    text(value.label) &&
    text(value.created_at)
  );
}

function run(value: unknown): value is RunView {
  return (
    record(value) &&
    text(value.run_id) &&
    text(value.execution_state) &&
    text(value.version) &&
    text(value.cursor)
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

function query(parameters: Record<string, string | number | null | undefined>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(parameters))
    if (value !== null && value !== undefined && value !== "")
      search.set(key, String(value));
  return search.toString();
}

export function listRuns(
  api: ApiClient,
  signal: AbortSignal,
  filters: RunFilters = {},
): Promise<RunPage> {
  const search = query({ ...filters });
  return readJson(
    api,
    `/api/v1/runs${search ? "?" + search : ""}`,
    signal,
    (value): value is RunPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(run) &&
      nullableText(value.next_cursor) &&
      text(value.as_of),
  );
}

export function createRun(
  api: ApiClient,
  body: CreateRunRequest,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/runs", body, key, sharedValidator<RunView>("RunView"), signal);
}

export function getRun(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
): Promise<RunView> {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}`,
    signal,
    run,
  );
}

export function getSnapshot(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
): Promise<RunSnapshot> {
  return api.snapshot(run_id, signal);
}

export function listRunAudit(
  api: ApiClient,
  run_id: string,
  cursor: string | undefined,
  signal: AbortSignal,
  scope: { step_id?: string | null; span_id?: string | null } = {},
): Promise<AuditPage> {
  const search = query({
    cursor,
    step_id: scope.step_id ?? undefined,
    span_id: scope.span_id ?? undefined,
  });
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/audit${search ? `?${search}` : ""}`,
    signal,
    runAuditValidator,
  );
}

export function listSteps(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
): Promise<StepPage> {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/steps`,
    signal,
    isStepPage,
  );
}

function isStepPage(value: unknown): value is StepPage {
  return record(value) && array(value.items) && value.items.every(step) && text(value.as_of);
}

export type SubmissionStep = Pick<StepView, "step_id" | "node_key" | "status">;

export function submittedSteps(api: ApiClient, application: string, manifest: string, key: string, signal: AbortSignal) {
  return readJson(api, `/api/v1/applications/${encodeURIComponent(application)}/submissions/${encodeURIComponent(key)}/steps?${new URLSearchParams({manifest_id: manifest})}`, signal,
    (value): value is SubmissionStep[] => Array.isArray(value) && value.every(item =>
      record(item) && text(item.step_id) && text(item.node_key) && text(item.status)));
}

export interface Activity { total: number; succeeded: number; unmetered: number }

export async function applicationActivity(api: ApiClient, ids: string[], started: string, signal: AbortSignal) {
  const counts: Record<string, Activity> = {};
  for (let index = 0; index < ids.length; index += 100) {
    const batch = ids.slice(index, index + 100);
    const params = new URLSearchParams({created_after: started});
    for (const id of batch) params.append("application_id", id);
    const values = await readJson(api, `/api/v1/runtime/application-activity?${params}`, signal,
      (value): value is Record<string, Activity> => record(value) && Object.entries(value).every(([id, entry]) =>
        batch.includes(id) && record(entry) && [entry.total, entry.succeeded, entry.unmetered].every(
          n => typeof n === "number" && Number.isSafeInteger(n) && n >= 0)));
    Object.assign(counts, values);
  }
  return counts;
}

export function getStep(
  api: ApiClient,
  run_id: string,
  step_id: string,
  signal: AbortSignal,
): Promise<StepDetail> {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/steps/${encodeURIComponent(step_id)}`,
    signal,
    (value): value is StepDetail =>
      record(value) &&
      step(value.step) &&
      array(value.events) &&
      text(value.as_of),
  );
}

export function listStepSpans(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
) {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/spans`,
    signal,
    runtimeValidator<StepSpanPage>("StepSpanPage"),
  );
}

export function getStepEvidence(
  api: ApiClient,
  run_id: string,
  step_id: string | null,
  span_id: string | null,
  signal: AbortSignal,
) {
  const query = new URLSearchParams();
  if (step_id !== null) query.set("step_id", step_id);
  if (span_id !== null) query.set("span_id", span_id);
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/step-evidence?${query}`,
    signal,
    runtimeValidator<StepEvidenceView>("StepEvidenceView"),
  );
}

export function listRunWaits(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
): Promise<WaitPage> {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/waits`,
    signal,
    (value): value is WaitPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(wait) &&
      nullableText(value.next_cursor) &&
      text(value.as_of),
  );
}

function originalWritePath(run_id: string, wait_id: string) {
  return `/api/v1/runs/${encodeURIComponent(run_id)}/waits/${encodeURIComponent(wait_id)}/original-write`;
}

export function getOriginalWrite(
  api: ApiClient,
  run_id: string,
  wait_id: string,
  signal: AbortSignal,
) {
  return api.read(
    originalWritePath(run_id, wait_id),
    sharedValidator<OriginalWriteView>("OriginalWriteView"),
    signal,
  );
}

export function reconcileOriginalWrite(
  api: ApiClient,
  origin: OriginalWriteView,
  reason: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    originalWritePath(origin.run_id, origin.wait_id),
    { expected_version: origin.run_version, reason },
    key,
    sharedValidator<OriginalWriteView>("OriginalWriteView"),
    signal,
  );
}

export function listWaits(
  api: ApiClient,
  signal: AbortSignal,
  filters: {
    kind?: string;
    status?: string;
    cursor?: string | null;
    limit?: number;
  } = {},
): Promise<WaitPage> {
  const search = query({ ...filters });
  return readJson(
    api,
    `/api/v1/waits${search ? "?" + search : ""}`,
    signal,
    (value): value is WaitPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(wait) &&
      nullableText(value.next_cursor) &&
      text(value.as_of),
  );
}

export function decideWait(
  api: ApiClient,
  wait_id: string,
  input: WaitDecisionInput,
  key: string,
  signal: AbortSignal,
): Promise<WaitDecisionResult> {
  return api.write(
    `/api/v1/waits/${encodeURIComponent(wait_id)}/decisions`,
    input,
    key,
    writeValidator<WaitDecisionResult>(
      (value): value is WaitDecisionResult =>
        record(value) && text(value.decision_id) && text(value.version),
    ),
    signal,
  ) as Promise<WaitDecisionResult>;
}

export async function cancelRun(
  api: ApiClient,
  run_id: string,
  version: string,
  reason: string,
  key: string,
  signal: AbortSignal,
): Promise<RunView> {
  return api.cancel(run_id, version, reason, key, signal);
}

export function listArtifacts(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
): Promise<ArtifactPage> {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/artifacts`,
    signal,
    (value): value is ArtifactPage =>
      record(value) &&
      array(value.items) &&
      value.items.every((item) => artifact(item) && item.run_id === run_id) &&
      text(value.as_of),
  );
}

export function readResult(
  api: ApiClient,
  result_ref: string,
  signal: AbortSignal,
): Promise<ControlledResult> {
  return api.result(result_ref, signal);
}

export function readStepOutput(
  api: ApiClient,
  run_id: string,
  step_id: string,
  result_ref: string,
  signal: AbortSignal,
) {
  const query = new URLSearchParams({ result_ref });
  return api.read(
    `/api/v1/runs/${encodeURIComponent(run_id)}/steps/${encodeURIComponent(step_id)}/output?${query}`,
    runtimeValidator<StepOutputView>("StepOutputView"),
    signal,
  );
}

export async function listNotifications(
  api: ApiClient,
  context: ViewContext,
  signal: AbortSignal,
  filters: NotificationFilters = {},
): Promise<NotificationPage> {
  const search = query({
    ...filters,
    kind: "NOTIFICATION",
    channel: "WORKBENCH",
  });
  const page = await api.read(
    `/api/v1/notifications${search ? "?" + search : ""}`,
    notificationPageValidator,
    signal,
  );
  if (!page.items.every(isNotificationMessage))
    throw new Error("通知列表返回了当前筛选范围以外的资源");
  if (
    page.items.some(
      (item) =>
        item.environment_id !== context.environment_id ||
        item.organization_id !== context.organization_id ||
        item.receiver_id !== context.principal_id ||
        item.channel !== "WORKBENCH",
    )
  )
    throw new Error("通知结果与当前范围不一致");
  return { ...page, items: page.items };
}

export function listTriggers(
  api: ApiClient,
  signal: AbortSignal,
): Promise<TriggerPage> {
  return readJson(
    api,
    "/api/v1/triggers",
    signal,
    (value): value is TriggerPage =>
      record(value) &&
      array(value.items) &&
      value.items.every(isTrigger) &&
      text(value.as_of),
  );
}

export function setTriggerState(
  api: ApiClient,
  node_key: string,
  application_id: string,
  enabled: boolean,
  key: string,
  signal: AbortSignal,
): Promise<TriggerView> {
  return api.write(
    `/api/v1/triggers/${encodeURIComponent(node_key)}/state`,
    { application_id, enabled },
    key,
    writeValidator<TriggerView>(isTrigger),
    signal,
  ) as Promise<TriggerView>;
}

export function listTriggerStateHistory(
  api: ApiClient,
  trigger: TriggerView,
  cursor: string | null,
  signal: AbortSignal,
): Promise<TriggerHistoryPage> {
  const search = query({ application_id: trigger.application_id, cursor });
  return readJson(
    api,
    `/api/v1/triggers/${encodeURIComponent(trigger.node_key)}/history?${search}`,
    signal,
    triggerHistoryValidator,
  );
}

export function getTechnical(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
  filters: { project_id?: string | null; kind?: TechnicalRunKind | null } = {},
): Promise<TechnicalView> {
  const search = query(filters);
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/technical${search ? `?${search}` : ""}`,
    signal,
    (value): value is TechnicalView =>
      record(value) &&
      run(value.run) &&
      value.run.run_id === run_id &&
      text(value.application_id) &&
      array(value.steps) &&
      value.steps.every(step) &&
      array(value.waits) &&
      value.waits.every((item) => wait(item) && item.run_id === run_id) &&
      array(value.results) &&
      value.results.every((item) => artifact(item) && item.run_id === run_id) &&
      array(value.events) &&
      record(value.admission) &&
      text(value.as_of),
  );
}

export function listTechnicalRuns(
  api: ApiClient,
  signal: AbortSignal,
  filters: {
    project_id: string | null;
    kind: TechnicalRunKind | null;
    execution_state: RunState | null;
    search: string | null;
    search_ref: string[];
    cursor: string | null;
  },
) {
  const { search_ref, ...parameters } = filters;
  const search = new URLSearchParams(query(parameters));
  for (const ref of search_ref) search.append("search_ref", ref);
  return api.read(
    `/api/v1/runtime/technical-runs${search.size ? `?${search}` : ""}`,
    runtimeValidator<TechnicalRunPage>("TechnicalRunPage"),
    signal,
  );
}

export function checkStatus(
  api: ApiClient,
  run_id: string,
  signal: AbortSignal,
): Promise<StatusCheckView> {
  return readJson(
    api,
    `/api/v1/runs/${encodeURIComponent(run_id)}/status-check`,
    signal,
    (value): value is StatusCheckView =>
      record(value) &&
      run(value.run) &&
      array(value.checks) &&
      value.checks.every(
        (item) =>
          record(item) &&
          text(item.name) &&
          text(item.state) &&
          nullableText(item.evidence_ref) &&
          text(item.detail),
      ) &&
      text(value.checked_at),
  );
}

export function getSummary(
  api: ApiClient,
  signal: AbortSignal,
): Promise<RuntimeSummary> {
  return readJson(
    api,
    "/api/v1/runtime/summary",
    signal,
    (value): value is RuntimeSummary =>
      record(value) &&
      typeof value.total === "number" &&
      record(value.states) &&
      typeof value.pending_waits === "number" &&
      array(value.recent_runs) &&
      value.recent_runs.every(run) &&
      text(value.as_of),
  );
}

export async function validateCursor(
  api: ApiClient,
  run_id: string,
  cursor: string,
  signal: AbortSignal,
): Promise<void> {
  await api.cursor(run_id, cursor, signal);
}

export function eventStreamPath(run_id: string, cursor: string | null): string {
  const search = cursor ? "?" + query({ cursor }) : "";
  return `/api/v1/runs/${encodeURIComponent(run_id)}/events${search}`;
}
