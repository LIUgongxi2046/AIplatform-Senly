import type { ValidateFunction } from "ajv";
import type {
  CapabilityEnableInput,
  CapabilityVerificationResult,
  ModelCreateInput,
  ModelDisableInput,
  ModelPage,
  ModelPatchInput,
  ModelVerificationInput,
  ModelVerificationProfileDefinition,
  ModelVerificationReviewInput,
  ModelVerificationReviewView,
  ModelView,
} from "@senly/contracts/capabilities";
import type {
  AssetRevisionContentView,
  AssetRevisionPage,
} from "@senly/contracts/catalog";
import type {
  BudgetAdjustmentInput,
  BudgetAdjustmentPage,
  BudgetAdjustmentView,
  BudgetApprovalInput,
  BudgetScopeInput,
  BudgetScopePage,
  BudgetScopeView,
  ModelCallPage,
  ModelCallView,
} from "@senly/contracts/metering";
import type { AuditEventView } from "@senly/contracts/governance";
import type { ScreenProps } from "../../app/SenlyApplication";
import { validator } from "../../lib/schema";

const capabilities = "urn:senly:lld:capabilities:1.0.0";
const metering = "urn:senly:lld:metering:1.0.0";
const governance = "urn:senly:lld:governance:1.0.0";

export const modelValidator = validator<ModelView>(capabilities, "ModelView");
export const modelPageValidator = validator<ModelPage>(
  capabilities,
  "ModelPage",
);
export const verificationValidator = validator<CapabilityVerificationResult>(
  capabilities,
  "CapabilityVerificationResult",
);
const verificationProfileValidator =
  validator<ModelVerificationProfileDefinition>(
    capabilities,
    "ModelVerificationProfileDefinition",
  );
const verificationReviewValidator = validator<ModelVerificationReviewView>(
  capabilities,
  "ModelVerificationReviewView",
);
const assetRevisionPageValidator = validator<AssetRevisionPage>(
  "urn:senly:lld:catalog:1.0.0",
  "AssetRevisionPage",
);
const assetRevisionContentValidator = validator<AssetRevisionContentView>(
  "urn:senly:lld:catalog:1.0.0",
  "AssetRevisionContentView",
);
export const budgetScopeValidator = validator<BudgetScopeView>(
  metering,
  "BudgetScopeView",
);
export const budgetScopePageValidator = validator<BudgetScopePage>(
  metering,
  "BudgetScopePage",
);
export const budgetAdjustmentValidator = validator<BudgetAdjustmentView>(
  metering,
  "BudgetAdjustmentView",
);
export const budgetAdjustmentPageValidator = validator<BudgetAdjustmentPage>(
  metering,
  "BudgetAdjustmentPage",
);
export const modelCallValidator = validator<ModelCallView>(
  metering,
  "ModelCallView",
);
export const modelCallPageValidator = validator<ModelCallPage>(
  metering,
  "ModelCallPage",
);
export const auditEventValidator = validator<AuditEventView>(
  governance,
  "AuditEventView",
);

export interface ModelUsageSummary {
  model_id: string;
  calls: number;
  input_tokens: string;
  output_tokens: string;
  confirmed_amount: string;
  reserved_amount: string;
  unknown_calls: number;
  pending_calls: number;
  currency: string;
  average_latency_ms: null;
  as_of: string;
}

export interface UsageItem {
  application_id: string;
  calls: number;
  input_tokens: string;
  output_tokens: string;
  cache_read_tokens: string;
  confirmed_amount: string;
  reserved_amount: string;
  unknown_calls: number;
  pending_calls: number;
  currency: string;
}

export interface UsageSummary {
  items: UsageItem[];
  as_of: string;
}

export interface CredentialRotation {
  rotation_id: string;
  definition: {
    model_id: string;
    environment: "PRODUCTION" | "TEST";
    credential_ref: string;
    rotation_version: string;
    service_owner: string;
    verification_task: string;
    recovery_condition: string;
    reason: string;
  };
  expected_model_version: string;
  status: "RotationPending" | "Verified" | "Failed" | "Recovered";
  created_by: string;
  created_at: string;
  verified_by: string | null;
  verified_at: string | null;
  verification_result: "Passed" | "Failed" | null;
  verification_ref: string | null;
  recovered_by: string | null;
  recovered_at: string | null;
  version: string;
}

