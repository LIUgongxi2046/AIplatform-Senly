import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import type { AccessGrantRequestInput, AccessGrantView } from "@senly/contracts/capabilities";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { listAuthorizationRoles, listServiceIdentities } from "./identity-api";
import {
  assertScope, createApiGrant, dailyBudgetLabel, getApiGrant, listApiQuotaPolicies,
  listApiVerificationProfiles, readAllPages, writeApiGrant,
  type AccessCommand, type ApiOption,
} from "./api-access";

type ScopeProps = Pick<ScreenProps, "api" | "context">;
type Saved = (view: AccessGrantView) => void;
type Action = AccessCommand["action"];

const MUTATION_LABELS: Record<Action, string> = {
  request: "提交申请",
  approve: "审批访问申请",
  verify: "核查授权",
  enable: "启用授权",
  disable: "停用授权",
  revoke: "收回访问授权",
};

function localTime(value: string) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
    .toISOString().slice(0, 16);
}

function grantValidFrom(quotaStart: string, consumerStart: string) {
  const quotaTime = Date.parse(quotaStart);
  const consumerTime = Date.parse(consumerStart);
  if (quotaTime > consumerTime) return quotaStart;
  if (consumerTime > quotaTime) return consumerStart;
  if (quotaStart === consumerStart) return quotaStart;
  // 两个时点在同一毫秒时，使用下一个整毫秒保证达到双方下界。
  return new Date(quotaTime + 1).toISOString();
}

export function ApiAccessError({ error, retry }: { error: unknown; retry: () => void }) {
  return <>
    <ErrorPanel error={error} />
    <button type="button" className="text-button" onClick={retry}>重新读取</button>
  </>;
}

function useWriteOperation() {
  const running = useRef<AbortController | null>(null);
  const keys = useRef(new Map<string, string>());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => () => running.current?.abort(), []);

  async function run(write: (signal: AbortSignal, key: (input: unknown) => string) => Promise<void>) {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setBusy(true);
    setError(null);
    try {
      await write(controller.signal, (input) => {
        const body = JSON.stringify(input);
        const key = keys.current.get(body) ?? crypto.randomUUID();
        keys.current.set(body, key);
        return key;
      });
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure);
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return { run, busy, error };
}

