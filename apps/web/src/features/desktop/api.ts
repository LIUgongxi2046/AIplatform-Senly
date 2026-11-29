import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface DesktopSessionView {
  environment_id: string;
  organization_id: string;
  desktop_session_id: string;
  version: string;
  created_at: string;
  created_by: string;
  updated_at: string;
  device_id: string;
  principal_id: string;
  os_session_id: string;
  target_account_ref: string | null;
  scope_ref: string;
  state: string;
  state_label: string;
  started_at: string;
  ended_at: string | null;
  run_ids: string[];
  review_ref: string | null;
  retention_policy_id: string;
  target_application_ref: string | null;
  outcome: string | null;
  review_state: string | null;
  draft_state: string | null;
  question_ref: string | null;
  guidance_timeline_ref: string | null;
  draft_snapshot_ref: string | null;
  revoke_reason: string | null;
}

export interface DesktopSessionPage {
  items: DesktopSessionView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface AssistantSettingsView {
  environment_id: string;
  organization_id: string;
  principal_id: string;
  version: string;
  updated_at: string;
  shortcut_key: string;
  tray_entry: boolean;
  floating_entry: boolean;
  voice_input: boolean;
  voice_output: boolean;
  default_authorization: boolean;
  quiet_period: string;
  lock_screen_hide: boolean;
  auto_read: boolean;
  continuous_listening: boolean;
  reading_speed: string;
}

export interface AssistantSettingsInput {
  shortcut_key: string;
  tray_entry: boolean;
  floating_entry: boolean;
  voice_input: boolean;
  voice_output: boolean;
  default_authorization: boolean;
  quiet_period: string;
  lock_screen_hide: boolean;
  auto_read: boolean;
  continuous_listening: boolean;
  reading_speed: string;
}

export interface ClientReleaseView {
  environment_id: string;
  organization_id: string;
  release_id: string;
  platform: string;
  client_version: string | null;
  architecture: string | null;
  state: string;
  state_label: string;
  signer: string | null;
  checksum: string | null;
  install_doc_ref: string | null;
  display_name?: string | null;
  package_format?: string | null;
  file_name?: string | null;
  size_bytes?: number | null;
  download_url?: string | null;
  version: string;
  updated_at: string;
}

export interface ClientReleaseVerifyView {
  release_id: string;
  platform: string;
  architecture: string | null;
  verified: boolean;
  expected_sha256: string | null;
  actual_sha256: string | null;
  file_name: string | null;
  file_count: number;
  size_bytes: number;
  missing_entries: string[];
  signer?: string | null;
  signature_mode?: string | null;
  signature_verified?: boolean;
  signature_detail?: string | null;
  checked_at: string;
}

export interface ClientReleasePage {
  items: ClientReleaseView[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface DesktopSessionCreateInput {
  device_id: string;
  os_session_id: string;
  target_account_ref: string | null;
  scope_ref: string;
}

export interface DesktopSessionRevokeInput {
  expected_version: string;
  reason: string;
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

const desktopSessionView = validated<DesktopSessionView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.desktop_session_id) &&
    text(value.version) &&
    text(value.created_at) &&
    text(value.created_by) &&
    text(value.updated_at) &&
    text(value.device_id) &&
    text(value.principal_id) &&
    text(value.os_session_id) &&
    nullableText(value.target_account_ref) &&
    text(value.scope_ref) &&
    text(value.state) &&
    text(value.state_label) &&
    text(value.started_at) &&
    nullableText(value.ended_at) &&
    list(value.run_ids, text) &&
    nullableText(value.review_ref) &&
    text(value.retention_policy_id) &&
    nullableText(value.target_application_ref) &&
    nullableText(value.outcome) &&
    nullableText(value.review_state) &&
    nullableText(value.draft_state) &&
    nullableText(value.question_ref) &&
    nullableText(value.guidance_timeline_ref) &&
    nullableText(value.draft_snapshot_ref) &&
    nullableText(value.revoke_reason),
);

const assistantSettingsView = validated<AssistantSettingsView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.principal_id) &&
    text(value.version) &&
    text(value.updated_at) &&
    text(value.shortcut_key) &&
    bool(value.tray_entry) &&
    bool(value.floating_entry) &&
    bool(value.voice_input) &&
    bool(value.voice_output) &&
    bool(value.default_authorization) &&
    text(value.quiet_period) &&
    bool(value.lock_screen_hide) &&
    bool(value.auto_read) &&
    bool(value.continuous_listening) &&
    text(value.reading_speed),
);

