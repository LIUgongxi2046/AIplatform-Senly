import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { AccessGrantView } from "@senly/contracts/capabilities";
import type { ScreenProps } from "../../app/SenlyApplication";
import { permitted, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  allowedApiActions, apiActionLabel, ApiAccessError, ApiAccessManagement, ApiAccessRequest,
} from "./ApiAccessActions";
import {
  assertScope, dailyBudgetLabel, getApiGrant, getApiOption, listApiGrants,
  listApiOptions, listApiQuotaPolicies,
  readAllPages, type AccessCommand, type ApiOption,
} from "./api-access";
import { auditPageValidator, listServiceIdentities } from "./identity-api";

const STATES: Record<AccessGrantView["status"], string> = {
  Draft: "草稿", Pending: "待审批", Approved: "已批准", Rejected: "已拒绝",
  Revoked: "已收回", Expired: "已到期", Superseded: "已替代",
};
const AUDIT_ACTION: Record<string, string> = {
  create: "保存草稿", request: "提交申请", approve: "记录审批", verify: "提交核查",
  verification_recorded: "保存核查结果", verification_stopped: "结束核查",
  enable: "启用授权", disable: "停用授权", revoke: "收回授权", consumer_applied: "消费方应用",
};
const ACTIONS = [
  "create", "request", "approve", "verify", "enable", "disable", "revoke",
] as const;

function timeLabel(value: string | null) {
  return value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "未提供";
}

function statusLabel(view: AccessGrantView) {
  if (view.effective) return "已授权";
  if (view.status !== "Approved") return STATES[view.status];
  if (view.enforcement_state === "ENABLED") return "等待消费方应用";
  if (view.verification_state === "Pending") return "核查中";
  if (view.verification_state === "Passed") return "未启用";
  return "已批准";
}

function stateKey(view: AccessGrantView) {
  if (view.effective) return "Effective";
  return view.status;
}

type Filters = { project: string; environment: string; status: string };
const noFilter: Filters = { project: "", environment: "", status: "" };

