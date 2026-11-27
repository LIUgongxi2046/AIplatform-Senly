import { Ajv2020 } from "ajv/dist/2020.js";
import type {
  AcceptResourceInput,
  CasePage,
  CaseView,
  CompleteResourceInput,
  HandoffCreateInput,
  HandoffPage,
  HandoffView,
  ReopenResourceInput,
  ReturnResourceInput,
  WorkItemPage,
  WorkItemView,
} from "@senly/contracts/cases";
import type { ApiClient } from "../../lib/api";
import { validator } from "../../lib/schema";

export type CaseMode =
  | "reminder"
  | "investigation"
  | "resource_plan"
  | "multi_position"
  | "multi_organization"
  | "finance_discrepancy"
  | "hr_service"
  | "legal_material";

export type CaseDecision = "confirm" | "return_materials" | "hold";
export type CountersignDecision = "Approved" | "Rejected" | "Returned";

export interface DecisionRecord {
  decision: CaseDecision;
  reason: string;
  verified: boolean;
  result_refs: string[];
  decided_at: string;
  decision_ref: string;
}

export interface ReminderProfile {
  mode: "reminder";
  stage: string;
  decision: DecisionRecord | null;
  rule_ref: string;
  trigger_key: string;
  priority_reason: string;
  excluded_reason: string | null;
}

export interface InvestigationProfile {
  mode: "investigation";
  stage: string;
  decision: DecisionRecord | null;
  object_type: string;
  query_scope: string;
  filters: Record<string, string>;
  data_as_of: string;
  snapshot_ref: string;
  object_ids: string[];
  conclusion: string | null;
  plan_options: string[];
  selected_plan: string | null;
  resource_constraint: string | null;
}

export interface PlanOption {
  name: string;
  parameter_summary: string;
  cost: string;
  estimated_benefit: string;
  benefit_is_estimate: true;
  constraints_satisfied: boolean;
}

export interface AdjustmentRecord {
  reason: string;
  changed_by: string;
  changed_at: string;
}

export interface ResourcePlanProfile {
  mode: "resource_plan";
  stage: string;
  decision: DecisionRecord | null;
  objective: string;
  resource_refs: string[];
  constraint_version: string;
  constraints_satisfied: boolean;
  plans: PlanOption[];
  selected_plan: string | null;
  adjustments: AdjustmentRecord[];
  approval_ref: string | null;
}

export interface PositionRole {
  role: string;
  required: boolean;
  parallel: boolean;
}

export interface PartialResult {
  role: string;
  result_ref: string;
  recorded_at: string;
}

export interface MultiPositionProfile {
  mode: "multi_position";
  stage: string;
  decision: DecisionRecord | null;
  roles: PositionRole[];
  partial_results: PartialResult[];
}

export interface OrganizationShare {
  organization_id: string;
  shared_fields: string[];
  shared_actions: string[];
  state: "Invited" | "Joined" | "Exited";
  exited_at: string | null;
}

export interface MultiOrganizationProfile {
  mode: "multi_organization";
  stage: string;
  decision: DecisionRecord | null;
  shares: OrganizationShare[];
  private_field_policy: string;
  unresolved_organization_ids: string[];
}

export interface FinanceCheckItem {
  name: string;
  source_location: string;
  fact: string;
  owner: string;
}

export interface FinanceDisposalItem {
  object_name: string;
  expected: string;
  boundary: string;
  verified: boolean;
}

export interface FinanceDisposal {
  explanation: string;
  evidence_refs: string[];
  approval_ref: string;
  decided_at: string;
  decision_ref: string;
}

export interface FinanceProfile {
  mode: "finance_discrepancy";
  stage: string;
  decision: DecisionRecord | null;
  period: string;
  entity: string;
  statement_ref: string;
  statement_version: string;
  source_amount: string;
  statement_amount: string;
  difference_amount: string | null;
  difference_reason: string;
  quality_state: "Pending" | "Passed" | "Failed";
  check_items: FinanceCheckItem[];
  disposal_items: FinanceDisposalItem[];
  original_approval_ref: string | null;
  disposal: FinanceDisposal | null;
  receipt_state: "Pending" | "Received";
}

export interface HrMaterial {
  name: string;
  source: string;
  version: string;
  delivery_condition: string;
}

