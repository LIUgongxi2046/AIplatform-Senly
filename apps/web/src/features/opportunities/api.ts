import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type RequestStatus =
  | "Draft"
  | "PendingMaterial"
  | "Evaluating"
  | "Developing"
  | "AwaitingAcceptance"
  | "Delivered"
  | "OnHold"
  | "Cancelled";

export type ReviewDecision =
  | "CONTINUE"
  | "REQUEST_CHANGES"
  | "DEFER"
  | "REJECT";

export type EvidenceState = "Pending" | "Verified" | "Stale";
export type ExitState = "PendingHandoff" | "Completed" | "Cancelled";

export interface RequestCriterion {
  label: string;
  checked: boolean;
}

export interface RequestTimelineEntry {
  at: string;
  actor_id: string;
  actor_name: string;
  title: string;
  note: string;
  status: RequestStatus;
}

export interface RequestVersion {
  revision: string;
  status: RequestStatus;
  status_label: string;
  goal: string;
  acceptance: string;
  attachments: string[];
  created_at: string;
  created_by: string;
}

export interface ServiceRequestView {
  environment_id: string;
  organization_id: string;
  request_id: string;
  request_number: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  title: string;
  system: string;
  scope: string;
  goal: string;
  acceptance: string;
  due_date: string;
  department: string;
  owner_id: string;
  owner_name: string;
  assignee_id: string | null;
  assignee_name: string | null;
  status: RequestStatus;
  status_label: string;
  attachments: string[];
  criteria: RequestCriterion[];
  timeline: RequestTimelineEntry[];
  versions: RequestVersion[];
  can_supplement: boolean;
  can_accept: boolean;
  can_cancel: boolean;
}

