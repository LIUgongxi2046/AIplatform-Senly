import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface ContextGrantView {
  environment_id: string;
  organization_id: string;
  context_grant_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  device_session_id: string;
  principal_id: string;
  types: string[];
  targets: string[];
  purpose: string;
  expires_at: string;
  scope_ref: string;
  processing_region: string;
  retention_policy_id: string;
  state: string;
  state_label: string;
  revocation_ref: string | null;
  capture_stopped_receipt_ref: string | null;
  revoke_reason: string | null;
}

export interface DataProcessingPolicyView {
  environment_id: string;
  organization_id: string;
  policy_id: string;
  version: string;
  updated_at: string;
  processing_region: string;
  provider: string;
  task_retention: string;
  audit_retention: string;
  personal_memory: string;
  export_permission: string;
  effective_version: string;
  frozen_retention: string;
  export_record: string;
  region_policy_version: string;
}

export interface DataProcessingPolicyInput {
  processing_region: string;
  provider: string;
  task_retention: string;
  audit_retention: string;
  personal_memory: string;
  export_permission: string;
  effective_version: string;
  frozen_retention: string;
  export_record: string;
  region_policy_version: string;
}

export interface ContextTargetView {
  target_id: string;
  target_name: string;
  target_kind: string;
  target_kind_label: string;
  application: string;
}

export interface ContextTargetPage {
  items: ContextTargetView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface TermsDocumentView {
  terms_id: string;
  title: string;
  body: string;
  version_label: string;
  effective_date: string;
  updated_at: string;
}

export interface VoiceSessionView {
  voice_session_id: string;
  transcript: string;
  target_name: string | null;
  key_fields: Record<string, unknown>;
  created_at: string;
}

export interface VoiceSessionPage {
  items: VoiceSessionView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ContextGrantCreateInput {
  device_session_id: string;
  types: string[];
  targets: string[];
  purpose: string;
  expires_at: string;
}

export interface ContextGrantPage {
  items: ContextGrantView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface ContextGrantRevokeInput {
  expected_version: string;
  reason: string;
}

export interface ContextCaptureView {
  capture_ref: string;
  context_grant_id: string;
  target_ref: string;
  window_title: string;
  image_data_url: string;
  width: number | null;
  height: number | null;
  captured_at: string;
}

export interface GuidanceStepView {
  step_index: number;
  title: string;
  instruction: string;
  highlight_region: string | null;
  caution: string | null;
}

export interface ContextGuidanceInput {
  context_grant_id: string;
  target_ref: string;
  question: string;
  capture_ref?: string | null;
  window_title?: string | null;
  text_excerpt?: string | null;
}

export interface ContextGuidanceView {
  guidance_id: string;
  context_grant_id: string;
  target_ref: string;
  summary: string;
  steps: GuidanceStepView[];
  model_run_id: string | null;
  model_call_id: string | null;
  model_version: string;
  provider_request_id: string | null;
  created_at: string;
}

export interface ContextDraftInput {
  device_session_id: string;
  target_ref: string;
  purpose: string;
  transcript: string;
  key_fields: Record<string, string>;
  verified: boolean;
}

export interface ContextDraftView {
  draft_id: string;
  grant_id: string;
  grant_version: string;
  target_ref: string;
  purpose: string;
  transcript: string;
  key_fields: Record<string, unknown>;
  verified: boolean;
  created_at: string;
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

function bool(value: unknown): boolean {
  return typeof value === "boolean";
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

const contextGrantView = validated<ContextGrantView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.context_grant_id) &&
    text(value.version) &&
    text(value.created_at) &&
    text(value.created_by) &&
    text(value.updated_at) &&
    text(value.device_session_id) &&
    text(value.principal_id) &&
    list(value.types, text) &&
    list(value.targets, text) &&
    text(value.purpose) &&
    text(value.expires_at) &&
    text(value.scope_ref) &&
    text(value.processing_region) &&
    text(value.retention_policy_id) &&
    text(value.state) &&
    text(value.state_label) &&
    nullableText(value.revocation_ref) &&
    nullableText(value.capture_stopped_receipt_ref) &&
    nullableText(value.revoke_reason),
);

const contextGrantPage = validated<ContextGrantPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, contextGrantView) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const dataProcessingPolicyView = validated<DataProcessingPolicyView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.policy_id) &&
    text(value.version) &&
    text(value.updated_at) &&
    text(value.processing_region) &&
    text(value.provider) &&
    text(value.task_retention) &&
    text(value.audit_retention) &&
    text(value.personal_memory) &&
    text(value.export_permission) &&
    text(value.effective_version) &&
    text(value.frozen_retention) &&
    text(value.export_record) &&
    text(value.region_policy_version),
);

const contextTargetView = validated<ContextTargetView>(
  (value) =>
    isRecord(value) &&
    text(value.target_id) &&
    text(value.target_name) &&
    text(value.target_kind) &&
    text(value.target_kind_label) &&
    text(value.application),
);

const contextTargetPage = validated<ContextTargetPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, contextTargetView) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const termsDocumentView = validated<TermsDocumentView>(
  (value) =>
    isRecord(value) &&
    text(value.terms_id) &&
    text(value.title) &&
    text(value.body) &&
    text(value.version_label) &&
    text(value.effective_date) &&
    text(value.updated_at),
);