export interface HrStage {
  stage: string;
  owner_id: string;
  result: string;
  at: string;
  deadline_at: string;
  evidence_refs: string[];
}

export interface HrProfile {
  mode: "hr_service";
  stage: string;
  decision: DecisionRecord | null;
  request_type: "在职证明" | "收入证明" | "资料更正";
  applicant: string;
  applicant_id: string;
  organization: string;
  purpose: string;
  policy: string;
  delivery_method: "电子文件" | "纸质文件";
  material_scope: string;
  materials: HrMaterial[];
  process_ref: string | null;
  stages: HrStage[];
  supplement_request: string | null;
  receipt_state: "Pending" | "Received";
}

export interface LegalCheckItem {
  item: string;
  location: string;
  fact: string;
  owner: string;
}

export interface LegalSignature {
  role: string;
  material_version: string;
  decision: CountersignDecision;
  evidence_refs: string[];
  signed_at: string;
  signature_ref: string;
}

export interface LegalProfile {
  mode: "legal_material";
  stage: string;
  decision: DecisionRecord | null;
  material_name: string;
  purpose: string;
  version: string;
  policy_basis: string;
  clauses: string[];
  pending_check: string;
  professional_owner: string;
  checks: LegalCheckItem[];
  required_signers: string[];
  signatures: LegalSignature[];
  countersign_ref: string | null;
  receiver_id: string | null;
  body: string;
  receipt_state: "Pending" | "Received";
}

export type CaseProfile =
  | ReminderProfile
  | InvestigationProfile
  | ResourcePlanProfile
  | MultiPositionProfile
  | MultiOrganizationProfile
  | FinanceProfile
  | HrProfile
  | LegalProfile;

export interface TimelineEntry {
  entry_id: string;
  at: string;
  kind: string;
  actor_id: string;
  title: string;
  detail: string;
  status: string;
}

export interface CaseNotification {
  environment_id: string;
  organization_id: string;
  notification_id: string;
  version: string;
  created_at: string;
  updated_at: string;
  case_id: string;
  event_id: string;
  event_type: string;
  recipient_id: string;
  purpose: string;
  status: string;
  title: string;
  delivery_ref: string | null;
  receipt_ref: string | null;
}

export interface CaseNotificationPage {
  items: CaseNotification[];
  next_cursor: string | null;
  as_of: string;
}

export interface CaseWorkbench {
  case: CaseView;
  mode: CaseMode | null;
  profile: CaseProfile | null;
  work_items: WorkItemView[];
  handoffs: HandoffView[];
  notifications: CaseNotification[];
  timeline: TimelineEntry[];
  allowed_actions: string[];
  can_read_work_items: boolean;
  can_read_handoffs: boolean;
}

export interface CaseWorkItemSpec {
  owner_id: string;
  title: string;
  required: boolean;
  deadline_at: string;
  predecessor_indexes: number[];
}

export interface CaseOpenInput {
  mode: CaseMode;
  title: string;
  business_key: string;
  owner_id: string;
  priority: string;
  deadline_at: string;
  receiver_role: string;
  source_refs: string[];
  source_case_ref: string | null;
  completion_rule_id: string | null;
  profile: CaseProfile;
  work_items: CaseWorkItemSpec[];
}

export interface CaseAssignInput {
  receiver_id: string;
  receiver_role: string;
  deadline_at: string;
  reason: string;
}

export interface CaseDecisionInput {
  decision: CaseDecision;
  reason: string;
  verified: boolean;
  result_refs: string[];
  conclusion?: string | null;
  selected_plan?: string | null;
  supplement_request?: string | null;
  quality_state?: "Pending" | "Passed" | "Failed" | null;
}

export interface CaseDisposalInput {
  explanation: string;
  evidence_refs: string[];
  approval_ref: string;
  items: FinanceDisposalItem[];
  reason: string;
}

export interface CaseStageInput {
  stage: string;
  owner_id: string;
  result: string;
  deadline_at: string;
  process_ref?: string | null;
  evidence_refs: string[];
}

export interface CaseReceiptInput {
  result_refs: string[];
  reason: string;
}

export interface CaseCountersignInput {
  role: string;
  material_version: string;
  decision: CountersignDecision;
  evidence_refs: string[];
  reason: string;
}

export interface CaseBodyInput {
  body: string;
  reason: string;
}