export interface ServiceRequestPage {
  items: ServiceRequestView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ServiceRequestSummary {
  counts: Record<string, number>;
  total: number;
  as_of: string;
}

export interface SceneCriterion {
  condition: string;
  registered: string;
  pending: string;
}

export interface SceneView {
  environment_id: string;
  organization_id: string;
  scene_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  title: string;
  domain: string;
  owner_id: string;
  owner_name: string;
  system: string;
  scope: string;
  objective: string;
  status: string;
  status_label: string;
  readiness_ref: string | null;
  readiness_revision: string | null;
  readiness_state: string;
  readiness_label: string;
  readiness_missing: string[];
  value_record_ref: string | null;
  latest_score: string | null;
  evidence_refs: string[];
  dependencies: string[];
  criteria: SceneCriterion[];
  budget: string | null;
  published_version: string;
  can_manage: boolean;
}

export interface ScenePage {
  items: SceneView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface EvidenceView {
  environment_id: string;
  organization_id: string;
  evidence_id: string;
  version: string;
  created_at: string;
  created_by: string;
  scene_id: string | null;
  title: string;
  source: string;
  published_on: string | null;
  checked_on: string | null;
  version_label: string;
  industry_fact: string;
  limits: string;
  business_step: string;
  locator: string;
  state: EvidenceState;
  state_label: string;
  note: string;
}

export interface EvidencePage {
  items: EvidenceView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ScoreView {
  environment_id: string;
  organization_id: string;
  score_id: string;
  scene_id: string;
  revision: string;
  created_at: string;
  created_by: string;
  value_points: number | null;
  data_points: number | null;
  frequency_points: number | null;
  delivery_points: number | null;
  weighted_score: string | null;
  score_state: "Known" | "Unknown";
  readiness_ref: string | null;
  value_record_ref: string | null;
  evidence_refs: string[];
  reason: string;
  reviewer_id: string;
}

export interface ScorePage {
  items: ScoreView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface RoadmapView {
  environment_id: string;
  organization_id: string;
  roadmap_id: string;
  scene_id: string;
  revision: string;
  created_at: string;
  created_by: string;
  near_term_goal: string;
  long_term_goal: string;
  priority: string;
  dependencies: string[];
  resources: string[];
  acceptance_conditions: string;
  receiver_id: string;
  receiver_name: string;
  decision_version: string;
  evidence_refs: string[];
  reason: string;
}

export interface RoadmapPage {
  items: RoadmapView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ReviewView {
  environment_id: string;
  organization_id: string;
  review_id: string;
  scene_id: string;
  created_at: string;
  created_by: string;
  decision: ReviewDecision;
  decision_label: string;
  scope: string;
  readiness_ref: string | null;
  readiness_revision: string | null;
  value_record_ref: string | null;
  evidence_refs: string[];
  reason: string;
}

export interface ExitView {
  environment_id: string;
  organization_id: string;
  exit_id: string;
  scene_id: string;
  version: string;
  created_at: string;
  created_by: string;
  status: ExitState;
  status_label: string;
  scope: string;
  open_items: string;
  receiver_id: string;
  receiver_name: string;
  effective_at: string;
  readiness_ref: string | null;
  value_record_ref: string | null;
  evidence_refs: string[];
  reason: string;
  handoff_refs: string[];
  stop_result_ref: string | null;
  open_items_receipt_ref: string | null;
}

export interface ExitPage {
  items: ExitView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface HistoryEntry {
  kind: string;
  object_id: string;
  at: string;
  actor_id: string;
  actor_name: string;
  title: string;
  detail: string;
}

export interface HistoryPage {
  items: HistoryEntry[];
  as_of: string;
}

export interface RequestInput {
  title: string;
  system: string;
  scope: string;
  goal: string;
  acceptance: string;
  due_date: string;
  department: string;
  attachments: string[];
  criteria: string[];
  intent: "draft" | "submit";
}

export interface RequestPatchInput {
  title: string;
  system: string;
  scope: string;
  goal: string;
  acceptance: string;
  due_date: string;
  attachments: string[];
  intent: "draft" | "submit";
}

export interface RequestTransitionInput {
  status: RequestStatus;
  assignee_id?: string | null;
  note: string;
}

export interface RequestAcceptanceInput {
  decision: "accept" | "return";
  note: string;
  criteria: boolean[];
}

export interface RequestCancelInput {
  reason: string;
}

export interface SceneInput {
  title: string;
  domain: string;
  owner_id: string;
  system: string;
  scope: string;
  objective: string;
  readiness_ref?: string | null;
  readiness_revision?: string | null;
  value_record_ref?: string | null;
  evidence_refs: string[];
  dependencies: string[];
  criteria: SceneCriterion[];
  budget?: string | null;
  published_version: string;
}

export interface EvidenceInput {
  scene_id?: string | null;
  title: string;
  source: string;
  published_on?: string | null;
  checked_on?: string | null;
  version_label: string;
  industry_fact: string;
  limits: string;
  business_step: string;
  locator: string;
  state: EvidenceState;
  note: string;
}

export interface ScoreInput {
  value_points: number | null;
  data_points: number | null;
  frequency_points: number | null;
  delivery_points: number | null;
  evidence_refs: string[];
  reason: string;
  verified: boolean;
}

export interface RoadmapInput {
  near_term_goal: string;
  long_term_goal: string;
  priority: string;
  dependencies: string[];
  resources: string[];
  acceptance_conditions: string;
  receiver_id: string;
  decision_version: string;
  evidence_refs: string[];
  reason: string;
}

export interface ReviewInput {
  decision: ReviewDecision;
  scope: string;
  readiness_ref?: string | null;
  readiness_revision?: string | null;
  value_record_ref?: string | null;
  evidence_refs: string[];
  reason: string;
}

export interface ExitInput {
  scope: string;
  open_items: string;
  receiver_id: string;
  effective_at: string;
  readiness_ref?: string | null;
  value_record_ref?: string | null;
  evidence_refs: string[];
  reason: string;
  handoff_refs: string[];
}

export interface ExitReceiptInput {
  stop_result_ref?: string | null;
  open_items_receipt_ref?: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): boolean {
  return typeof value === "string";
}

function numericText(value: unknown): boolean {
  return typeof value === "string" && /^[0-9]+$/.test(value);
}

function list(value: unknown, check: (item: unknown) => boolean): boolean {
  return Array.isArray(value) && value.every(check);
}

function nullableText(value: unknown): boolean {
  return value === null || typeof value === "string";
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

function pageOf(
  checkItem: (value: unknown) => boolean,
): (value: unknown) => boolean {
  return (value) =>
    isRecord(value) &&
    list(value.items, checkItem) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of);
}

const requestView = validated<ServiceRequestView>(
  (value) =>
    isRecord(value) &&
    text(value.request_id) &&
    text(value.request_number) &&
    text(value.version) &&
    text(value.title) &&
    text(value.system) &&
    text(value.scope) &&
    text(value.goal) &&
    text(value.acceptance) &&
    text(value.due_date) &&
    text(value.department) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.status) &&
    text(value.status_label) &&
    list(value.attachments, text) &&
    list(
      value.criteria,
      (item) => isRecord(item) && text(item.label) && typeof item.checked === "boolean",
    ) &&
    list(
      value.timeline,
      (item) =>
        isRecord(item) &&
        text(item.at) &&
        text(item.actor_id) &&
        text(item.actor_name) &&
        text(item.title) &&
        text(item.note) &&
        text(item.status),
    ) &&
    list(
      value.versions,
      (item) =>
        isRecord(item) &&
        text(item.revision) &&
        text(item.status) &&
        text(item.status_label) &&
        text(item.goal) &&
        text(item.acceptance) &&
        list(item.attachments, text) &&
        text(item.created_at) &&
        text(item.created_by),
    ),
);

const requestPage = validated<ServiceRequestPage>(pageOf((item) => requestView(item)));

const requestSummaryView = validated<ServiceRequestSummary>(
  (value) =>
    isRecord(value) &&
    isRecord(value.counts) &&
    Object.values(value.counts).every((count) => typeof count === "number") &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const sceneView = validated<SceneView>(
  (value) =>
    isRecord(value) &&
    text(value.scene_id) &&
    text(value.version) &&
    text(value.title) &&
    text(value.domain) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.system) &&
    text(value.scope) &&
    text(value.objective) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.readiness_state) &&
    text(value.readiness_label) &&
    list(value.readiness_missing, text) &&
    nullableText(value.latest_score) &&
    list(value.evidence_refs, text) &&
    list(value.dependencies, text) &&
    list(
      value.criteria,
      (item) =>
        isRecord(item) &&
        text(item.condition) &&
        text(item.registered) &&
        text(item.pending),
    ) &&
    nullableText(value.budget) &&
    text(value.published_version) &&
    typeof value.can_manage === "boolean",
);

const scenePage = validated<ScenePage>(pageOf((item) => sceneView(item)));

const evidenceView = validated<EvidenceView>(
  (value) =>
    isRecord(value) &&
    text(value.evidence_id) &&
    text(value.version) &&
    nullableText(value.scene_id) &&
    text(value.title) &&
    text(value.source) &&
    text(value.version_label) &&
    text(value.industry_fact) &&
    text(value.limits) &&
    text(value.business_step) &&
    text(value.locator) &&
    text(value.state) &&
    text(value.state_label) &&
    text(value.note),
);

const evidencePage = validated<EvidencePage>(pageOf((item) => evidenceView(item)));

const scoreView = validated<ScoreView>(
  (value) =>
    isRecord(value) &&
    text(value.score_id) &&
    text(value.scene_id) &&
    numericText(value.revision) &&
    (value.weighted_score === null || text(value.weighted_score)) &&
    text(value.score_state) &&
    list(value.evidence_refs, text) &&
    text(value.reason),
);

const scorePage = validated<ScorePage>(pageOf((item) => scoreView(item)));

const roadmapView = validated<RoadmapView>(
  (value) =>
    isRecord(value) &&
    text(value.roadmap_id) &&
    text(value.scene_id) &&
    numericText(value.revision) &&
    text(value.near_term_goal) &&
    text(value.long_term_goal) &&
    text(value.priority) &&
    list(value.dependencies, text) &&
    list(value.resources, text) &&
    text(value.acceptance_conditions) &&
    text(value.receiver_id) &&
    text(value.receiver_name) &&
    text(value.decision_version) &&
    list(value.evidence_refs, text) &&
    text(value.reason),
);

const roadmapPage = validated<RoadmapPage>(pageOf((item) => roadmapView(item)));

const reviewView = validated<ReviewView>(
  (value) =>
    isRecord(value) &&
    text(value.review_id) &&
    text(value.scene_id) &&
    text(value.decision) &&
    text(value.decision_label) &&
    text(value.scope) &&
    list(value.evidence_refs, text) &&
    text(value.reason),
);

const exitView = validated<ExitView>(
  (value) =>
    isRecord(value) &&
    text(value.exit_id) &&
    text(value.scene_id) &&
    text(value.version) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.scope) &&
    text(value.open_items) &&
    text(value.receiver_id) &&
    text(value.receiver_name) &&
    text(value.effective_at) &&
    list(value.evidence_refs, text) &&
    text(value.reason) &&
    list(value.handoff_refs, text),
);

const exitPage = validated<ExitPage>(pageOf((item) => exitView(item)));

const historyPage = validated<HistoryPage>(
  (value) =>
    isRecord(value) &&
    list(
      value.items,
      (item) =>
        isRecord(item) &&
        text(item.kind) &&
        text(item.object_id) &&
        text(item.at) &&
        text(item.actor_id) &&
        text(item.actor_name) &&
        text(item.title) &&
        text(item.detail),
    ) &&
    text(value.as_of),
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

export function listRequests(
  api: ApiClient,
  input: {
    scope: "mine" | "organization";
    status?: RequestStatus | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<ServiceRequestPage> {
  const query = search({
    scope: input.scope,
    status: input.status,
    query: input.query,
    cursor: input.cursor,
    limit: input.limit ?? 20,
  });
  return api.read(`/api/v1/opportunities/requests?${query}`, requestPage, signal);
}

export function requestSummary(
  api: ApiClient,
  scope: "mine" | "organization",
  signal: AbortSignal,
): Promise<ServiceRequestSummary> {
  return api.read(
    `/api/v1/opportunities/requests/summary?${search({ scope })}`,
    requestSummaryView,
    signal,
  );
}

export function getRequest(
  api: ApiClient,
  request_id: string,
  scope: "mine" | "organization",
  signal: AbortSignal,
): Promise<ServiceRequestView> {
  return api.read(
    `/api/v1/opportunities/requests/${encodeURIComponent(request_id)}?${search({ scope })}`,
    requestView,
    signal,
  );
}

export function createRequest(
  api: ApiClient,
  body: RequestInput,
  key: string,
  signal: AbortSignal,
): Promise<ServiceRequestView> {
  return api.write(
    "/api/v1/opportunities/requests",
    body,
    key,
    requestView,
    signal,
  );
}

export function updateRequest(
  api: ApiClient,
  request_id: string,
  body: RequestPatchInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ServiceRequestView> {
  return api.patchVersioned(
    `/api/v1/opportunities/requests/${encodeURIComponent(request_id)}`,
    body,
    key,
    version,
    requestView,
    signal,
  );
}

export function transitionRequest(
  api: ApiClient,
  request_id: string,
  body: RequestTransitionInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ServiceRequestView> {
  return api.write(
    `/api/v1/opportunities/requests/${encodeURIComponent(request_id)}/transition`,
    body,
    key,
    requestView,
    signal,
    version,
  );
}

export function acceptRequest(
  api: ApiClient,
  request_id: string,
  body: RequestAcceptanceInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ServiceRequestView> {
  return api.write(
    `/api/v1/opportunities/requests/${encodeURIComponent(request_id)}/acceptance`,
    body,
    key,
    requestView,
    signal,
    version,
  );
}

export function cancelRequest(
  api: ApiClient,
  request_id: string,
  body: RequestCancelInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ServiceRequestView> {
  return api.write(
    `/api/v1/opportunities/requests/${encodeURIComponent(request_id)}/cancel`,
    body,
    key,
    requestView,
    signal,
    version,
  );
}

export function listScenes(
  api: ApiClient,
  input: { query?: string | undefined; cursor?: string | undefined; limit?: number | undefined },
  signal: AbortSignal,
): Promise<ScenePage> {
  return api.read(
    `/api/v1/opportunities/scenes?${search(input)}`,
    scenePage,
    signal,
  );
}

export function getScene(
  api: ApiClient,
  scene_id: string,
  signal: AbortSignal,
): Promise<SceneView> {
  return api.read(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}`,
    sceneView,
    signal,
  );
}

export function createScene(
  api: ApiClient,
  body: SceneInput,
  key: string,
  signal: AbortSignal,
): Promise<SceneView> {
  return api.write(
    "/api/v1/opportunities/scenes",
    body,
    key,
    sceneView,
    signal,
  );
}

export function listEvidence(
  api: ApiClient,
  input: {
    scene_id?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<EvidencePage> {
  return api.read(
    `/api/v1/opportunities/evidence?${search(input)}`,
    evidencePage,
    signal,
  );
}

export function createEvidence(
  api: ApiClient,
  scene_id: string,
  body: EvidenceInput,
  key: string,
  signal: AbortSignal,
): Promise<EvidenceView> {
  return api.write(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/evidence`,
    body,
    key,
    evidenceView,
    signal,
  );
}

export function listScores(
  api: ApiClient,
  scene_id: string,
  signal: AbortSignal,
): Promise<ScorePage> {
  return api.read(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/scores?limit=50`,
    scorePage,
    signal,
  );
}

export function createScore(
  api: ApiClient,
  scene_id: string,
  body: ScoreInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ScoreView> {
  return api.write(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/scores`,
    body,
    key,
    scoreView,
    signal,
    version,
  );
}

export function listRoadmaps(
  api: ApiClient,
  scene_id: string,
  signal: AbortSignal,
): Promise<RoadmapPage> {
  return api.read(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/roadmap?limit=50`,
    roadmapPage,
    signal,
  );
}

export function createRoadmap(
  api: ApiClient,
  scene_id: string,
  body: RoadmapInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<RoadmapView> {
  return api.write(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/roadmap`,
    body,
    key,
    roadmapView,
    signal,
    version,
  );
}

export function listReviews(
  api: ApiClient,
  scene_id: string,
  signal: AbortSignal,
): Promise<ReviewView[]> {
  return api.read(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/reviews?limit=50`,
    validated<ReviewView[]>((value) => list(value, (item) => reviewView(item))),
    signal,
  );
}

export function createReview(
  api: ApiClient,
  scene_id: string,
  body: ReviewInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ReviewView> {
  return api.write(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/reviews`,
    body,
    key,
    reviewView,
    signal,
    version,
  );
}

export function listExits(
  api: ApiClient,
  scene_id: string,
  signal: AbortSignal,
): Promise<ExitPage> {
  return api.read(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/exits?limit=50`,
    exitPage,
    signal,
  );
}

export function createExit(
  api: ApiClient,
  scene_id: string,
  body: ExitInput,
  version: string,
  key: string,
  signal: AbortSignal,
): Promise<ExitView> {
  return api.write(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/exits`,
    body,
    key,
    exitView,
    signal,
    version,
  );
}

export function recordExitReceipt(
  api: ApiClient,
  scene_id: string,
  exit_id: string,
  body: ExitReceiptInput,
  key: string,
  signal: AbortSignal,
): Promise<ExitView> {
  return api.write(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}`
      + `/exits/${encodeURIComponent(exit_id)}/receipts`,
    body,
    key,
    exitView,
    signal,
  );
}

export function sceneHistory(
  api: ApiClient,
  scene_id: string,
  signal: AbortSignal,
): Promise<HistoryPage> {
  return api.read(
    `/api/v1/opportunities/scenes/${encodeURIComponent(scene_id)}/history`,
    historyPage,
    signal,
  );
}
