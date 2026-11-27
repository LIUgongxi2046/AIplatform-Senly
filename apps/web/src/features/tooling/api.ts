import type { ValidateFunction } from "ajv";
import type { ToolingResourceIdentity } from "@senly/contracts/capabilities";
import type { ApiClient } from "../../lib/api";

export interface ApiView {
  api_id: string;
  resource_identity: ToolingResourceIdentity;
  name: string;
  category: string;
  direction: "Platform" | "Enterprise";
  direction_label: string;
  project_name: string;
  system: string;
  method: string;
  path: string;
  operation_id: string;
  version: string;
  stage: "Draft" | "PendingVerification" | "Published" | "Retained";
  stage_label: string;
  owner_name: string;
  scope: string;
  description: string;
  environment: string;
  revision: string;
  updated_at: string;
}

export interface ApiMetrics {
  total: number;
  platform: number;
  enterprise: number;
  attention: number;
}

export interface ApiPage {
  items: ApiView[];
  total: number;
  as_of: string;
  metrics: ApiMetrics;
}

export interface ApiRegistrationInput {
  name: string;
  category: string;
  direction: "Platform" | "Enterprise";
  project_name: string;
  system: string;
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  path: string;
  operation_id: string;
  version: string;
  scope: string;
  description: string;
  environment: string;
}

export interface ToolFieldView {
  name: string;
  type: string;
  required: boolean;
  constraint: string;
}

export interface ToolVersionView {
  version: string;
  registered_at: string;
  actor: string;
  change_note: string;
  status: string;
}

export interface ToolPolicyView {
  write_mode: "read_only" | "confirm_and_approval";
  resource_scope: string;
  credential_ref: string;
  approval_required: boolean;
  idempotency_key_field: string;
  result_query: string;
  postcondition: string;
  parameter_consistency: string;
}

export interface ToolView {
  tool_id: string;
  resource_identity: ToolingResourceIdentity;
  name: string;
  category: string;
  system: string;
  protocol: "REST" | "MCP";
  operation: string;
  mode: "Read" | "Write";
  mode_label: string;
  version: string;
  status: "Draft" | "Verified" | "Enabled" | "Disabled";
  status_label: string;
  scope: string;
  resource_scope: string;
  credential_ref: string;
  owner_name: string;
  revision: string;
  updated_at: string;
  api_id: string | null;
  mcp_service_id: string | null;
}

export interface CallView {
  call_id: string;
  tool_id: string;
  kind: "REST" | "MCP";
  decision: "Allow" | "Ask" | "Deny";
  decision_reason: string;
  outcome: "Succeeded" | "Failed" | "Rejected" | "Waiting" | "Unknown";
  outcome_label: string;
  http_status: number | null;
  parameter_fingerprint: string;
  source_version: string | null;
  request_revision: number | null;
  idempotency_key: string;
  request: Record<string, unknown> | null;
  response: Record<string, unknown> | null;
  is_error: boolean;
  reused: boolean;
  confirmation_ref: string | null;
  created_at: string;
  executed_at: string | null;
  duration_ms: number | null;
  actor_name: string;
}

export interface VerificationCaseView {
  case_code: string;
  scenario: string;
  parameters: Record<string, unknown>;
  http_status: number | null;
  response: Record<string, unknown> | null;
  check_result: string;
  conclusion: "Passed" | "Failed" | "Pending" | "NotExecuted";
  call_id: string | null;
  executed_at: string;
}

export interface VerificationReport {
  tool_id: string;
  tool_version: string;
  executed_at: string;
  cases: VerificationCaseView[];
  passed: number;
  failed: number;
  pending: number;
  conclusion: string;
}

export interface ToolDetailView extends ToolView {
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  published_fields: ToolFieldView[];
  policy: ToolPolicyView;
  versions: ToolVersionView[];
  verification_state: "NotRun" | "Passed" | "Failed";
  verification: VerificationReport | null;
  calls: CallView[];
  draft_schema: Record<string, unknown> | null;
  draft_revision: string | null;
  draft_owner: string | null;
  draft_saved_at: string | null;
  policy_draft: ToolPolicyView | null;
  policy_draft_owner: string | null;
  policy_draft_at: string | null;
  can_edit: boolean;
  can_invoke: boolean;
}

export interface ToolMetrics {
  tools: number;
  controlled_actions: number;
  protocols: number;
  boundary_cases: number;
}

export interface ToolPage {
  items: ToolView[];
  total: number;
  as_of: string;
  metrics: ToolMetrics;
}

export interface ToolRegistrationInput {
  name: string;
  category: string;
  system: string;
  protocol: "REST" | "MCP";
  operation: string;
  mode: "Read" | "Write";
  scope: string;
  resource_scope: string;
  credential_ref: string;
  input_schema: Record<string, unknown>;
  api_id: string | null;
}