const voiceSessionView = validated<VoiceSessionView>(
  (value) =>
    isRecord(value) &&
    text(value.voice_session_id) &&
    text(value.transcript) &&
    nullableText(value.target_name) &&
    isRecord(value.key_fields) &&
    text(value.created_at),
);

const voiceSessionPage = validated<VoiceSessionPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, voiceSessionView) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const contextDraftView = validated<ContextDraftView>(
  (value) =>
    isRecord(value) &&
    text(value.draft_id) &&
    text(value.grant_id) &&
    text(value.grant_version) &&
    text(value.target_ref) &&
    text(value.purpose) &&
    text(value.transcript) &&
    isRecord(value.key_fields) &&
    bool(value.verified) &&
    text(value.created_at),
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

const currentDeviceSession = validated<{ desktop_session_id: string }>(
  (value) => isRecord(value) && text(value.desktop_session_id),
);

export function getCurrentDeviceSessionId(
  api: ApiClient,
  signal: AbortSignal,
): Promise<{ desktop_session_id: string }> {
  return api.read("/api/v1/desktop/session", currentDeviceSession, signal);
}

export function listContextTargets(
  api: ApiClient,
  signal: AbortSignal,
): Promise<ContextTargetPage> {
  return api.read("/api/v1/context/targets", contextTargetPage, signal);
}

export function getDataProcessingPolicy(
  api: ApiClient,
  signal: AbortSignal,
): Promise<DataProcessingPolicyView> {
  return api.read(
    "/api/v1/context/data-processing-policy",
    dataProcessingPolicyView,
    signal,
  );
}

export function saveDataProcessingPolicy(
  api: ApiClient,
  body: DataProcessingPolicyInput,
  key: string,
  signal: AbortSignal,
): Promise<DataProcessingPolicyView> {
  return api.write(
    "/api/v1/context/data-processing-policy",
    body,
    key,
    dataProcessingPolicyView,
    signal,
  );
}

export function getContextTerms(
  api: ApiClient,
  signal: AbortSignal,
): Promise<TermsDocumentView> {
  return api.read("/api/v1/context/terms", termsDocumentView, signal);
}

export function listVoiceSessions(
  api: ApiClient,
  signal: AbortSignal,
): Promise<VoiceSessionPage> {
  return api.read("/api/v1/context/voice-sessions", voiceSessionPage, signal);
}

export function createContextGrant(
  api: ApiClient,
  body: ContextGrantCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ContextGrantView> {
  return api.write("/api/v1/context-grants", body, key, contextGrantView, signal);
}

export function createContextDraft(
  api: ApiClient,
  body: ContextDraftInput,
  key: string,
  signal: AbortSignal,
): Promise<ContextDraftView> {
  return api.write("/api/v1/context/drafts", body, key, contextDraftView, signal);
}

export function listContextGrants(
  api: ApiClient,
  query: {
    device_session_id?: string | undefined;
    state?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<ContextGrantPage> {
  const sp = new URLSearchParams();
  if (query.device_session_id) sp.set("device_session_id", query.device_session_id);
  if (query.state) sp.set("state", query.state);
  if (query.cursor) sp.set("cursor", query.cursor);
  sp.set("limit", String(query.limit ?? 50));
  return api.read(`/api/v1/context-grants?${sp}`, contextGrantPage, signal);
}

export function revokeContextGrant(
  api: ApiClient,
  contextGrantId: string,
  body: ContextGrantRevokeInput,
  key: string,
  signal: AbortSignal,
): Promise<ContextGrantView> {
  return api.write(
    `/api/v1/context-grants/${encodeURIComponent(contextGrantId)}/revoke`,
    body,
    key,
    contextGrantView,
    signal,
  );
}

const contextCaptureView = validated<ContextCaptureView>(
  (value) =>
    isRecord(value) &&
    text(value.capture_ref) &&
    text(value.context_grant_id) &&
    text(value.target_ref) &&
    text(value.window_title) &&
    text(value.image_data_url) &&
    text(value.captured_at),
);

const guidanceStepView = (value: unknown): boolean =>
  isRecord(value) &&
  typeof value.step_index === "number" &&
  text(value.title) &&
  text(value.instruction);

const contextGuidanceView = validated<ContextGuidanceView>(
  (value) =>
    isRecord(value) &&
    text(value.guidance_id) &&
    text(value.context_grant_id) &&
    text(value.target_ref) &&
    text(value.summary) &&
    list(value.steps, guidanceStepView) &&
    nullableText(value.model_run_id) &&
    nullableText(value.model_call_id) &&
    text(value.model_version) &&
    nullableText(value.provider_request_id) &&
    text(value.created_at),
);

export function getContextCapture(
  api: ApiClient,
  captureRef: string,
  signal: AbortSignal,
): Promise<ContextCaptureView> {
  return api.read(
    `/api/v1/context/captures/${encodeURIComponent(captureRef)}`,
    contextCaptureView,
    signal,
  );
}

export function requestContextGuidance(
  api: ApiClient,
  body: ContextGuidanceInput,
  key: string,
  signal: AbortSignal,
): Promise<ContextGuidanceView> {
  return api.write(
    "/api/v1/context/guidance",
    body,
    key,
    contextGuidanceView,
    signal,
  );
}