const clientReleaseView = validated<ClientReleaseView>(
  (value) =>
    isRecord(value) &&
    text(value.environment_id) &&
    text(value.organization_id) &&
    text(value.release_id) &&
    text(value.platform) &&
    nullableText(value.client_version) &&
    nullableText(value.architecture) &&
    text(value.state) &&
    text(value.state_label) &&
    nullableText(value.signer) &&
    nullableText(value.checksum) &&
    nullableText(value.install_doc_ref) &&
    (value.display_name === undefined || nullableText(value.display_name)) &&
    (value.package_format === undefined || nullableText(value.package_format)) &&
    (value.file_name === undefined || nullableText(value.file_name)) &&
    (value.size_bytes === undefined ||
      value.size_bytes === null ||
      typeof value.size_bytes === "number") &&
    (value.download_url === undefined || nullableText(value.download_url)) &&
    text(value.version) &&
    text(value.updated_at),
);

const clientReleaseVerifyView = validated<ClientReleaseVerifyView>(
  (value) =>
    isRecord(value) &&
    text(value.release_id) &&
    text(value.platform) &&
    nullableText(value.architecture) &&
    typeof value.verified === "boolean" &&
    nullableText(value.expected_sha256) &&
    nullableText(value.actual_sha256) &&
    nullableText(value.file_name) &&
    typeof value.file_count === "number" &&
    typeof value.size_bytes === "number" &&
    Array.isArray(value.missing_entries) &&
    (value.signer === undefined || nullableText(value.signer)) &&
    (value.signature_mode === undefined || nullableText(value.signature_mode)) &&
    (value.signature_verified === undefined || typeof value.signature_verified === "boolean") &&
    (value.signature_detail === undefined || nullableText(value.signature_detail)) &&
    text(value.checked_at),
);

const clientReleasePage = validated<ClientReleasePage>(
  (value) =>
    isRecord(value) &&
    list(value.items, clientReleaseView) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const desktopSessionPage = validated<DesktopSessionPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, desktopSessionView) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listDesktopSessions(
  api: ApiClient,
  query: {
    device_id?: string | undefined;
    state?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<DesktopSessionPage> {
  const sp = new URLSearchParams();
  if (query.device_id) sp.set("device_id", query.device_id);
  if (query.state) sp.set("state", query.state);
  if (query.cursor) sp.set("cursor", query.cursor);
  sp.set("limit", String(query.limit ?? 50));
  return api.read(`/api/v1/desktop/sessions?${sp}`, desktopSessionPage, signal);
}

export function getDesktopSession(
  api: ApiClient,
  desktopSessionId: string,
  signal: AbortSignal,
): Promise<DesktopSessionView> {
  return api.read(
    `/api/v1/desktop/sessions/${encodeURIComponent(desktopSessionId)}`,
    desktopSessionView,
    signal,
  );
}

export function createDesktopSession(
  api: ApiClient,
  body: DesktopSessionCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<DesktopSessionView> {
  return api.write("/api/v1/desktop/sessions", body, key, desktopSessionView, signal);
}

export function getCurrentSession(
  api: ApiClient,
  signal: AbortSignal,
): Promise<DesktopSessionView> {
  return api.read("/api/v1/desktop/session", desktopSessionView, signal);
}

export function listClientReleases(
  api: ApiClient,
  signal: AbortSignal,
): Promise<ClientReleasePage> {
  return api.read("/api/v1/desktop/client-releases", clientReleasePage, signal);
}

export function verifyClientRelease(
  api: ApiClient,
  releaseId: string,
  signal: AbortSignal,
): Promise<ClientReleaseVerifyView> {
  return api.write(
    `/api/v1/desktop/client-releases/${encodeURIComponent(releaseId)}/verify`,
    {},
    `verify-release-${releaseId}-${crypto.randomUUID()}`,
    clientReleaseVerifyView,
    signal,
  );
}

export function getAssistantSettings(
  api: ApiClient,
  signal: AbortSignal,
): Promise<AssistantSettingsView> {
  return api.read("/api/v1/desktop/settings", assistantSettingsView, signal);
}

export function saveAssistantSettings(
  api: ApiClient,
  body: AssistantSettingsInput,
  key: string,
  signal: AbortSignal,
): Promise<AssistantSettingsView> {
  return api.write(
    "/api/v1/desktop/settings",
    body,
    key,
    assistantSettingsView,
    signal,
  );
}

export function revokeSession(
  api: ApiClient,
  desktopSessionId: string,
  body: DesktopSessionRevokeInput,
  key: string,
  signal: AbortSignal,
): Promise<DesktopSessionView> {
  return api.write(
    `/api/v1/desktop/sessions/${encodeURIComponent(desktopSessionId)}/revoke`,
    body,
    key,
    desktopSessionView,
    signal,
  );
}