export interface ToolCallInput {
  arguments: Record<string, unknown>;
  idempotency_key: string;
}

export interface ToolSchemaInput {
  input_schema: Record<string, unknown>;
  change_note: string;
}

export interface ToolPolicyInput {
  resource_scope: string;
  credential_ref: string;
  write_mode: "read_only" | "confirm_and_approval";
}

export interface ApiGrantView {
  grant_id: string;
  api_id: string;
  project_name: string;
  consumer: string;
  environment: string;
  scope: string;
  rpm: number;
  daily_budget: string;
  expires_at: string;
  status: string;
  status_label: string;
  applicant: string;
  reviewer: string | null;
  credential_ref: string | null;
  reason: string;
}

export interface ApiEnvironmentView {
  environment: string;
  version: string;
  scope: string;
  endpoint: string;
}

export interface ApiErrorContract {
  status: string;
  meaning: string;
  handling: string;
}

export interface ApiDetailView extends ApiView {
  environments: ApiEnvironmentView[];
  grants: ApiGrantView[];
  errors: ApiErrorContract[];
}

export interface ApiVersionView {
  version: string;
  registered_at: string;
  actor: string;
  change_note: string;
  status: string;
}

export interface ApiDocField {
  name: string;
  type: string;
  required: boolean;
  description: string;
}

export interface ApiDocumentView {
  api_id: string;
  name: string;
  environment: string;
  method: string;
  path: string;
  operation_id: string;
  version: string;
  summary: string;
  server_url: string;
  security: string[];
  request_fields: ApiDocField[];
  request_schema: Record<string, unknown>;
  request_example: Record<string, unknown> | null;
  response_schema: Record<string, unknown> | null;
  response_example: Record<string, unknown> | null;
  response_note: string;
  errors: ApiErrorContract[];
  last_call: CallView | null;
}

export interface ContractCheckView {
  ok: boolean;
  message: string;
  details: string[];
}

export interface McpCapabilityView {
  kind: "Tool" | "Resource" | "Prompt";
  name: string;
  title: string;
  description: string;
  schema: Record<string, unknown> | null;
  read_only: boolean | null;
  resource_uri: string | null;
  mime_type: string | null;
  arguments: string[];
  content: string | null;
}

export interface McpServiceView {
  service_id: string;
  name: string;
  protocol_version: string;
  transport: "streamable_http" | "stdio";
  transport_label: string;
  endpoint: string;
  command: string | null;
  credential_ref: string;
  scope: "PlatformShared" | "ProjectDedicated";
  scope_label: string;
  test_role: string;
  supported_versions: string[];
  status: string;
  compatible: boolean;
  capability_counts: Record<string, number>;
  revision: string;
  updated_at: string;
}

export interface McpServiceInput {
  name: string;
  protocol_version: string;
  transport: "streamable_http" | "stdio";
  endpoint: string;
  command: string | null;
  credential_ref: string;
  scope: "PlatformShared" | "ProjectDedicated";
  test_role: string;
  supported_versions: string[];
}

export interface McpDiscoveryView {
  service_id: string;
  protocol_version: string;
  transport: string;
  capabilities: McpCapabilityView[];
  counts: Record<string, number>;
  server_name: string;
  server_version: string;
  result_ref: string;
  discovered_at: string;
}

export interface McpCallView {
  call_id: string;
  service_id: string;
  tool: string;
  decision: "Allow" | "Ask" | "Deny";
  decision_reason: string;
  outcome: string;
  outcome_label: string;
  request: Record<string, unknown>;
  response: Record<string, unknown> | null;
  is_error: boolean;
  created_at: string;
}

