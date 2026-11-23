import type {
  AccessGrantPage,
  AccessGrantRequestInput,
  AccessGrantVerificationProfile,
  AccessGrantView,
  AccessQuotaPolicyDefinition,
  GrantDecisionInput,
  GrantEnableInput,
  GrantStateInput,
  GrantVerificationInput,
  QuotaDailyBudget,
  ToolingResourceIdentity,
} from "@senly/contracts/capabilities";
import type { AssetRevisionContentView, AssetRevisionPage } from "@senly/contracts/catalog";
import type { ApiClient } from "../../lib/api";
import { checked, validator } from "../../lib/schema";
import type { ViewContext } from "../../app/context";

const schema = "urn:senly:lld:capabilities:1.0.0";
const catalog = "urn:senly:lld:catalog:1.0.0";
const grantsValidator = validator<AccessGrantPage>(schema, "AccessGrantPage");
const grantValidator = validator<AccessGrantView>(schema, "AccessGrantView");
const identityValidator = validator<ToolingResourceIdentity>(schema, "ToolingResourceIdentity");
const contentValidator = validator<AssetRevisionContentView>(catalog, "AssetRevisionContentView");
const assetPageValidator = validator<AssetRevisionPage>(catalog, "AssetRevisionPage");
const quotaValidator = validator<AccessQuotaPolicyDefinition>(schema, "AccessQuotaPolicyDefinition");
const profileValidator = validator<AccessGrantVerificationProfile>(
  schema, "AccessGrantVerificationProfile",
);
const grantPath = "/api/v1/access-grants";
const apiPath = "/api/v1/tooling/apis";

export function dailyBudgetLabel(budget?: QuotaDailyBudget) {
  if (!budget) return "未提供";
  if (budget.state === "NotApplicable") return "不适用";
  if (budget.state === "Unknown") return "未知";
  return `${budget.limit_amount} ${budget.currency}`;
}

export interface ApiOption {
  api_id: string;
  name: string;
  project_name: string;
  environment: string;
  stage: string;
  identity: ToolingResourceIdentity;
}

export function assertScope(
  context: ViewContext,
  value: { environment_id: string; organization_id: string },
) {
  if (value.environment_id !== context.environment_id ||
      value.organization_id !== context.organization_id)
    throw new Error("记录与当前组织及环境不一致");
}

function apiOption(value: unknown, context: ViewContext): ApiOption {
  if (!value || typeof value !== "object" ||
      !("api_id" in value) || typeof value.api_id !== "string" ||
      !("name" in value) || typeof value.name !== "string" ||
      !("project_name" in value) || typeof value.project_name !== "string" ||
      !("environment" in value) || typeof value.environment !== "string" ||
      !("stage" in value) || typeof value.stage !== "string" ||
      !("resource_identity" in value))
    throw new Error("接口登记记录不完整");
  const identity = checked(identityValidator, value.resource_identity);
  assertScope(context, identity);
  if (identity.resource_kind !== "API") throw new Error("当前对象没有登记为接口");
  return {
    api_id: value.api_id,
    name: value.name,
    project_name: value.project_name,
    environment: value.environment,
    stage: value.stage,
    identity,
  };
}

export async function getApiOption(
  api: ApiClient, context: ViewContext, id: string, signal: AbortSignal,
) {
  const result = apiOption(
    await (await api.response(`${apiPath}/${encodeURIComponent(id)}`, signal)).json(),
    context,
  );
  if (result.api_id !== id) throw new Error("接口详情与当前编号不一致");
  return result;
}

export async function listApiOptions(api: ApiClient, context: ViewContext, signal: AbortSignal) {
  const result: unknown = await (await api.response(apiPath, signal)).json();
  if (!result || typeof result !== "object" || !("items" in result) || !Array.isArray(result.items))
    throw new Error("接口目录格式无效");
  return result.items.map((item: unknown) => apiOption(item, context));
}

export async function readAllPages<T>(
  read: (cursor: string | null) => Promise<{ items: T[]; next_cursor: string | null }>,
) {
  const items: T[] = [];
  const seen = new Set<string>();
  let cursor: string | null = null;
  do {
    const page = await read(cursor);
    items.push(...page.items);
    cursor = page.next_cursor;
    if (cursor !== null) {
      if (seen.has(cursor)) throw new Error("目录返回了重复分页游标");
      seen.add(cursor);
    }
  } while (cursor !== null);
  return items;
}

