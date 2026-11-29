import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface RecipientReceiptView {
  member_id: string;
  member_name: string;
  status: string;
  reason: string | null;
}

export interface OutreachView {
  request_id: string;
  campaign_id: string;
  crm_application_number: string;
  content_version: string;
  channel: string;
  intended_count: number;
  sent_count: number;
  excluded_count: number;
  failed_count: number;
  unknown_count: number;
  state: string;
  recipient_receipts: RecipientReceiptView[];
  source_receipt: Record<string, string> | null;
  created_at: string;
  updated_at: string;
}

export interface CampaignView {
  campaign_id: string;
  campaign_code: string;
  title: string;
  purpose: string;
  crm_grant_ref: string;
  segment_condition: string;
  target_region: string;
  channel: string;
  unsubscribe_rule: string;
  scope_as_of: string;
  reachable_count: number;
  excluded_count: number;
  planned_date: string;
  content_version: string;
  draft_content: string;
  reviewer_name: string | null;
  review_decision: string | null;
  review_basis: string | null;
  approved_content_version: string | null;
  status: string;
  status_label: string;
  latest_outreach: OutreachView | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface CampaignPage {
  items: CampaignView[];
  next_cursor: string | null;
  total: number;
}

export interface GeneratedCopyView {
  campaign_id: string;
  draft_content: string;
  basis: string;
  model_run_id: string | null;
  model_call_id: string | null;
  model_version: string | null;
}

export interface MemberConsentView {
  member_id: string;
  member_name: string;
  region: string;
  consent_active: boolean;
  unsubscribed: boolean;
  updated_at: string;
}

export interface CampaignCreateInput {
  title: string;
  purpose: string;
  crm_grant_ref: string;
  segment_condition: string;
  target_region: string;
  channel: "企业微信" | "短信";
  unsubscribe_rule: string;
  planned_date: string;
  draft_content: string;
}

export interface SegmentUpdateInput {
  segment_condition: string;
  target_region: string;
  channel: "企业微信" | "短信";
  unsubscribe_rule: string;
}

export interface ContentUpdateInput {
  draft_content: string;
  content_version: string;
}

export interface ReviewInput {
  decision: "确认当前记录" | "退回补充材料" | "暂缓处理";
  basis: string;
  verified: boolean;
}

export interface OutreachInput {
  content_version: string;
  simulate_outcome: "delivered" | "partial_failure" | "unknown";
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

function isOutreach(value: unknown): boolean {
  return (
    isRecord(value) &&
    text(value.request_id) &&
    text(value.campaign_id) &&
    text(value.crm_application_number) &&
    text(value.content_version) &&
    text(value.channel) &&
    num(value.intended_count) &&
    num(value.sent_count) &&
    num(value.excluded_count) &&
    num(value.failed_count) &&
    num(value.unknown_count) &&
    text(value.state) &&
    Array.isArray(value.recipient_receipts) &&
    (value.source_receipt === null || (isRecord(value.source_receipt) && Object.values(value.source_receipt).every(text)))
  );
}

const campaignView = validated<CampaignView>(
  (value) =>
    isRecord(value) &&
    text(value.campaign_id) &&
    text(value.campaign_code) &&
    text(value.title) &&
    text(value.purpose) &&
    text(value.crm_grant_ref) &&
    text(value.segment_condition) &&
    text(value.target_region) &&
    text(value.channel) &&
    text(value.unsubscribe_rule) &&
    text(value.scope_as_of) &&
    num(value.reachable_count) &&
    num(value.excluded_count) &&
    text(value.planned_date) &&
    text(value.content_version) &&
    text(value.draft_content) &&
    nullableText(value.reviewer_name) &&
    nullableText(value.review_decision) &&
    nullableText(value.review_basis) &&
    nullableText(value.approved_content_version) &&
    text(value.status) &&
    text(value.status_label) &&
    (value.latest_outreach === null || isOutreach(value.latest_outreach)) &&
    Number.isSafeInteger(value.version),
);

const campaignPage = validated<CampaignPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => campaignView(item)) &&
    nullableText(value.next_cursor) &&
    num(value.total),
);

const outreachView = validated<OutreachView>(isOutreach);