export interface McpResourceReadView {
  uri: string;
  title: string;
  mime_type: string;
  body: Record<string, unknown> | string;
  version: string;
  access_note: string;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asValidator<T>(guard: (value: unknown) => value is T): ValidateFunction<T> {
  return guard as unknown as ValidateFunction<T>;
}

function isApiView(value: unknown): value is ApiView {
  return (
    isObject(value) &&
    typeof value.api_id === "string" &&
    typeof value.name === "string" &&
    typeof value.method === "string" &&
    typeof value.path === "string" &&
    typeof value.operation_id === "string" &&
    typeof value.scope === "string"
  );
}

function isApiPage(value: unknown): value is ApiPage {
  return (
    isObject(value) &&
    Array.isArray(value.items) &&
    value.items.every(isApiView) &&
    isObject(value.metrics) &&
    typeof value.total === "number"
  );
}

function isToolView(value: unknown): value is ToolView {
  return (
    isObject(value) &&
    typeof value.tool_id === "string" &&
    typeof value.name === "string" &&
    typeof value.protocol === "string" &&
    typeof value.mode === "string" &&
    typeof value.status === "string" &&
    typeof value.scope === "string"
  );
}

function isToolPage(value: unknown): value is ToolPage {
  return (
    isObject(value) &&
    Array.isArray(value.items) &&
    value.items.every(isToolView) &&
    isObject(value.metrics) &&
    typeof value.total === "number"
  );
}

function isToolDetailView(value: unknown): value is ToolDetailView {
  return (
    isToolView(value) &&
    isObject(value) &&
    isObject(value.input_schema) &&
    isObject(value.output_schema) &&
    Array.isArray(value.calls)
  );
}

function isCallView(value: unknown): value is CallView {
  return (
    isObject(value) &&
    typeof value.call_id === "string" &&
    typeof value.tool_id === "string" &&
    typeof value.decision === "string" &&
    typeof value.outcome === "string"
  );
}

function isVerificationReport(value: unknown): value is VerificationReport {
  return (
    isObject(value) &&
    typeof value.tool_id === "string" &&
    Array.isArray(value.cases) &&
    typeof value.conclusion === "string"
  );
}

export const toolPageValidator = asValidator(isToolPage);
export const apiPageValidator = asValidator(isApiPage);

export function listApis(
  api: ApiClient,
  signal: AbortSignal,
  filters: { query?: string; direction?: string; status?: string } = {},
) {
  const params = new URLSearchParams();
  if (filters.query) params.set("query", filters.query);
  if (filters.direction) params.set("direction", filters.direction);
  if (filters.status) params.set("status", filters.status);
  return api.read(
    `/api/v1/tooling/apis${params.size ? `?${params}` : ""}`,
    apiPageValidator,
    signal,
  );
}

export function registerApi(
  api: ApiClient,
  body: ApiRegistrationInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/tooling/apis",
    body,
    key,
    asValidator(isApiView),
    signal,
  );
}

export function listTools(
  api: ApiClient,
  signal: AbortSignal,
  filters: { query?: string; status?: string; category?: string } = {},
) {
  const params = new URLSearchParams();
  if (filters.query) params.set("query", filters.query);
  if (filters.status) params.set("status", filters.status);
  if (filters.category) params.set("category", filters.category);
  return api.read(
    `/api/v1/tooling/tools${params.size ? `?${params}` : ""}`,
    toolPageValidator,
    signal,
  );
}

export function getTool(
  api: ApiClient,
  toolId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/tooling/tools/${encodeURIComponent(toolId)}`,
    asValidator(isToolDetailView),
    signal,
  );
}

export function registerTool(
  api: ApiClient,
  body: ToolRegistrationInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/tooling/tools",
    body,
    key,
    asValidator(isToolDetailView),
    signal,
  );
}

export function verifyTool(
  api: ApiClient,
  toolId: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/tooling/tools/${encodeURIComponent(toolId)}/verify`,
    {},
    key,
    asValidator(isVerificationReport),
    signal,
  );
}

export function callTool(
  api: ApiClient,
  toolId: string,
  body: ToolCallInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/tooling/tools/${encodeURIComponent(toolId)}/calls`,
    body,
    key,
    asValidator(isCallView),
    signal,
  );
}

export function listToolCalls(
  api: ApiClient,
  toolId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/tooling/tools/${encodeURIComponent(toolId)}/calls`,
    asValidator((value): value is CallView[] => Array.isArray(value) && value.every(isCallView)),
    signal,
  );
}

export function saveToolSchema(
  api: ApiClient,
  toolId: string,
  revision: string,
  body: ToolSchemaInput,
  key: string,
  signal: AbortSignal,
): Promise<ToolDetailView> {
  return api.patchVersioned(
    `/api/v1/tooling/tools/${encodeURIComponent(toolId)}`,
    body,
    key,
    revision,
    asValidator(isToolDetailView),
    signal,
  );
}

export function saveToolPolicy(
  api: ApiClient,
  toolId: string,
  revision: string,
  body: ToolPolicyInput,
  key: string,
  signal: AbortSignal,
): Promise<ToolDetailView> {
  return api.writeVersioned(
    `/api/v1/tooling/tools/${encodeURIComponent(toolId)}/policy`,
    body,
    key,
    revision,
    asValidator(isToolDetailView),
    signal,
  );
}

const isApiDetailView = (value: unknown): value is ApiDetailView =>
  isApiView(value) &&
  isObject(value) &&
  Array.isArray(value.environments) &&
  Array.isArray(value.grants) &&
  Array.isArray(value.errors);

const isApiVersionView = (value: unknown): value is ApiVersionView =>
  isObject(value) && typeof value.version === "string" && typeof value.status === "string";

const isApiDocumentView = (value: unknown): value is ApiDocumentView =>
  isObject(value) &&
  typeof value.api_id === "string" &&
  typeof value.method === "string" &&
  typeof value.path === "string";