export function ApiAccessRequest({
  api, context, options, currentApi, allowed, roleIds, close, saved, drafted,
}: ScopeProps & {
  options: ApiOption[];
  currentApi: ApiOption | undefined;
  allowed: boolean;
  roleIds: string[];
  close: () => void;
  drafted: () => void;
  saved: Saved;
}) {
  const [resourceId, setResourceId] = useState(currentApi?.identity.resource_id ?? "");
  const [consumerId, setConsumerId] = useState("");
  const [quotaId, setQuotaId] = useState("");
  const [policyId, setPolicyId] = useState("");
  const [expiration, setExpiration] = useState("");
  const [reason, setReason] = useState("");
  const [draft, setDraft] = useState<AccessGrantView | null>(null);
  const writes = useWriteOperation();
  const sources = useQuery({
    queryKey: resourceKey(context, "api-access-request-sources"),
    enabled: allowed,
    queryFn: async ({ signal }) => {
      const [policies, roles, services] = await Promise.all([
        listApiQuotaPolicies(api, context, signal),
        readAllPages((cursor) => listAuthorizationRoles(api, { cursor, limit: 100 }, signal)),
        readAllPages((cursor) => listServiceIdentities(api, { cursor, limit: 100 }, signal)),
      ]);
      [...roles, ...services].forEach((item) => assertScope(context, item));
      return { policies, roles, services };
    },
  });
  const resource = options.find((item) => item.identity.resource_id === resourceId);
  const now = Date.now();
  const quotas = sources.data?.policies.filter(({ definition }) =>
    definition.resource_id === resourceId &&
    definition.resource_revision === resource?.identity.resource_revision &&
    definition.consumer.kind === "SERVICE" &&
    Date.parse(definition.valid_from) <= now && now < Date.parse(definition.expires_at),
  ) ?? [];
  const consumers = sources.data?.services.filter((item) => item.status === "Active" &&
    item.definition.purpose === context.purpose &&
    quotas.some(({ definition }) => definition.consumer.consumer_id === item.resource_id),
  ) ?? [];
  const consumer = consumers.find((item) => item.resource_id === consumerId);
  const eligibleQuotas = quotas.filter(({ definition }) =>
    definition.consumer.consumer_id === consumerId);
  const quota = eligibleQuotas.find((item) => item.id === quotaId);
  const policies = sources.data?.roles.filter((role) => role.status === "Active" &&
    roleIds.includes(role.resource_id) && role.definition.grantable_scope_ref === quota?.definition.scope_ref,
  ) ?? [];
  const expires = expiration ? Date.parse(expiration) : Number.NaN;
  const validFrom = quota && consumer
    ? grantValidFrom(quota.definition.valid_from, consumer.definition.valid_from)
    : null;
  const canSubmit = Boolean(draft || (resource?.stage === "Published" && consumer && quota &&
    policies.some((item) => item.resource_id === policyId) && reason.trim() &&
    validFrom && Math.max(now, Date.parse(validFrom)) < expires &&
    expires <= Date.parse(quota.definition.expires_at) &&
    expires <= Date.parse(consumer.definition.valid_until)));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!allowed || !canSubmit) return;
    void writes.run(async (signal, key) => {
      let view = draft;
      if (!view && resource && quota && validFrom) {
        const definition = quota.definition;
        const input: AccessGrantRequestInput = {
          resource_kind: "API",
          resource_id: resource.identity.resource_id,
          resource_revision: resource.identity.resource_revision,
          consumer: definition.consumer,
          purpose: definition.purpose,
          scope_ref: definition.scope_ref,
          actions: definition.actions,
          budget_scope_id: definition.daily_budget.budget_scope_id,
          quota_policy_ref: quota.id,
          valid_from: validFrom,
          expires_at: new Date(expires).toISOString(),
          policy_ref: policyId,
          replaces_grant_id: null,
          reason: reason.trim(),
        };
        view = await createApiGrant(api, context, input, key(input), signal);
        if (signal.aborted) return;
        setDraft(view);
        drafted();
      }
      if (!view) return;
      if (view.status !== "Draft") {
        saved(await getApiGrant(api, context, view.grant_id, signal));
        return;
      }
      const command = requestCommand(view);
      await writeApiGrant(api, context, command, key(command), signal);
      const persisted = await getApiGrant(api, context, view.grant_id, signal);
      if (!signal.aborted) saved(persisted);
    });
  }

  return (
    <Dialog title="申请接口访问授权" close={() => { if (!writes.busy) close(); }}>
      <form className="dev7" onSubmit={submit} aria-busy={writes.busy}>
        <fieldset className="api-access-fields" disabled={!allowed || writes.busy || draft !== null}>
          <div className="dev7-form-grid">
            <label className="field">接口
              <select required value={resourceId} disabled={Boolean(currentApi)} onChange={(event) => {
                setResourceId(event.target.value); setConsumerId(""); setQuotaId(""); setPolicyId("");
                setExpiration("");
              }}>
                <option value="">请选择接口</option>
                {options.filter((item) => item.stage === "Published" || item === currentApi)
                  .map((item) => <option key={item.api_id} value={item.identity.resource_id}>{item.name}</option>)}
              </select>
            </label>
            <label className="field">所属项目<input readOnly value={resource?.project_name ?? ""} /></label>
            <label className="field">使用环境<input readOnly value={resource?.environment ?? ""} /></label>
            <label className="field">消费方服务账户
              <select required value={consumerId} onChange={(event) => {
                setConsumerId(event.target.value); setQuotaId(""); setPolicyId(""); setExpiration("");
              }}>
                <option value="">请选择服务账户</option>
                {consumers.map((item) => <option key={item.resource_id} value={item.resource_id}>
                  {item.definition.name}
                </option>)}
              </select>
            </label>
            <label className="field">额度政策
              <select required value={quotaId} onChange={(event) => {
                setQuotaId(event.target.value);
                setPolicyId("");
                const selected = eligibleQuotas.find((item) => item.id === event.target.value);
                setExpiration(selected && consumer ? localTime(new Date(Math.min(
                  Date.parse(selected.definition.expires_at),
                  Date.parse(consumer.definition.valid_until),
                )).toISOString()) : "");
              }}>
                <option value="">请选择已发布额度政策</option>
                {eligibleQuotas.map((item) => <option key={item.id} value={item.id}>{item.definition.name}</option>)}
              </select>
            </label>
            <label className="field">授权角色
              <select required value={policyId} onChange={(event) => setPolicyId(event.target.value)}>
                <option value="">请选择当前授权角色</option>
                {policies.map((item) => <option key={item.resource_id} value={item.resource_id}>
                  {item.definition.name}
                </option>)}
              </select>
            </label>
            <label className="field">每分钟请求上限
              <input readOnly value={quota?.definition.requests_per_minute ?? ""} />
            </label>
            <label className="field">每日预算
              <input readOnly value={quota ? dailyBudgetLabel(quota.definition.daily_budget) : ""} />
            </label>
            <label className="field">有效期
              <input required type="datetime-local" value={expiration}
                onChange={(event) => setExpiration(event.target.value)} />
            </label>
          </div>
          <label className="field">申请理由
            <textarea required maxLength={2000} rows={3} value={reason}
              placeholder="说明调用场景、预计规模和访问范围"
              onChange={(event) => setReason(event.target.value)} />
          </label>
        </fieldset>
        {allowed && sources.isLoading && <StatusPanel state="loading" />}
        {sources.isError && <ErrorPanel error={sources.error} />}
        {!allowed && <p role="status">当前身份只有读取权限。</p>}
        {allowed && resource && sources.data && quotas.length === 0 &&
          <p role="status">当前接口版本没有可用的已发布额度政策。</p>}
        {draft && <p role="status">草稿已保存，可以继续提交原申请。</p>}
        {writes.error !== null && <ErrorPanel error={writes.error} />}
        <div className="form-actions">
          <button className="button primary" type="submit" disabled={!allowed || !canSubmit || writes.busy}>
            提交申请
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function requestCommand(view: AccessGrantView): AccessCommand {
  return {
    action: "request",
    input: {
      grant_id: view.grant_id, request_version: view.version,
      scope_ref: view.definition.scope_ref, policy_ref: view.definition.policy_ref,
      reason: view.definition.reason,
    },
  };
}

export function allowedApiActions(
  view: AccessGrantView, principal: string, permissions: Set<string>,
): Action[] {
  const actions: Action[] = [];
  if (view.status === "Draft" && view.requested_by === principal) actions.push("request");
  if (view.status === "Pending" && view.requested_by !== principal) actions.push("approve");
  if (view.status === "Approved") {
    if (view.enforcement_state === "ENABLED") actions.push("disable");
    else if (view.verification_state === "Passed" && view.verification_ref) actions.push("enable");
    else if (view.verification_state !== "Pending") actions.push("verify");
  }
  if (["Draft", "Pending", "Approved"].includes(view.status)) actions.push("revoke");
  return actions.filter((action) => permissions.has(`access_grant.${action}`));
}

export function apiActionLabel(action: Action) {
  return MUTATION_LABELS[action];
}

export function ApiAccessManagement({
  api, context, action, view, close, saved, refresh,
}: ScopeProps & {
  action: Action; view: AccessGrantView; close: () => void; saved: Saved; refresh: () => void;
}) {
  const [reason, setReason] = useState("");
  const [decision, setDecision] = useState<"APPROVE" | "REJECT">("APPROVE");
  const [expiry, setExpiry] = useState(localTime(view.definition.expires_at));
  const [profile, setProfile] = useState("");
  const writes = useWriteOperation();
  const profiles = useQuery({
    queryKey: resourceKey(context, "api-access-verification-profiles", { id: view.grant_id, version: view.version }),
    enabled: action === "verify",
    queryFn: ({ signal }) => listApiVerificationProfiles(api, context, view, signal),
  });
  const expiration = Date.parse(expiry);
  const validExpiry = Date.now() < expiration && expiration <= Date.parse(view.definition.expires_at);
  const canSubmit = action === "request" || (action === "verify" ? Boolean(profile)
    : Boolean(reason.trim()) && (action !== "approve" || decision === "REJECT" || validExpiry));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) return;
    void writes.run(async (signal, key) => {
      const base = { grant_id: view.grant_id, request_version: view.version };
      const state = {
        ...base, scope_ref: view.approved_scope_ref ?? view.definition.scope_ref,
        policy_ref: view.definition.policy_ref, reason: reason.trim(),
      };
      let command: AccessCommand;
      switch (action) {
        case "request":
          command = requestCommand(view);
          break;
        case "approve":
          command = { action, input: {
            ...base, resource_revision: view.definition.resource_revision, decision,
            scope_ref: decision === "APPROVE" ? view.definition.scope_ref : null,
            expires_at: decision === "APPROVE" ? new Date(expiration).toISOString() : null,
            reason: reason.trim(), evidence_refs: [`access-grant-request:${view.request_ref}`],
          } };
          break;
        case "verify":
          command = { action, input: { ...base, profile_ref: profile, scope_ref: state.scope_ref } };
          break;
        case "enable":
          if (!view.verification_ref) throw new Error("当前授权缺少核查回执");
          command = { action, input: { ...state, verification_ref: view.verification_ref } };
          break;
        default:
          command = { action, input: state };
      }
      await writeApiGrant(api, context, command, key(command), signal);
      const persisted = await getApiGrant(api, context, view.grant_id, signal);
      if (!signal.aborted) saved(persisted);
    });
  }

  return (
    <Dialog title={MUTATION_LABELS[action]} close={() => { if (!writes.busy) close(); }}>
      <form className="dev7" onSubmit={submit} aria-busy={writes.busy}>
        <dl className="facts">
          <div><dt>原授权</dt><dd>{view.grant_id}</dd></div>
          <div><dt>接口版本</dt><dd>{view.definition.resource_revision}</dd></div>
          <div><dt>授权范围</dt><dd>{view.approved_scope_ref ?? view.definition.scope_ref}</dd></div>
          <div><dt>申请理由</dt><dd>{view.definition.reason}</dd></div>
        </dl>
        {action === "approve" && <>
          <label className="field">审批结论<select value={decision}
            onChange={(event) => setDecision(event.target.value === "APPROVE" ? "APPROVE" : "REJECT")}>
            <option value="APPROVE">批准申请</option><option value="REJECT">拒绝申请</option>
          </select></label>
          {decision === "APPROVE" && <label className="field">批准有效期
            <input required type="datetime-local" value={expiry}
              onChange={(event) => setExpiry(event.target.value)} />
          </label>}
        </>}
        {action === "verify" ? <>
          <label className="field">核查配置
            <select required value={profile} onChange={(event) => setProfile(event.target.value)}>
              <option value="">请选择已发布配置</option>
              {profiles.data?.map((item) => <option key={item.id} value={item.id}>{item.definition.name}</option>)}
            </select>
          </label>
          {profiles.isLoading && <StatusPanel state="loading" />}
          {profiles.isError && <ErrorPanel error={profiles.error} />}
          {profiles.data?.length === 0 && <p role="status">当前授权无匹配的核查配置。</p>}
        </> : action !== "request" && <label className="field">
          {action === "approve" ? "审批意见" : action === "revoke" ? "收回原因" : "变更原因"}
          <textarea required maxLength={2000} rows={3} value={reason}
            onChange={(event) => setReason(event.target.value)} />
        </label>}
        {writes.error !== null && <ApiAccessError error={writes.error} retry={refresh} />}
        <div className="form-actions">
          <button className={`button ${action === "revoke" ? "danger" : "primary"}`}
            type="submit" disabled={!canSubmit || writes.busy}>
            {action === "approve" ? "提交审批结论" :
              action === "revoke" ? "确认收回" : MUTATION_LABELS[action]}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