const generatedCopyView = validated<GeneratedCopyView>(
  (value) =>
    isRecord(value) &&
    text(value.campaign_id) &&
    text(value.draft_content) &&
    text(value.basis) &&
    nullableText(value.model_run_id) &&
    nullableText(value.model_call_id) &&
    nullableText(value.model_version),
);

const memberConsentView = validated<MemberConsentView>(
  (value) =>
    isRecord(value) &&
    text(value.member_id) &&
    text(value.member_name) &&
    text(value.region) &&
    typeof value.consent_active === "boolean" &&
    typeof value.unsubscribed === "boolean" &&
    text(value.updated_at),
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

export function listCampaigns(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<CampaignPage> {
  const qs = search({ limit: input.limit ?? 20, ...input });
  return api.read(`/api/v1/membership/campaigns?${qs}`, campaignPage, signal);
}

export function getCampaign(
  api: ApiClient,
  campaignId: string,
  signal: AbortSignal,
): Promise<CampaignView> {
  return api.read(
    `/api/v1/membership/campaigns/${encodeURIComponent(campaignId)}`,
    campaignView,
    signal,
  );
}

export function createCampaign(
  api: ApiClient,
  body: CampaignCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<CampaignView> {
  return api.write("/api/v1/membership/campaigns", body, key, campaignView, signal);
}

export function updateSegment(
  api: ApiClient,
  campaignId: string,
  body: SegmentUpdateInput,
  key: string,
  signal: AbortSignal,
): Promise<CampaignView> {
  return api.write(
    `/api/v1/membership/campaigns/${encodeURIComponent(campaignId)}/segment`,
    body,
    key,
    campaignView,
    signal,
  );
}

export function updateContent(
  api: ApiClient,
  campaignId: string,
  body: ContentUpdateInput,
  key: string,
  signal: AbortSignal,
): Promise<CampaignView> {
  return api.write(
    `/api/v1/membership/campaigns/${encodeURIComponent(campaignId)}/content`,
    body,
    key,
    campaignView,
    signal,
  );
}

export function generateCopy(
  api: ApiClient,
  campaignId: string,
  instruction: string,
  key: string,
  signal: AbortSignal,
): Promise<GeneratedCopyView> {
  return api.write(
    `/api/v1/membership/campaigns/${encodeURIComponent(campaignId)}/generate-copy`,
    { instruction },
    key,
    generatedCopyView,
    signal,
  );
}

export function reviewCampaign(
  api: ApiClient,
  campaignId: string,
  body: ReviewInput,
  key: string,
  signal: AbortSignal,
): Promise<CampaignView> {
  return api.write(
    `/api/v1/membership/campaigns/${encodeURIComponent(campaignId)}/review`,
    body,
    key,
    campaignView,
    signal,
  );
}

export function submitOutreach(
  api: ApiClient,
  campaignId: string,
  body: OutreachInput,
  key: string,
  signal: AbortSignal,
): Promise<OutreachView> {
  return api.write(
    `/api/v1/membership/campaigns/${encodeURIComponent(campaignId)}/outreach`,
    body,
    key,
    outreachView,
    signal,
  );
}

export function getOutreach(
  api: ApiClient,
  requestId: string,
  signal: AbortSignal,
): Promise<OutreachView> {
  return api.read(
    `/api/v1/membership/outreach/${encodeURIComponent(requestId)}`,
    outreachView,
    signal,
  );
}

export function queryOutreachReceipt(
  api: ApiClient,
  requestId: string,
  key: string,
  signal: AbortSignal,
): Promise<OutreachView> {
  return api.write(
    `/api/v1/membership/outreach/${encodeURIComponent(requestId)}/query-receipt`,
    {},
    key,
    outreachView,
    signal,
  );
}

export function revokeMemberConsent(
  api: ApiClient,
  memberId: string,
  reason: string,
  key: string,
  signal: AbortSignal,
): Promise<MemberConsentView> {
  return api.write(
    `/api/v1/membership/consents/${encodeURIComponent(memberId)}/revoke`,
    { reason, unsubscribed: true },
    key,
    memberConsentView,
    signal,
  );
}
