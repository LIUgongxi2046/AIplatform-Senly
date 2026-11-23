import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type ObjectStatus =
  | "Draft"
  | "Validating"
  | "Ready"
  | "Published"
  | "Disabled"
  | "Failed";

export type ObjectKind =
  | "OBJECT_TYPE"
  | "RELATION_TYPE"
  | "METRIC"
  | "IDENTITY_MAPPING";

export type RuleKind = "COMPUTATION_RULE" | "ACTION";

export interface ObjectView {
  object_id: string;
  version: string;
  name: string;
  kind: string;
  kind_label: string;
  identifier: string;
  fields_text: string;
  relation_endpoint: string;
  cardinality: string;
  valid_from: string;
  valid_until: string | null;
  source_mapping: string;
  permission: string;
  status: string;
  status_label: string;
  validation_state: string;
  validation_label: string;
  owner_id: string;
  owner_name: string;
  created_at: string;
  updated_at: string;
}

export interface ObjectPage {
  items: ObjectView[];
  next_cursor: string | null;
}

export interface RuleView {
  rule_id: string;
  version: string;
  name: string;
  kind: string;
  kind_label: string;
  inputs_text: string;
  outputs_text: string;
  unit: string;
  subject: string;
  approval: string;
  tool: string;
  unique_key: string;
  completion_state: string;
  description: string;
  status: string;
  status_label: string;
  validation_state: string;
  validation_label: string;
  owner_id: string;
  owner_name: string;
  created_at: string;
  updated_at: string;
}

export interface RulePage {
  items: RuleView[];
  next_cursor: string | null;
}

export interface ConsumerView {
  consumer_id: string;
  resource_id: string;
  name: string;
  kind: string;
  revision: string;
  impact: string;
}

export interface ConsumerPage {
  items: ConsumerView[];
  next_cursor: string | null;
}

export interface RelationView {
  relation_id: string;
  subject_id: string;
  object_id: string;
  relation_label: string;
  cardinality: string;
  constraint_text: string;
  source_batch: string;
  status: string;
  status_label: string;
  valid_from: string;
  valid_until: string | null;
}

export interface RelationPage {
  items: RelationView[];
  next_cursor: string | null;
}

export interface ImpactView {
  resource_id: string;
  resource_name: string;
  current_version: string;
  consumers: ConsumerView[];
  relations: RelationView[];
  open_work_count: number;
  compatible: boolean;
  compatibility_note: string;
}

export interface ObjectInput {
  name: string;
  kind: ObjectKind;
  identifier: string;
  fields_text: string;
  relation_endpoint: string;
  cardinality: string;
  valid_from: string;
  valid_until: string | null;
  source_mapping: string;
  permission: string;
}

export interface RuleInput {
  name: string;
  kind: RuleKind;
  inputs_text: string;
  outputs_text: string;
  unit: string;
  subject: string;
  approval: string;
  tool: string;
  unique_key: string;
  completion_state: string;
  description: string;
}

export interface ValidateInput {
  reason: string;
}

export interface PublishInput {
  reason: string;
  compatibility: string;
  impact_snapshot: string;
  review: string;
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

const objectView = validated<ObjectView>(
  (value) =>
    isRecord(value) &&
    text(value.object_id) &&
    text(value.version) &&
    text(value.name) &&
    text(value.kind) &&
    text(value.kind_label) &&
    text(value.identifier) &&
    text(value.fields_text) &&
    text(value.relation_endpoint) &&
    text(value.cardinality) &&
    text(value.valid_from) &&
    nullableText(value.valid_until) &&
    text(value.source_mapping) &&
    text(value.permission) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.validation_state) &&
    text(value.validation_label) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const ruleView = validated<RuleView>(
  (value) =>
    isRecord(value) &&
    text(value.rule_id) &&
    text(value.version) &&
    text(value.name) &&
    text(value.kind) &&
    text(value.kind_label) &&
    text(value.inputs_text) &&
    text(value.outputs_text) &&
    text(value.unit) &&
    text(value.subject) &&
    text(value.approval) &&
    text(value.tool) &&
    text(value.unique_key) &&
    text(value.completion_state) &&
    text(value.description) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.validation_state) &&
    text(value.validation_label) &&
    text(value.owner_id) &&
    text(value.owner_name) &&
    text(value.created_at) &&
    text(value.updated_at),
);

const consumerView = validated<ConsumerView>(
  (value) =>
    isRecord(value) &&
    text(value.consumer_id) &&
    text(value.resource_id) &&
    text(value.name) &&
    text(value.kind) &&
    text(value.revision) &&
    text(value.impact),
);