export interface CaseListQuery {
  case_type?: string;
  status?: string;
  limit?: number;
  cursor?: string | null;
}

export interface NotificationQuery {
  status?: string;
  limit?: number;
  cursor?: string | null;
}

const ajv = new Ajv2020({ strict: false, allErrors: true });
const workbenchValidator = ajv.compile<CaseWorkbench>({
  type: "object",
  additionalProperties: false,
  required: [
    "case",
    "mode",
    "profile",
    "work_items",
    "handoffs",
    "notifications",
    "timeline",
    "allowed_actions",
    "can_read_work_items",
    "can_read_handoffs",
  ],
  properties: {
    case: { type: "object" },
    mode: { type: ["string", "null"] },
    profile: { type: ["object", "null"] },
    work_items: { type: "array", items: { type: "object" } },
    handoffs: { type: "array", items: { type: "object" } },
    notifications: { type: "array", items: { type: "object" } },
    timeline: { type: "array", items: { type: "object" } },
    allowed_actions: { type: "array", items: { type: "string" } },
    can_read_work_items: { type: "boolean" },
    can_read_handoffs: { type: "boolean" },
  },
});
const notificationValidator = ajv.compile<CaseNotification>({
  type: "object",
  additionalProperties: false,
  required: [
    "environment_id",
    "organization_id",
    "notification_id",
    "version",
    "created_at",
    "updated_at",
    "case_id",
    "event_id",
    "event_type",
    "recipient_id",
    "purpose",
    "status",
    "title",
    "delivery_ref",
    "receipt_ref",
  ],
  properties: {
    environment_id: { type: "string" },
    organization_id: { type: "string" },
    notification_id: { type: "string" },
    version: { type: "string" },
    created_at: { type: "string" },
    updated_at: { type: "string" },
    case_id: { type: "string" },
    event_id: { type: "string" },
    event_type: { type: "string" },
    recipient_id: { type: "string" },
    purpose: { type: "string" },
    status: { type: "string" },
    title: { type: "string" },
    delivery_ref: { type: ["string", "null"] },
    receipt_ref: { type: ["string", "null"] },
  },
});
const notificationPageValidator = ajv.compile<CaseNotificationPage>({
  type: "object",
  additionalProperties: false,
  required: ["items", "next_cursor", "as_of"],
  properties: {
    items: { type: "array", items: { type: "object" } },
    next_cursor: { type: ["string", "null"] },
    as_of: { type: "string" },
  },
});

const caseView = validator<CaseView>("urn:senly:lld:cases:1.0.0", "CaseView");
const workItemView = validator<WorkItemView>(
  "urn:senly:lld:cases:1.0.0",
  "WorkItemView",
);
const handoffView = validator<HandoffView>(
  "urn:senly:lld:cases:1.0.0",
  "HandoffView",
);
const casePage = validator<CasePage>("urn:senly:lld:cases:1.0.0", "CasePage");
const workItemPage = validator<WorkItemPage>(
  "urn:senly:lld:cases:1.0.0",
  "WorkItemPage",
);
const handoffPage = validator<HandoffPage>(
  "urn:senly:lld:cases:1.0.0",
  "HandoffPage",
);

export function commandKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

function pageQuery(
  parameters: Record<string, string | number | null | undefined>,
): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(parameters)) {
    if (value !== undefined && value !== null && value !== "")
      query.set(name, String(value));
  }
  return query.toString();
}

export function readCases(
  api: ApiClient,
  signal: AbortSignal,
  query: CaseListQuery = {},
) {
  const suffix = pageQuery({ ...query, limit: query.limit ?? 20 });
  return api.read(`/api/v1/cases?${suffix}`, casePage, signal);
}

export function readHandoffs(
  api: ApiClient,
  signal: AbortSignal,
  query: { case_id?: string; status?: string; limit?: number } = {},
) {
  const suffix = pageQuery({ ...query, limit: query.limit ?? 20 });
  return api.read(`/api/v1/handoffs?${suffix}`, handoffPage, signal);
}

export function readWorkItems(
  api: ApiClient,
  signal: AbortSignal,
  query: {
    case_id?: string;
    owner_id?: string;
    status?: string;
    limit?: number;
  } = {},
) {
  const suffix = pageQuery({ ...query, limit: query.limit ?? 20 });
  return api.read(`/api/v1/work-items?${suffix}`, workItemPage, signal);
}