const isContractCheckView = (value: unknown): value is ContractCheckView =>
  isObject(value) && typeof value.ok === "boolean" && typeof value.message === "string";

const isMcpServiceView = (value: unknown): value is McpServiceView =>
  isObject(value) && typeof value.service_id === "string" && typeof value.name === "string";

const isMcpCapabilityView = (value: unknown): value is McpCapabilityView =>
  isObject(value) && typeof value.kind === "string" && typeof value.name === "string";

const isMcpDiscoveryView = (value: unknown): value is McpDiscoveryView =>
  isObject(value) && typeof value.service_id === "string" && Array.isArray(value.capabilities);

const isMcpCallView = (value: unknown): value is McpCallView =>
  isObject(value) && typeof value.call_id === "string" && typeof value.tool === "string";

const isMcpResourceReadView = (value: unknown): value is McpResourceReadView =>
  isObject(value) && typeof value.uri === "string" && typeof value.title === "string";

export function getApi(
  api: ApiClient,
  apiId: string,
  signal: AbortSignal,
): Promise<ApiDetailView> {
  return api.read(
    `/api/v1/tooling/apis/${encodeURIComponent(apiId)}`,
    asValidator(isApiDetailView),
    signal,
  );
}

export function listApiVersions(
  api: ApiClient,
  apiId: string,
  signal: AbortSignal,
): Promise<ApiVersionView[]> {
  return api.read(
    `/api/v1/tooling/apis/${encodeURIComponent(apiId)}/versions`,
    asValidator(
      (value): value is ApiVersionView[] =>
        Array.isArray(value) && value.every(isApiVersionView),
    ),
    signal,
  );
}

export function getApiDocument(
  api: ApiClient,
  apiId: string,
  environment: string,
  signal: AbortSignal,
): Promise<ApiDocumentView> {
  const params = new URLSearchParams({ environment });
  return api.read(
    `/api/v1/tooling/apis/${encodeURIComponent(apiId)}/document?${params}`,
    asValidator(isApiDocumentView),
    signal,
  );
}

export function checkApiContract(
  api: ApiClient,
  apiId: string,
  body: { environment: string; body: Record<string, unknown> },
  key: string,
  signal: AbortSignal,
): Promise<ContractCheckView> {
  return api.write(
    `/api/v1/tooling/apis/${encodeURIComponent(apiId)}/contract-check`,
    body,
    key,
    asValidator(isContractCheckView),
    signal,
  );
}

export function listMcpServices(
  api: ApiClient,
  signal: AbortSignal,
): Promise<McpServiceView[]> {
  return api.read(
    "/api/v1/tooling/mcp/services",
    asValidator(
      (value): value is McpServiceView[] =>
        Array.isArray(value) && value.every(isMcpServiceView),
    ),
    signal,
  );
}

export function saveMcpService(
  api: ApiClient,
  body: McpServiceInput,
  key: string,
  signal: AbortSignal,
): Promise<McpServiceView> {
  return api.write(
    "/api/v1/tooling/mcp/services",
    body,
    key,
    asValidator(isMcpServiceView),
    signal,
  );
}

export function discoverMcpCapabilities(
  api: ApiClient,
  serviceId: string,
  key: string,
  signal: AbortSignal,
): Promise<McpDiscoveryView> {
  return api.write(
    `/api/v1/tooling/mcp/services/${encodeURIComponent(serviceId)}/discover`,
    {},
    key,
    asValidator(isMcpDiscoveryView),
    signal,
  );
}

export function listMcpCapabilities(
  api: ApiClient,
  serviceId: string,
  signal: AbortSignal,
): Promise<McpCapabilityView[]> {
  return api.read(
    `/api/v1/tooling/mcp/services/${encodeURIComponent(serviceId)}/capabilities`,
    asValidator(
      (value): value is McpCapabilityView[] =>
        Array.isArray(value) && value.every(isMcpCapabilityView),
    ),
    signal,
  );
}

export function readMcpResource(
  api: ApiClient,
  serviceId: string,
  uri: string,
  key: string,
  signal: AbortSignal,
): Promise<McpResourceReadView> {
  return api.write(
    `/api/v1/tooling/mcp/services/${encodeURIComponent(serviceId)}/resources/read`,
    { uri },
    key,
    asValidator(isMcpResourceReadView),
    signal,
  );
}

export function callMcpTool(
  api: ApiClient,
  serviceId: string,
  body: { tool: string; arguments: Record<string, unknown>; consent: boolean },
  key: string,
  signal: AbortSignal,
): Promise<McpCallView> {
  return api.write(
    `/api/v1/tooling/mcp/services/${encodeURIComponent(serviceId)}/calls`,
    body,
    key,
    asValidator(isMcpCallView),
    signal,
  );
}