const relationView = validated<RelationView>(
  (value) =>
    isRecord(value) &&
    text(value.relation_id) &&
    text(value.subject_id) &&
    text(value.object_id) &&
    text(value.relation_label) &&
    text(value.cardinality) &&
    text(value.constraint_text) &&
    text(value.source_batch) &&
    text(value.status) &&
    text(value.status_label) &&
    text(value.valid_from) &&
    nullableText(value.valid_until),
);

function pageOf(checkItem: (value: unknown) => boolean): (value: unknown) => boolean {
  return (value) =>
    isRecord(value) &&
    list(value.items, checkItem) &&
    nullableText(value.next_cursor);
}

const objectPage = validated<ObjectPage>(pageOf((item) => objectView(item)));
const rulePage = validated<RulePage>(pageOf((item) => ruleView(item)));
const consumerPage = validated<ConsumerPage>(pageOf((item) => consumerView(item)));
const relationPage = validated<RelationPage>(pageOf((item) => relationView(item)));
const impactView = validated<ImpactView>(
  (value) =>
    isRecord(value) &&
    text(value.resource_id) &&
    text(value.resource_name) &&
    text(value.current_version) &&
    list(value.consumers, (item) => consumerView(item)) &&
    list(value.relations, (item) => relationView(item)) &&
    typeof value.open_work_count === "number" &&
    typeof value.compatible === "boolean" &&
    text(value.compatibility_note),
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

export function listObjects(
  api: ApiClient,
  input: {
    status?: ObjectStatus | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<ObjectPage> {
  return api.read(
    `/api/v1/objects?${search(input)}`,
    objectPage,
    signal,
  );
}

export function getObject(
  api: ApiClient,
  object_id: string,
  signal: AbortSignal,
): Promise<ObjectView> {
  return api.read(
    `/api/v1/objects/${encodeURIComponent(object_id)}`,
    objectView,
    signal,
  );
}

export function createObject(
  api: ApiClient,
  body: ObjectInput,
  key: string,
  signal: AbortSignal,
): Promise<ObjectView> {
  return api.write("/api/v1/objects", body, key, objectView, signal);
}

export function validateObject(
  api: ApiClient,
  object_id: string,
  body: ValidateInput,
  key: string,
  signal: AbortSignal,
): Promise<ObjectView> {
  return api.write(
    `/api/v1/objects/${encodeURIComponent(object_id)}/validate`,
    body,
    key,
    objectView,
    signal,
  );
}

export function publishObject(
  api: ApiClient,
  object_id: string,
  body: PublishInput,
  key: string,
  signal: AbortSignal,
): Promise<ObjectView> {
  return api.write(
    `/api/v1/objects/${encodeURIComponent(object_id)}/publish`,
    body,
    key,
    objectView,
    signal,
  );
}

export function listObjectConsumers(
  api: ApiClient,
  object_id: string,
  signal: AbortSignal,
): Promise<ConsumerPage> {
  return api.read(
    `/api/v1/objects/${encodeURIComponent(object_id)}/consumers`,
    consumerPage,
    signal,
  );
}

export function getObjectImpact(
  api: ApiClient,
  object_id: string,
  signal: AbortSignal,
): Promise<ImpactView> {
  return api.read(
    `/api/v1/objects/${encodeURIComponent(object_id)}/impact`,
    impactView,
    signal,
  );
}

export async function resolveObject(
  api: ApiClient,
  identifier: string,
  signal: AbortSignal,
): Promise<ObjectView | null> {
  const page = await listObjects(api, { query: identifier, limit: 20 }, signal);
  return page.items.find((item) => item.identifier === identifier) ?? null;
}

export function listRelations(
  api: ApiClient,
  signal: AbortSignal,
): Promise<RelationPage> {
  return api.read("/api/v1/relations", relationPage, signal);
}

export function listRules(
  api: ApiClient,
  input: {
    status?: ObjectStatus | undefined;
    query?: string | undefined;
    cursor?: string | undefined;
    limit?: number | undefined;
  },
  signal: AbortSignal,
): Promise<RulePage> {
  return api.read(
    `/api/v1/rules?${search(input)}`,
    rulePage,
    signal,
  );
}

export function createRule(
  api: ApiClient,
  body: RuleInput,
  key: string,
  signal: AbortSignal,
): Promise<RuleView> {
  return api.write("/api/v1/rules", body, key, ruleView, signal);
}