export function readCase(api: ApiClient, case_id: string, signal: AbortSignal) {
  return api.read(
    `/api/v1/cases/${encodeURIComponent(case_id)}`,
    caseView,
    signal,
  );
}

export function readHandoff(
  api: ApiClient,
  handoff_id: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/handoffs/${encodeURIComponent(handoff_id)}`,
    handoffView,
    signal,
  );
}

export function readCaseWorkbench(
  api: ApiClient,
  case_id: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/cases/${encodeURIComponent(case_id)}/workbench`,
    workbenchValidator,
    signal,
  );
}

export function createCase(
  api: ApiClient,
  input: CaseOpenInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/cases", input, key, caseView, signal);
}

export function assignCase(
  api: ApiClient,
  case_id: string,
  input: CaseAssignInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/assign`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function acceptCase(
  api: ApiClient,
  case_id: string,
  input: AcceptResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/accept`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function returnCase(
  api: ApiClient,
  case_id: string,
  input: ReturnResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/return`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function decideCase(
  api: ApiClient,
  case_id: string,
  input: CaseDecisionInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/decisions`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function disposeFinance(
  api: ApiClient,
  case_id: string,
  input: CaseDisposalInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/disposal`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function recordHrStage(
  api: ApiClient,
  case_id: string,
  input: CaseStageInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/stages`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function recordCaseReceipt(
  api: ApiClient,
  case_id: string,
  input: CaseReceiptInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/receipts`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function recordCountersign(
  api: ApiClient,
  case_id: string,
  input: CaseCountersignInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/countersigns`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function saveCaseBody(
  api: ApiClient,
  case_id: string,
  input: CaseBodyInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/body`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function completeCase(
  api: ApiClient,
  case_id: string,
  input: CompleteResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/complete`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function reopenCase(
  api: ApiClient,
  case_id: string,
  input: ReopenResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/cases/${encodeURIComponent(case_id)}/reopen`,
    input,
    key,
    version,
    caseView,
    signal,
  );
}

export function completeWorkItem(
  api: ApiClient,
  work_item_id: string,
  input: CompleteResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/work-items/${encodeURIComponent(work_item_id)}/complete`,
    input,
    key,
    version,
    workItemView,
    signal,
  );
}

export function createHandoff(
  api: ApiClient,
  input: HandoffCreateInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/handoffs", input, key, handoffView, signal);
}

export function acceptHandoff(
  api: ApiClient,
  handoff_id: string,
  input: AcceptResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/handoffs/${encodeURIComponent(handoff_id)}/accept`,
    input,
    key,
    version,
    handoffView,
    signal,
  );
}

export function returnHandoff(
  api: ApiClient,
  handoff_id: string,
  input: ReturnResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/handoffs/${encodeURIComponent(handoff_id)}/return`,
    input,
    key,
    version,
    handoffView,
    signal,
  );
}

export function readNotifications(
  api: ApiClient,
  signal: AbortSignal,
  query: NotificationQuery = {},
) {
  const suffix = pageQuery({ ...query, limit: query.limit ?? 20 });
  return api.read(
    `/api/v1/case-notifications?${suffix}`,
    notificationPageValidator,
    signal,
  );
}

export function readNotification(
  api: ApiClient,
  notification_id: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/case-notifications/${encodeURIComponent(notification_id)}`,
    notificationValidator,
    signal,
  );
}

export function acknowledgeNotification(
  api: ApiClient,
  notification_id: string,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/case-notifications/${encodeURIComponent(notification_id)}/read`,
    {},
    key,
    version,
    notificationValidator,
    signal,
  );
}

export function acceptWorkItem(
  api: ApiClient,
  work_item_id: string,
  input: AcceptResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/work-items/${encodeURIComponent(work_item_id)}/accept`,
    input,
    key,
    version,
    workItemView,
    signal,
  );
}

export function returnWorkItem(
  api: ApiClient,
  work_item_id: string,
  input: ReturnResourceInput,
  key: string,
  version: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/work-items/${encodeURIComponent(work_item_id)}/return`,
    input,
    key,
    version,
    workItemView,
    signal,
  );
}