export interface CredentialRotationPage {
  items: CredentialRotation[];
  next_cursor: null;
  as_of: string;
}

export interface ModelAccessDefinition {
  model_id: string;
  model_revision: number;
  consumer_kind: "APPLICATION" | "PROJECT" | "SERVICE";
  consumer_id: string;
  application_id: string;
  environment: "DEVELOPMENT" | "TEST" | "PRODUCTION";
  purpose: string;
  actions: string[];
  scope_ref: string;
  budget_scope_id: string;
  quota_policy_ref: string;
  valid_from: string;
  expires_at: string;
  reason: string;
}

export interface ModelAccessRecord {
  access_id: string;
  definition: ModelAccessDefinition;
  status: "Pending" | "Authorized" | "Rejected" | "Revoked" | "Expired";
  requested_by: string;
  requested_at: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  revoked_by: string | null;
  revoked_at: string | null;
  revocation_reason: string | null;
  version: string;
}

export interface ModelAccessPage {
  items: ModelAccessRecord[];
  next_cursor: null;
  as_of: string;
}

function shape<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  const validate = ((value: unknown) => check(value)) as ValidateFunction<T>;
  return validate;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export const modelUsageValidator = shape<ModelUsageSummary>(
  (value) =>
    isRecord(value) &&
    typeof value.model_id === "string" &&
    typeof value.calls === "number" &&
    typeof value.input_tokens === "string" &&
    typeof value.output_tokens === "string" &&
    typeof value.confirmed_amount === "string" &&
    typeof value.reserved_amount === "string" &&
    typeof value.currency === "string" &&
    value.average_latency_ms === null &&
    typeof value.as_of === "string",
);

export const usageSummaryValidator = shape<UsageSummary>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(
      (item) =>
        isRecord(item) &&
        typeof item.application_id === "string" &&
        typeof item.calls === "number" &&
        typeof item.input_tokens === "string" &&
        typeof item.output_tokens === "string" &&
        typeof item.cache_read_tokens === "string" &&
        typeof item.confirmed_amount === "string" &&
        typeof item.reserved_amount === "string" &&
        typeof item.currency === "string",
    ) &&
    typeof value.as_of === "string",
);

export const credentialRotationValidator = shape<CredentialRotation>(
  (value) =>
    isRecord(value) &&
    typeof value.rotation_id === "string" &&
    isRecord(value.definition) &&
    typeof value.status === "string" &&
    typeof value.version === "string",
);

export const credentialRotationPageValidator = shape<CredentialRotationPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => credentialRotationValidator(item)) &&
    typeof value.as_of === "string",
);

export const modelAccessValidator = shape<ModelAccessRecord>(
  (value) =>
    isRecord(value) &&
    typeof value.access_id === "string" &&
    isRecord(value.definition) &&
    typeof value.status === "string" &&
    typeof value.version === "string",
);

export const modelAccessPageValidator = shape<ModelAccessPage>(
  (value) =>
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every((item) => modelAccessValidator(item)) &&
    typeof value.as_of === "string",
);

type Api = ScreenProps["api"];

function query(parameters: Record<string, string | number | null | undefined>) {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(parameters))
    if (value !== null && value !== undefined && value !== "")
      search.set(name, String(value));
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function listModels(
  api: Api,
  signal: AbortSignal,
  options: { search?: string; status?: string; cursor?: string | null } = {},
) {
  return api.read(
    `/api/v1/models${query({ ...options, limit: 20 })}`,
    modelPageValidator,
    signal,
  );
}

export function readModel(
  api: Api,
  id: string,
  signal: AbortSignal,
  revision = "",
) {
  return api.read(
    `/api/v1/models/${encodeURIComponent(id)}${query({ revision })}`,
    modelValidator,
    signal,
  );
}

export function createModel(
  api: Api,
  input: ModelCreateInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/models", input, key, modelValidator, signal);
}

export function listVerifications(api: Api, id: string, signal: AbortSignal) {
  return api.read(
    `/api/v1/models/${encodeURIComponent(id)}/verifications`,
    shape<CapabilityVerificationResult[]>(
      (value) =>
        Array.isArray(value) &&
        value.every((item) => verificationValidator(item)),
    ),
    signal,
  );
}