function checkedGrant(context: ViewContext, view: AccessGrantView, id?: string) {
  assertScope(context, view);
  if (view.definition.resource_kind !== "API" || (id && id !== view.grant_id))
    throw new Error("当前记录与接口访问授权不一致");
  return view;
}

export async function listApiGrants(
  api: ApiClient, context: ViewContext, id: string | undefined, signal: AbortSignal,
) {
  const items = await readAllPages((cursor) => {
    const query = new URLSearchParams({ limit: "100" });
    if (id) query.set("resource_id", id);
    if (cursor) query.set("cursor", cursor);
    return api.read(`${grantPath}?${query}`, grantsValidator, signal);
  });
  return items.filter((view) => view.definition.resource_kind === "API")
    .map((view) => {
      if (id && id !== view.definition.resource_id) throw new Error("授权与当前接口不一致");
      return checkedGrant(context, view);
    });
}

export async function getApiGrant(
  api: ApiClient, context: ViewContext, id: string, signal: AbortSignal,
) {
  const view = await api.read(`${grantPath}/${encodeURIComponent(id)}`, grantValidator, signal);
  return checkedGrant(context, view, id);
}

export async function createApiGrant(
  api: ApiClient, context: ViewContext, input: AccessGrantRequestInput,
  key: string, signal: AbortSignal,
) {
  const view = await api.write(grantPath, input, key, grantValidator, signal);
  if (view.definition.resource_id !== input.resource_id)
    throw new Error("保存的授权与申请接口不一致");
  return checkedGrant(context, view);
}

export type AccessCommand =
  | { action: "approve"; input: GrantDecisionInput }
  | { action: "verify"; input: GrantVerificationInput }
  | { action: "enable"; input: GrantEnableInput }
  | { action: "request" | "disable" | "revoke"; input: GrantStateInput };

export async function writeApiGrant(
  api: ApiClient, context: ViewContext, command: AccessCommand, key: string, signal: AbortSignal,
) {
  const { input, action } = command;
  const id = input.grant_id;
  const view = await api.writeVersioned(
    `${grantPath}/${encodeURIComponent(id)}/${action}`, input, key,
    input.request_version, grantValidator, signal,
  );
  return checkedGrant(context, view, id);
}

async function published(
  api: ApiClient, context: ViewContext,
  kind: "ACCESS_QUOTA_POLICY" | "ACCESS_GRANT_VERIFY_PROFILE", signal: AbortSignal,
) {
  const revisions = await readAllPages((cursor) => {
    const query = new URLSearchParams({ kind, status: "Published", limit: "100" });
    if (cursor) query.set("cursor", cursor);
    return api.read(`/api/v1/asset-revisions?${query}`, assetPageValidator, signal);
  });
  return Promise.all(revisions.map(async (revision) => {
    assertScope(context, revision);
    const id = revision.asset_revision_id;
    const value = await api.read(
      `/api/v1/asset-revisions/${encodeURIComponent(id)}/content`, contentValidator, signal,
    );
    assertScope(context, value.revision);
    assertScope(context, value.content);
    if (value.revision.asset_revision_id !== id || value.revision.kind !== kind ||
        value.revision.status !== "Published" || value.content.kind !== kind ||
        value.revision.version !== revision.version ||
        value.content.content_id !== revision.content_ref ||
        value.content.checksum !== revision.checksum ||
        value.revision.checksum !== revision.checksum)
      throw new Error("已发布资产内容已变化，请重新查询");
    return { id, value: value.content.content };
  }));
}

export async function listApiQuotaPolicies(
  api: ApiClient, context: ViewContext, signal: AbortSignal,
) {
  const publishedPolicies = await published(api, context, "ACCESS_QUOTA_POLICY", signal);
  return publishedPolicies.map(({ id, value }) => ({ id, definition: checked(quotaValidator, value) }))
    .filter(({ definition }) => definition.resource_kind === "API" &&
      definition.purpose === context.purpose && definition.daily_budget.state !== "Unknown");
}

export async function listApiVerificationProfiles(
  api: ApiClient, context: ViewContext, grant: AccessGrantView, signal: AbortSignal,
) {
  const publishedProfiles = await published(api, context, "ACCESS_GRANT_VERIFY_PROFILE", signal);
  return publishedProfiles.map(({ id, value }) => ({
    id, definition: checked(profileValidator, value),
  })).filter(({ definition }) => definition.resource_kind === "API" &&
    definition.resource_id === grant.definition.resource_id &&
    definition.resource_revision === grant.definition.resource_revision &&
    definition.scope_ref === grant.approved_scope_ref &&
    definition.purpose === grant.definition.purpose);
}