export function ApiAccessPage({ api, context, params, workbench }: ScreenProps) {
  const apiId = params.get("api");
  const grantId = params.get("grant");
  const invalidRoute = params.getAll("api").length > 1 || params.getAll("grant").length > 1 ||
    (params.has("api") && !apiId) || (params.has("grant") && !grantId) || params.has("tool");
  const [requestOpen, setRequestOpen] = useState(false);
  const [operation, setOperation] = useState<{ id: string; action: AccessCommand["action"] } | null>(null);
  const [draftFilters, setDraftFilters] = useState(noFilter);
  const [filters, setFilters] = useState(noFilter);
  const [confirmation, setConfirmation] = useState("");
  const client = useQueryClient();
  const navigate = useNavigate();
  const target = useQuery({
    queryKey: resourceKey(context, "tooling-api-identity", { apiId }),
    enabled: Boolean(apiId) && !invalidRoute,
    queryFn: ({ signal }) => {
      if (!apiId) throw new Error("缺少接口编号");
      return getApiOption(api, context, apiId, signal);
    },
  });
  const session = useQuery({
    queryKey: resourceKey(context, "api-access-actions"),
    enabled: !invalidRoute,
    queryFn: ({ signal }) => api.session(signal),
  });
  const can = (action: string, id = context.organization_id) =>
    session.data !== undefined && context.purpose != null &&
      permitted(session.data, context, id, action, context.purpose);
  const directory = useQuery({
    queryKey: resourceKey(context, "tooling-api-directory-for-access"),
    enabled: !invalidRoute && can("api.read"),
    queryFn: ({ signal }) => listApiOptions(api, context, signal),
  });
  const permissions = new Set<string>(
    ACTIONS.map((action) => `access_grant.${action}`).filter((action) => can(action)),
  );
  const roleIds = session.data?.memberships.find((item) =>
    item.organization_id === context.organization_id &&
    item.membership_id === context.membership_id,
  )?.role_ids ?? [];
  const grants = useQuery({
    queryKey: resourceKey(context, "access-grants", { apiId, id: target.data?.identity.resource_id }),
    enabled: !invalidRoute && (!apiId || Boolean(target.data)),
    queryFn: ({ signal }) => listApiGrants(api, context, target.data?.identity.resource_id, signal),
    refetchInterval: (query) => query.state.data?.some(waitingForApplication) ? 2500 : false,
  });
  const selectedId = operation?.id ?? grantId;
  const selected = useQuery({
    queryKey: resourceKey(context, "access-grant-detail", { id: selectedId }),
    enabled: Boolean(selectedId) && !invalidRoute && (!apiId || Boolean(target.data)),
    queryFn: async ({ signal }) => {
      if (!selectedId) throw new Error("缺少授权编号");
      const view = await getApiGrant(api, context, selectedId, signal);
      if (target.data && view.definition.resource_id !== target.data.identity.resource_id)
        throw new Error("授权编号不属于当前接口");
      return view;
    },
    refetchInterval: (query) => !operation && query.state.data &&
      waitingForApplication(query.state.data) ? 2500 : false,
  });
  const quotas = useQuery({
    queryKey: resourceKey(context, "api-access-quotas-for-display"),
    enabled: Boolean(grants.data?.length) && can("asset_revision.read"),
    queryFn: ({ signal }) => listApiQuotaPolicies(api, context, signal),
  });
  const consumers = useQuery({
    queryKey: resourceKey(context, "api-access-consumers-for-display"),
    enabled: Boolean(grants.data?.length) && can("service_identity.read"),
    queryFn: ({ signal }) => readAllPages(
      (cursor) => listServiceIdentities(api, { cursor, limit: 100 }, signal),
    ).then((items) => items.map((item) => {
      assertScope(context, item);
      return item;
    })),
  });
  const objectRef = selected.data ? `access-grant:${selected.data.grant_id}` : null;
  const history = useQuery({
    queryKey: resourceKey(context, "api-access-history", { objectRef, version: selected.data?.version }),
    enabled: Boolean(objectRef) && can("audit.read"),
    queryFn: async ({ signal }) => {
      if (!objectRef) throw new Error("缺少审计对象");
      const entries = await readAllPages((cursor) => {
        const query = new URLSearchParams({ object_ref: objectRef, limit: "100" });
        if (cursor) query.set("cursor", cursor);
        return api.read(`/api/v1/audit?${query}`, auditPageValidator, signal);
      });
      return entries.map((event) => {
        assertScope(context, event);
        if (event.object_ref !== objectRef) throw new Error("审计对象与当前授权不一致");
        return event;
      });
    },
  });

  function selectGrant(id: string) {
    const next = new URLSearchParams(params);
    next.set("grant", id);
    void navigate(`/T14?${next}`);
  }

  function refresh() {
    void client.invalidateQueries({ queryKey: resourceKey(context, "access-grants").slice(0, -1) });
    void client.invalidateQueries({ queryKey: resourceKey(context, "access-grant-detail").slice(0, -1) });
  }

  function saved(view: AccessGrantView) {
    setRequestOpen(false);
    setOperation(null);
    setConfirmation(statusLabel(view));
    refresh();
    selectGrant(view.grant_id);
  }

  if (invalidRoute) return <ErrorPanel error={new Error("当前接口地址不可用")} />;
  if (apiId && target.isLoading) return <StatusPanel state="loading" />;
  if (target.isError) return <ApiAccessError error={target.error} retry={() => void target.refetch()} />;
  if (grants.isLoading) return <StatusPanel state="loading" />;
  if (grants.isError) return <ApiAccessError error={grants.error} retry={() => void grants.refetch()} />;

  const items = grants.data ?? [];
  const options = target.data ? [target.data] : directory.data ?? [];
  const knownApi = new Map((target.data ? [...(directory.data ?? []), target.data] : options)
    .map((option) => [option.identity.resource_id, option]));
  const projects = new Set([...knownApi.values()].map((item) => item.project_name).filter(Boolean));
  const environments = new Set([
    ...[...knownApi.values()].map((item) => item.environment),
    ...items.filter((item) => !knownApi.has(item.definition.resource_id)).map((item) => item.environment_id),
  ]);
  const visible = items.filter((item) => {
    const resource = knownApi.get(item.definition.resource_id);
    return (!filters.status || stateKey(item) === filters.status) &&
      (!filters.project || resource?.project_name === filters.project) &&
      (!filters.environment || (resource?.environment ?? item.environment_id) === filters.environment);
  });
  const metrics = [
    ["全部授权记录", items.length, "含申请与历史授权", ""],
    ["已授权", items.filter((item) => item.effective).length, "当前有效记录", "Effective"],
    ["待审批", items.filter((item) => item.status === "Pending").length, "等待管理岗位确认", "Pending"],
    ["已到期", items.filter((item) => item.status === "Expired").length, "重新申请后方可调用", "Expired"],
  ] as const;
  const detail = selected.data;
  const detailApi = detail ? knownApi.get(detail.definition.resource_id) : undefined;
  const mayApply = permissions.has("access_grant.create") && permissions.has("access_grant.request");
  const actions = (view: AccessGrantView) => allowedApiActions(view, context.principal_id, permissions);
  const quotaFor = (view: AccessGrantView) =>
    quotas.data?.find((item) => item.id === view.definition.quota_policy_ref)?.definition;
  const nameOfConsumer = (view: AccessGrantView) =>
    consumers.data?.find((item) => item.resource_id === view.definition.consumer.consumer_id)
      ?.definition.name ?? view.definition.consumer.consumer_id;

  return (
    <section className="dev7" aria-label="接口访问授权">
      <div className="page-head"><h1>接口访问授权</h1><div className="actions">
        <button className="button primary" type="button" onClick={() => setRequestOpen(true)}>
          申请访问授权
        </button>
      </div></div>
      {target.data && <ApiTabs resource={target.data} params={params} />}
      <p className="dev7-intro">
        {workbench === "governance"
          ? "按项目、环境、调用范围和有效期审批访问申请。收回授权后可查阅原审批记录。"
          : "开发人员提交访问申请，管理岗位审批。额度、环境和范围变化时需重新申请。"}
        接口凭证绑定消费方服务账户。
      </p>
      {confirmation && <p className="dev7-alert success" role="status">{confirmation}</p>}
      <div className="metric-grid">{metrics.map(([label, value, detail, status]) => (
        <button type="button" className="metric dev7-metric" key={label} onClick={() => {
          setFilters({ ...noFilter, status });
          setDraftFilters({ ...noFilter, status });
        }}>
          <div className="metric-label">{label}<span aria-hidden="true">↗</span></div>
          <div className="metric-number">{value}</div><small>{detail}</small>
        </button>
      ))}</div>
      <form className="dev7-filter" onSubmit={(event) => {
        event.preventDefault();
        setFilters(draftFilters);
      }}>
        <label className="field">项目
          <select value={draftFilters.project} onChange={(event) =>
            setDraftFilters({ ...draftFilters, project: event.target.value })}>
            <option value="">全部项目</option>
            {[...projects].map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <label className="field">环境
          <select value={draftFilters.environment} onChange={(event) =>
            setDraftFilters({ ...draftFilters, environment: event.target.value })}>
            <option value="">全部环境</option>
            {[...environments].map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <label className="field">状态
          <select value={draftFilters.status} onChange={(event) =>
            setDraftFilters({ ...draftFilters, status: event.target.value })}>
            <option value="">全部状态</option><option value="Effective">已授权</option>
            {Object.entries(STATES).map(([status, label]) =>
              <option key={status} value={status}>{label}</option>)}
          </select>
        </label>
        <button className="button" type="submit">查询</button>
        <button className="text-button" type="button" onClick={() => {
          setFilters(noFilter); setDraftFilters(noFilter);
        }}>重置</button>
      </form>
      <section className="panel panel-pad">
        <h2>授权记录 · {visible.length} 项</h2>
        <div className="table-wrap"><table><thead><tr>
          <th>授权资源 / 编号</th><th>项目 / 消费方</th><th>环境与范围</th>
          <th>额度 / 有效期</th><th>状态</th><th>操作</th>
        </tr></thead><tbody>{visible.map((item) => {
          const resource = knownApi.get(item.definition.resource_id);
          const quota = quotaFor(item);
          return <tr key={item.grant_id}>
            <td>{resource?.name ?? item.definition.resource_id}<small>{item.grant_id}</small></td>
            <td>{resource?.project_name || "未登记项目"}<small>{nameOfConsumer(item)}</small></td>
            <td>{resource?.environment ?? item.environment_id}<small>{item.definition.scope_ref}</small></td>
            <td>{quota ? `${quota.requests_per_minute} RPM` : item.definition.quota_policy_ref}
              <small>{timeLabel(item.approved_expires_at ?? item.definition.expires_at)}</small></td>
            <td><span className="pill">{statusLabel(item)}</span></td>
            <td><button className="text-button" type="button" onClick={() => selectGrant(item.grant_id)}>
              授权详情
            </button>{actions(item).filter((action) => action === "approve" || action === "revoke")
              .map((action) => (
                <button className="button" type="button" key={action}
                  onClick={() => setOperation({ id: item.grant_id, action })}>
                  {action === "approve" ? "审批" : "收回"}
                </button>
              ))}</td>
          </tr>;
        })}{visible.length === 0 && <tr><td colSpan={6}><StatusPanel state="empty" /></td></tr>}</tbody></table></div>
      </section>
      {selectedId && selected.isLoading && <StatusPanel state="loading" />}
      {selected.isError && <ApiAccessError error={selected.error} retry={() => void selected.refetch()} />}
      {detail && (grantId || !operation) && <section className="panel panel-pad">
        <h2>授权详情 · {detail.grant_id}</h2>
        <div className="grid-two">
          <dl className="facts">
            <div><dt>资源</dt><dd>{detailApi?.name ?? detail.definition.resource_id}</dd></div>
            <div><dt>接口版本</dt><dd>{detail.definition.resource_revision}</dd></div>
            <div><dt>项目</dt><dd>{detailApi?.project_name || "未登记项目"}</dd></div>
            <div><dt>消费方</dt><dd>{nameOfConsumer(detail)}</dd></div>
            <div><dt>申请人</dt><dd>{detail.requested_by}</dd></div>
            <div><dt>环境</dt><dd>{detailApi?.environment ?? detail.environment_id}</dd></div>
            <div><dt>授权范围</dt><dd>{detail.approved_scope_ref ?? detail.definition.scope_ref}</dd></div>
            <div><dt>用途</dt><dd>{detail.definition.purpose}</dd></div>
            <div><dt>允许动作</dt><dd>{detail.definition.actions.join("、")}</dd></div>
          </dl>
          <dl className="facts">
            <div><dt>状态</dt><dd>{statusLabel(detail)}</dd></div>
            <div><dt>请求额度</dt><dd>{quotaFor(detail)?.requests_per_minute ?? "未提供"}</dd></div>
            <div><dt>每日预算</dt><dd>{dailyBudgetLabel(quotaFor(detail)?.daily_budget)}</dd></div>
            <div><dt>有效期</dt><dd>{timeLabel(detail.approved_expires_at ?? detail.definition.expires_at)}</dd></div>
            <div><dt>审批人</dt><dd>{detail.decided_by ?? "尚未决定"}</dd></div>
            <div><dt>核查回执</dt><dd>{detail.verification_ref ?? "未提供"}</dd></div>
            <div><dt>撤销回执</dt><dd>{detail.revocation_ref ?? "未提供"}</dd></div>
          </dl>
        </div>
        <p>申请理由：{detail.definition.reason}</p>
        {history.isError && <ApiAccessError error={history.error} retry={() => void history.refetch()} />}
        {history.data && <div className="table-wrap"><table><thead><tr>
          <th>时间</th><th>操作人</th><th>动作</th><th>依据</th>
        </tr></thead><tbody>{history.data.map((item) => (
          <tr key={item.event_id}>
            <td>{timeLabel(item.occurred_at)}</td><td>{item.actor_id}</td>
            <td>{AUDIT_ACTION[item.event_type.split(".").at(-1) ?? ""] ?? item.event_type}</td>
            <td>{item.evidence_refs.join("、")}</td>
          </tr>
        ))}</tbody></table></div>}
        <div className="form-actions">
          {detailApi && <Link className="button" to={apiHref("T13", detailApi, params)}>接口文档</Link>}
          {params.get("project") && <Link className="button"
            to={`/D09?project=${encodeURIComponent(params.get("project") ?? "")}`}>项目环境配置</Link>}
          {actions(detail).map((action) => (
            <button className="button" key={action} type="button"
              onClick={() => setOperation({ id: detail.grant_id, action })}>
              {apiActionLabel(action)}
            </button>
          ))}
        </div>
      </section>}
      {requestOpen && <ApiAccessRequest api={api} context={context} options={options}
        currentApi={target.data} allowed={mayApply} roleIds={roleIds}
        close={() => setRequestOpen(false)} saved={saved} drafted={refresh} />}
      {operation && detail && actions(detail).includes(operation.action) &&
        <ApiAccessManagement key={`${operation.id}:${operation.action}:${detail.version}`}
          api={api} context={context} action={operation.action} view={detail}
          close={() => setOperation(null)} refresh={refresh} saved={saved} />}
      {operation && detail && !actions(detail).includes(operation.action) &&
        <p role="status">当前授权版本无法执行所选操作。
          <button type="button" className="text-button" onClick={() => setOperation(null)}>关闭提示</button>
        </p>}
    </section>
  );
}

function waitingForApplication(item: AccessGrantView) {
  return item.status === "Approved" && (
    item.verification_state === "Pending" || (item.enforcement_state === "ENABLED" && !item.effective)
  );
}

function apiHref(page: string, resource: ApiOption, params: URLSearchParams) {
  const next = new URLSearchParams(params);
  next.delete("grant");
  next.set("api", resource.api_id);
  return `/${page}?${next}`;
}

function ApiTabs({ resource, params }: { resource: ApiOption; params: URLSearchParams }) {
  return <>
    <div className="dev7-context"><div><strong>{resource.name}</strong>
      <small>{resource.api_id} · {resource.environment}</small></div></div>
    <nav className="dev7-subnav" aria-label="接口管理">
      {([["T12", "接口详情"], ["T13", "接口文档"], ["T14", "访问授权"], ["T10", "版本与变更"]] as const)
        .map(([page, label]) => <Link key={page} to={apiHref(page, resource, params)}
          className={`dev7-subnav-link${page === "T14" ? " active" : ""}`}
          aria-current={page === "T14" ? "page" : undefined}>{label}</Link>)}
    </nav>
  </>;
}