export async function listVerificationProfiles(
  api: Api,
  environmentId: string,
  organizationId: string,
  signal: AbortSignal,
) {
  const profiles: {
    id: string;
    definition: ModelVerificationProfileDefinition;
  }[] = [];
  const seen = new Set<string>();
  let cursor: string | null = null;
  do {
    const query = new URLSearchParams({
      kind: "MODEL_VERIFICATION_PROFILE",
      status: "Published",
      limit: "100",
    });
    if (cursor !== null) query.set("cursor", cursor);
    const page = await api.read(
      `/api/v1/asset-revisions?${query}`,
      assetRevisionPageValidator,
      signal,
    );
    for (const revision of page.items) {
      const value = await api.read(
        `/api/v1/asset-revisions/${encodeURIComponent(revision.asset_revision_id)}/content`,
        assetRevisionContentValidator,
        signal,
      );
      if (
        revision.environment_id !== environmentId ||
        revision.organization_id !== organizationId ||
        value.revision.asset_revision_id !== revision.asset_revision_id ||
        value.revision.version !== revision.version ||
        value.revision.checksum !== revision.checksum ||
        value.content.environment_id !== environmentId ||
        value.content.organization_id !== organizationId ||
        value.content.content_id !== revision.content_ref ||
        value.content.checksum !== revision.checksum ||
        revision.kind !== "MODEL_VERIFICATION_PROFILE" ||
        value.content.kind !== revision.kind ||
        value.revision.status !== "Published"
      )
        throw new Error("验证配置与当前范围不一致");
      if (!verificationProfileValidator(value.content.content))
        throw new Error("验证配置内容格式无效");
      profiles.push({
        id: revision.asset_revision_id,
        definition: value.content.content,
      });
    }
    cursor = page.next_cursor;
    if (cursor !== null && seen.has(cursor))
      throw new Error("验证配置目录游标重复");
    if (cursor !== null) seen.add(cursor);
  } while (cursor !== null);
  return profiles;
}

export function startVerification(
  api: Api,
  id: string,
  input: ModelVerificationInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/verify`,
    input,
    key,
    modelValidator,
    signal,
    version,
  );
}

export function readVerificationReview(
  api: Api,
  modelId: string,
  verificationId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/models/${encodeURIComponent(modelId)}/verifications/${encodeURIComponent(verificationId)}/review`,
    verificationReviewValidator,
    signal,
  );
}

export function submitVerificationReview(
  api: Api,
  modelId: string,
  verificationId: string,
  input: ModelVerificationReviewInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(modelId)}/verifications/${encodeURIComponent(verificationId)}/review`,
    input,
    key,
    verificationReviewValidator,
    signal,
  );
}

export function enableModel(
  api: Api,
  id: string,
  input: CapabilityEnableInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/enable`,
    input,
    key,
    modelValidator,
    signal,
    version,
  );
}

export function updateModel(
  api: Api,
  id: string,
  input: ModelPatchInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    `/api/v1/models/${encodeURIComponent(id)}`,
    input,
    key,
    version,
    modelValidator,
    signal,
  );
}

export function exitModel(
  api: Api,
  id: string,
  input: ModelDisableInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/exit`,
    input,
    key,
    modelValidator,
    signal,
    version,
  );
}

export function disableModel(
  api: Api,
  id: string,
  input: ModelDisableInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/disable`,
    input,
    key,
    modelValidator,
    signal,
    version,
  );
}

export function listRotations(api: Api, id: string, signal: AbortSignal) {
  return api.read(
    `/api/v1/models/${encodeURIComponent(id)}/credential-rotations`,
    credentialRotationPageValidator,
    signal,
  );
}

export interface RotationInput {
  model_id: string;
  environment: "PRODUCTION" | "TEST";
  credential_ref: string;
  rotation_version: string;
  service_owner: string;
  verification_task: string;
  recovery_condition: string;
  reason: string;
  expected_model_version: string;
}

export function rotateCredential(
  api: Api,
  id: string,
  input: RotationInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/credential-rotations`,
    input,
    key,
    credentialRotationValidator,
    signal,
  );
}

export function verifyRotation(
  api: Api,
  id: string,
  rotationId: string,
  input: {
    expected_version: string;
    result: "Passed" | "Failed";
    verification_ref: string;
  },
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/credential-rotations/${encodeURIComponent(rotationId)}/verify`,
    input,
    key,
    credentialRotationValidator,
    signal,
  );
}

