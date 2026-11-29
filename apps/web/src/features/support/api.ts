import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export interface TicketSummary {
  ticket_id: string;
  ticket_number: string;
  subject: string;
  member_name: string;
  assignee_id: string;
  assignee_name: string;
  status: string;
  status_label: string;
  channel: string;
  order_number: string | null;
  updated_at: string;
}

export interface TicketPage {
  items: TicketSummary[];
  next_cursor: string | null;
  total: number;
  as_of: string;
}

export interface TicketEventView {
  event_id: string;
  sequence: number;
  kind: string;
  title: string;
  detail: string;
  occurred_at: string;
  actor_id: string;
}

export interface CitedFact {
  label: string;
  value: string;
}

export interface ReplyView {
  reply_id: string;
  reply_number: string;
  ticket_id: string;
  content: string;
  basis: string;
  facts: CitedFact[];
  state: string;
  state_label: string;
  decision: string | null;
  decision_label: string | null;
  review_reason: string | null;
  channel_request_id: string | null;
  receipt_state: string | null;
  receipt_label: string | null;
  receipt: Record<string, string> | null;
  version: string;
  created_at: string;
  updated_at: string;
  confirmed_by: string | null;
  confirmed_at: string | null;
  sent_at: string | null;
  can_edit: boolean;
  can_confirm: boolean;
}

export interface TicketView {
  ticket_id: string;
  ticket_number: string;
  subject: string;
  member_name: string;
  assignee_id: string;
  assignee_name: string;
  order_id: string | null;
  order_number: string | null;
  channel: string;
  status: string;
  status_label: string;
  order_facts: CitedFact[];
  order_facts_version: string | null;
  order_facts_as_of: string | null;
  order_facts_valid_until: string | null;
  events: TicketEventView[];
  latest_reply: ReplyView | null;
  version: string;
  updated_at: string;
  can_reply: boolean;
}

export interface ReplyCreateInput {
  content: string;
  basis: string;
  facts: CitedFact[];
}

export interface ReplyConfirmInput {
  ticket_id?: string;
  decision: "approved" | "returned" | "deferred";
  reason: string;
  verified: boolean;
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

function search(input: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) {
    if (value === undefined || value === "") continue;
    query.set(key, String(value));
  }
  return query.toString();
}

const ticketSummary = validated<TicketSummary>(
  (value) =>
    isRecord(value) &&
    text(value.ticket_id) &&
    text(value.ticket_number) &&
    text(value.subject) &&
    text(value.member_name) &&
    text(value.assignee_id) &&
    text(value.assignee_name) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.channel) &&
    nullableText(value.order_number) &&
    text(value.updated_at),
);

const ticketPage = validated<TicketPage>(
  (value) =>
    isRecord(value) &&
    list(value.items, ticketSummary) &&
    nullableText(value.next_cursor) &&
    typeof value.total === "number" &&
    text(value.as_of),
);

const ticketEventView = validated<TicketEventView>(
  (value) =>
    isRecord(value) &&
    text(value.event_id) &&
    typeof value.sequence === "number" &&
    text(value.kind) &&
    text(value.title) &&
    text(value.detail) &&
    text(value.occurred_at) &&
    text(value.actor_id),
);

const citedFact = validated<CitedFact>(
  (value) => isRecord(value) && text(value.label) && text(value.value),
);

const replyView = validated<ReplyView>(
  (value) =>
    isRecord(value) &&
    text(value.reply_id) &&
    text(value.reply_number) &&
    text(value.ticket_id) &&
    text(value.content) &&
    text(value.basis) &&
    list(value.facts, citedFact) &&
    text(value.state) &&
    text(value.state_label) &&
    nullableText(value.decision) &&
    nullableText(value.decision_label) &&
    nullableText(value.review_reason) &&
    nullableText(value.channel_request_id) &&
    nullableText(value.receipt_state) &&
    nullableText(value.receipt_label) &&
    (value.receipt === null || isRecord(value.receipt)) &&
    text(value.version) &&
    text(value.created_at) &&
    text(value.updated_at) &&
    nullableText(value.confirmed_by) &&
    nullableText(value.confirmed_at) &&
    nullableText(value.sent_at) &&
    typeof value.can_edit === "boolean" &&
    typeof value.can_confirm === "boolean",
);

const ticketView = validated<TicketView>(
  (value) =>
    isRecord(value) &&
    text(value.ticket_id) &&
    text(value.ticket_number) &&
    text(value.subject) &&
    text(value.member_name) &&
    text(value.assignee_id) &&
    text(value.assignee_name) &&
    nullableText(value.order_id) &&
    nullableText(value.order_number) &&
    text(value.channel) &&
    text(value.status) &&
    text(value.status_label) &&
    list(value.order_facts, citedFact) &&
    nullableText(value.order_facts_version) &&
    nullableText(value.order_facts_as_of) &&
    nullableText(value.order_facts_valid_until) &&
    list(value.events, ticketEventView) &&
    (value.latest_reply === null || replyView(value.latest_reply)) &&
    text(value.version) &&
    text(value.updated_at) &&
    typeof value.can_reply === "boolean",
);

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function listTickets(
  api: ApiClient,
  input: {
    status?: string | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<TicketPage> {
  return api.read(
    `/api/v1/support/tickets?${search({
      status: input.status,
      query: input.query,
      cursor: input.cursor,
      limit: input.limit ?? 8,
    })}`,
    ticketPage,
    signal,
  );
}

export function getTicket(
  api: ApiClient,
  ticketId: string,
  signal: AbortSignal,
): Promise<TicketView> {
  return api.read(
    `/api/v1/support/tickets/${encodeURIComponent(ticketId)}`,
    ticketView,
    signal,
  );
}

export function createReply(
  api: ApiClient,
  ticketId: string,
  body: ReplyCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<ReplyView> {
  return api.write(
    `/api/v1/support/tickets/${encodeURIComponent(ticketId)}/replies`,
    body,
    key,
    replyView,
    signal,
  );
}

export function getReply(
  api: ApiClient,
  replyId: string,
  signal: AbortSignal,
): Promise<ReplyView> {
  return api.read(
    `/api/v1/support/replies/${encodeURIComponent(replyId)}`,
    replyView,
    signal,
  );
}

export function confirmReply(
  api: ApiClient,
  replyId: string,
  body: ReplyConfirmInput,
  key: string,
  signal: AbortSignal,
): Promise<ReplyView> {
  return api.write(
    `/api/v1/support/replies/${encodeURIComponent(replyId)}/confirm`,
    body,
    key,
    replyView,
    signal,
  );
}

export function replyResult(
  api: ApiClient,
  replyId: string,
  signal: AbortSignal,
): Promise<ReplyView> {
  return api.read(
    `/api/v1/support/replies/${encodeURIComponent(replyId)}/result`,
    replyView,
    signal,
  );
}