export function recoverRotation(
  api: Api,
  id: string,
  rotationId: string,
  input: { expected_version: string },
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/models/${encodeURIComponent(id)}/credential-rotations/${encodeURIComponent(rotationId)}/recover`,
    input,
    key,
    credentialRotationValidator,
    signal,
  );
}

export function listHistory(api: Api, id: string, signal: AbortSignal) {
  return api.read(
    `/api/v1/models/${encodeURIComponent(id)}/history`,
    shape<AuditEventView[]>(
      (value) =>
        Array.isArray(value) &&
        value.every((item) => auditEventValidator(item)),
    ),
    signal,
  );
}

export function listBudgetScopes(api: Api, signal: AbortSignal) {
  return api.read(
    "/api/v1/budget-scopes?limit=50",
    budgetScopePageValidator,
    signal,
  );
}

export function createBudgetScope(
  api: Api,
  input: BudgetScopeInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/budget-scopes",
    input,
    key,
    budgetScopeValidator,
    signal,
  );
}

export function requestBudgetAdjustment(
  api: Api,
  scopeId: string,
  input: BudgetAdjustmentInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/budget-scopes/${encodeURIComponent(scopeId)}/adjustments`,
    input,
    key,
    budgetAdjustmentValidator,
    signal,
  );
}

export function listBudgetAdjustments(
  api: Api,
  signal: AbortSignal,
  state = "Pending",
) {
  return api.read(
    `/api/v1/budget-adjustments${query({ state, limit: 50 })}`,
    budgetAdjustmentPageValidator,
    signal,
  );
}

export function decideBudgetAdjustment(
  api: Api,
  id: string,
  input: BudgetApprovalInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/budget-adjustments/${encodeURIComponent(id)}/decision`,
    input,
    key,
    budgetScopeValidator,
    signal,
  );
}

export function readUsageSummary(
  api: Api,
  since: string,
  until: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/usage/summary${query({ since, until })}`,
    usageSummaryValidator,
    signal,
  );
}

export function readModelUsageTotals(
  api: Api,
  since: string,
  until: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/usage/models/summary${query({ since, until })}`,
    shape<ModelUsageSummary[]>(
      (value) =>
        Array.isArray(value) &&
        value.every((item) => modelUsageValidator(item)),
    ),
    signal,
  );
}

export function readModelUsage(
  api: Api,
  id: string,
  since: string,
  until: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/usage/models/${encodeURIComponent(id)}/summary${query({ since, until })}`,
    modelUsageValidator,
    signal,
  );
}

export function listCalls(
  api: Api,
  signal: AbortSignal,
  filters: { call_id?: string; run_id?: string; application_id?: string; mine?: "true"; since?: string; until?: string } = {},
) {
  return api.read(
    `/api/v1/usage/calls${query({ ...filters, limit: 50 })}`,
    modelCallPageValidator,
    signal,
  );
}

export function readCall(api: Api, id: string, signal: AbortSignal) {
  return api.read(
    `/api/v1/usage/calls/${encodeURIComponent(id)}`,
    modelCallValidator,
    signal,
  );
}

export function listModelAccess(
  api: Api,
  signal: AbortSignal,
  filters: { model_id?: string; application_id?: string; status?: string } = {},
) {
  return api.read(
    `/api/v1/model-access${query(filters)}`,
    modelAccessPageValidator,
    signal,
  );
}

export function requestModelAccess(
  api: Api,
  input: ModelAccessDefinition,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/model-access",
    input,
    key,
    modelAccessValidator,
    signal,
  );
}

export function decideModelAccess(
  api: Api,
  id: string,
  input: {
    expected_version: string;
    decision: "APPROVE" | "REJECT";
    reason: string;
  },
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/model-access/${encodeURIComponent(id)}/decision`,
    input,
    key,
    modelAccessValidator,
    signal,
  );
}

export function revokeModelAccess(
  api: Api,
  id: string,
  input: { expected_version: string; reason: string },
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/model-access/${encodeURIComponent(id)}/revoke`,
    input,
    key,
    modelAccessValidator,
    signal,
  );
}

export function reconcileUsageCall(
  api: Api,
  callId: string,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/usage/calls/${encodeURIComponent(callId)}/original-receipt`,
    {},
    key,
    version,
    modelCallValidator,
    signal,
  );
}
