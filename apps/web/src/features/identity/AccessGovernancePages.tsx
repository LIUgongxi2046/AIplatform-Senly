import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import type {
  AuthorizationRolePage,
  ResourceAuthorizationPage,
  ResourceAuthorizationView,
  ServiceIdentityPage,
} from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { validator } from "../../lib/schema";
import { CredentialReferenceScreen } from "./IdentityManagementScreens";
import { AdminRolesPanel } from "./AdminRbacPanels";
import { readCase, readCases } from "../cases/api";

const SCHEMA = "urn:senly:lld:identity:1.0.0";
const grantsValidator = validator<ResourceAuthorizationPage>(
  SCHEMA,
  "ResourceAuthorizationPage",
);
const grantValidator = validator<ResourceAuthorizationView>(
  SCHEMA,
  "ResourceAuthorizationView",
);
const rolesValidator = validator<AuthorizationRolePage>(
  SCHEMA,
  "AuthorizationRolePage",
);
const servicesValidator = validator<ServiceIdentityPage>(
  SCHEMA,
  "ServiceIdentityPage",
);
const GRANT_STATUS: Record<string, string> = {
  Draft: "草稿",
  Pending: "待审批",
  Approved: "已授权",
  Rejected: "已拒绝",
  Revoked: "已收回",
  Expired: "已到期",
  Superseded: "已替代",
};
const LIFECYCLE: Record<string, string> = {
  Pending: "待激活",
  Active: "有效",
  Suspended: "已暂停",
  Revoked: "已撤销",
  Expired: "已过期",
  Unknown: "未知",
};

function stamped(value: string | null) {
  return value === null ? "未提供" : new Date(value).toLocaleString("zh-CN", {
    hour12: false,
  });
}

function localInput(value: string) {
  const date = new Date(value);
  const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function useGrantPages(
  api: ScreenProps["api"],
  context: ScreenProps["context"],
  filter: Record<string, string> = {},
) {
  const [cursor, setCursor] = useState<string | null>(null);
  const query = useQuery({
    queryKey: resourceKey(context, "resource-authorizations", {
      ...filter,
      cursor,
    }),
    queryFn: ({ signal }) => {
      const parameters = new URLSearchParams({ limit: "50" });
      if (filter.resource && /^[0-9a-f-]{36}$/i.test(filter.resource)) {
        parameters.set("resource_id", filter.resource);
      }
      if (cursor) parameters.set("cursor", cursor);
      return api.read(
        `/api/v1/resource-authorizations?${parameters}`,
        grantsValidator,
        signal,
      );
    },
  });
  return { query, setCursor };
}

function CursorFooter({
  next,
  hasNext,
  onNext,
  hasBack,
  onBack,
}: {
  next: string | null;
  hasNext: boolean;
  onNext: () => void;
  hasBack: boolean;
  onBack: () => void;
}) {
  return (
    <div className="form-actions">
      <button type="button" className="button" onClick={onBack} disabled={!hasBack}>
        上一页
      </button>
      <button type="button" className="button" onClick={onNext} disabled={!hasNext}>
        下一页
      </button>
      {!next && <span>已到最后一页</span>}
    </div>
  );
}

function GrantOperations({
  api,
  context,
  view,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  view: ResourceAuthorizationView;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [policyRef, setPolicyRef] = useState("");
  const [profileRef, setProfileRef] = useState("");
  const [evidenceRef, setEvidenceRef] = useState("");
  const [scopeRef, setScopeRef] = useState(view.definition.boundary.scope_ref);
  const [expiresAt, setExpiresAt] = useState(
    localInput(view.definition.boundary.expires_at),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const send = async (command: string, body: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    const controller = new AbortController();
    try {
      await api.writeVersioned(
        `/api/v1/resource-authorizations/${view.resource_id}/${command}`,
        body,
        crypto.randomUUID(),
        view.version,
        grantValidator,
        controller.signal,
      );
      await client.invalidateQueries({
        queryKey: resourceKey(context, "resource-authorizations").slice(0, -1),
      });
      setOpen(null);
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  };

  const base = {
    grant_id: view.grant_id,
    request_version: view.version,
  };

  return (
    <div>
      <button
        type="button"
        className="button"
        onClick={() => setOpen(open === view.grant_id ? null : view.grant_id)}
      >
        处理此授权
      </button>
      {open === view.grant_id && (
        <div className="form-grid section-space" aria-busy={busy}>
          <label className="field">
            原因
            <input value={reason} onChange={(event) => setReason(event.target.value)} />
          </label>
          <label className="field">
            政策引用
            <input value={policyRef} onChange={(event) => setPolicyRef(event.target.value)} />
          </label>
          <label className="field">
            授权作用范围
            <input value={scopeRef} onChange={(event) => setScopeRef(event.target.value)} />
          </label>
          <label className="field">
            有效期限
            <input
              type="datetime-local"
              value={expiresAt}
              onChange={(event) => setExpiresAt(event.target.value)}
            />
          </label>
          <label className="field">
            证据引用
            <input value={evidenceRef} onChange={(event) => setEvidenceRef(event.target.value)} />
          </label>
          {view.status === "Pending" && (
            <button
              type="button"
              className="button primary"
              disabled={busy || !reason.trim() || !scopeRef.trim() || !evidenceRef.trim()}
              onClick={() =>
                void send("approve", {
                  ...base,
                  resource_revision: view.definition.boundary.resource_revision,
                  decision: "APPROVE",
                  scope_ref: scopeRef,
                  expires_at: new Date(expiresAt).toISOString(),
                  reason,
                  evidence_refs: [evidenceRef],
                })
              }
            >
              批准申请
            </button>
          )}
          {view.status === "Pending" && (
            <button
              type="button"
              className="button"
              disabled={busy || !reason.trim() || !evidenceRef.trim()}
              onClick={() =>
                void send("approve", {
                  ...base,
                  resource_revision: view.definition.boundary.resource_revision,
                  decision: "REJECT",
                  scope_ref: null,
                  expires_at: null,
                  reason,
                  evidence_refs: [evidenceRef],
                })
              }
            >
              拒绝申请
            </button>
          )}
          {view.status === "Approved" && view.verification_state !== "Passed" && (
            <label className="field">
              核查说明引用
              <input value={profileRef} onChange={(event) => setProfileRef(event.target.value)} />
              <button
                type="button"
                className="button"
                disabled={busy || !profileRef.trim()}
                onClick={() =>
                  void send("verify", {
                    ...base,
                    profile_ref: profileRef,
                    scope_ref: scopeRef,
                  })
                }
              >
                核查此对象
              </button>
            </label>
          )}
          {view.status === "Approved" && view.verification_state === "Passed" && !view.effective && (
            <button
              type="button"
              className="button primary"
              disabled={busy || !reason.trim() || !policyRef.trim()}
              onClick={() =>
                void send("enable", {
                  ...base,
                  verification_ref: view.verification_ref,
                  scope_ref: scopeRef,
                  policy_ref: policyRef,
                  reason,
                })
              }
            >
              启用授权
            </button>
          )}
          {view.status === "Approved" && view.effective && (
            <button
              type="button"
              className="button"
              disabled={busy || !reason.trim() || !policyRef.trim()}
              onClick={() =>
                void send("disable", {
                  ...base,
                  scope_ref: scopeRef,
                  policy_ref: policyRef,
                  reason,
                })
              }
            >
              停用授权
            </button>
          )}
          {view.status !== "Revoked" && view.status !== "Rejected" && (
            <button
              type="button"
              className="button"
              disabled={busy || !reason.trim() || !policyRef.trim()}
              onClick={() =>
                void send("revoke", {
                  ...base,
                  scope_ref: scopeRef,
                  policy_ref: policyRef,
                  reason,
                })
              }
            >
              收回授权
            </button>
          )}
          {error !== null && <ErrorPanel error={error} />}
        </div>
      )}
    </div>
  );
}

function GrantTable({
  api,
  context,
  filter,
  actions,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  filter?: Record<string, string>;
  actions?: boolean;
}) {
  const { query, setCursor } = useGrantPages(api, context, filter);
  const [history, setHistory] = useState<(string | null)[]>([null]);
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  if (!query.data) return null;
  const rows = query.data.items.filter(
    (item) =>
      (!filter?.kind || item.definition.boundary.resource_kind === filter.kind) &&
      (!filter?.resource || item.definition.boundary.resource_id === filter.resource),
  );
  return (
    <section aria-label="资源访问授权记录" className="panel section-space">
      <div className="table-wrap">
        <table>
          <caption>资源访问授权</caption>
          <thead>
            <tr>
              <th scope="col">授权资源</th>
              <th scope="col">申请主体</th>
              <th scope="col">允许动作</th>
              <th scope="col">作用范围</th>
              <th scope="col">用途</th>
              <th scope="col">有效期</th>
              <th scope="col">状态</th>
              <th scope="col">生效</th>
              <th scope="col">决定人</th>
              <th scope="col">决定时间</th>
              <th scope="col">证据</th>
              {actions && <th scope="col">操作</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.resource_id}>
                <td>
                  {row.definition.boundary.resource_kind} {row.resource_id}
                </td>
                <td>{row.definition.boundary.subject_id}</td>
                <td>{row.definition.boundary.actions.join("、")}</td>
                <td>{row.definition.boundary.scope_ref}</td>
                <td>{row.definition.boundary.purpose}</td>
                <td>
                  {stamped(row.definition.boundary.valid_from)} 至
                  {stamped(row.definition.boundary.expires_at)}
                </td>
                <td>{GRANT_STATUS[row.status] ?? row.status}</td>
                <td>{row.effective ? "已生效" : "未生效"}</td>
                <td>{row.decided_by ?? "未决定"}</td>
                <td>{stamped(row.decided_at)}</td>
                <td>{row.decision_ref ?? "未提供"}</td>
                {actions && (
                  <td>
                    <GrantOperations api={api} context={context} view={row} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && <StatusPanel state="empty" />}
      <CursorFooter
        next={query.data.next_cursor}
        hasNext={Boolean(query.data.next_cursor)}
        onNext={() => {
          if (!query.data?.next_cursor) return;
          setHistory((current) => [...current, query.data!.next_cursor]);
          setCursor(query.data.next_cursor);
        }}
        hasBack={history.length > 1}
        onBack={() => {
          const previous = history[history.length - 2];
          if (previous === undefined) return;
          setHistory((current) => current.slice(0, -1));
          setCursor(previous);
        }}
      />
    </section>
  );
}

export function AuthorizationChangePage({ context, api }: ScreenProps) {
  return (
    <section aria-label="授权变更记录">
      <h1>授权变更记录</h1>
      <GrantTable api={api} context={context} />
    </section>
  );
}

export function AccessRequestPage({ context, api, params }: ScreenProps) {
  const [resourceKind, setResourceKind] = useState(
    params.get("kind") === "API" ? "API" : "BUSINESS_OBJECT",
  );
  const [resourceId, setResourceId] = useState(params.get("case") ?? params.get("api") ?? "");
  const scopeRef = context.scope_id;
  const purpose = context.purpose;
  const [reason, setReason] = useState("");
  const [caseCursor, setCaseCursor] = useState<string | null>(null);
  const [caseHistory, setCaseHistory] = useState<(string | null)[]>([null]);
  const runId = params.get("run");
  const run = useQuery({
    queryKey: resourceKey(context, "access-request-run", { runId }),
    queryFn: ({ signal }) => api.run(runId!, signal),
    enabled: Boolean(runId),
  });
  const cases = useQuery({
    queryKey: resourceKey(context, "access-request-cases", { caseCursor }),
    queryFn: ({ signal }) => readCases(api, signal, caseCursor ? { cursor: caseCursor } : {}),
  });
  const selectedCase = useQuery({
    queryKey: resourceKey(context, "access-request-case", { resourceId, resourceKind }),
    queryFn: ({ signal }) => readCase(api, resourceId, signal),
    enabled:
      resourceKind === "BUSINESS_OBJECT" &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(resourceId),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
  };
  return (
    <section aria-label="资源访问申请">
      <div className="page-head"><h1>资源访问申请</h1></div>
      <div className="recovery-layout">
      <section className="panel panel-pad">
      <h2>资源访问申请</h2>
      <p>登记具体资源与用途，由资源负责人核查；申请记录不会扩展当前身份权限。</p>
      <dl className="facts">
        <div><dt>来源 Run</dt><dd>{run.data?.run_id ?? "未关联"}</dd></div>
        <div><dt>业务对象</dt><dd>{selectedCase.data?.title ?? "尚未选择"}</dd></div>
        <div><dt>当前版本</dt><dd>{selectedCase.data?.version ?? "尚未读取"}</dd></div>
        <div><dt>作用范围</dt><dd>{scopeRef ?? "未选择"}</dd></div>
        <div><dt>用途</dt><dd>{purpose ?? "未提供"}</dd></div>
      </dl>
      <form onSubmit={submit}>
        <label className="field">
          处理依据
          <textarea required rows={3} value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>
        <p>当前对象尚未取得完整审批依据，暂不能登记申请。</p>
        <button className="button primary" type="submit" disabled>
          登记访问申请
        </button>
      </form>
      {selectedCase.isError && <ErrorPanel error={selectedCase.error} />}
      </section>
      <aside>
        <section className="panel panel-pad">
          <h2>任务当前状态</h2>
          {run.isLoading && runId && <StatusPanel state="loading" />}
          {run.isError && <ErrorPanel error={run.error} />}
          {run.data ? (
            <dl className="facts">
              <div><dt>执行</dt><dd>{run.data.execution_state}</dd></div>
              <div><dt>业务</dt><dd>{run.data.business_state.state ?? "未提供"}</dd></div>
              <div><dt>计量</dt><dd>{run.data.metering_state}</dd></div>
              <div><dt>审计</dt><dd>{run.data.audit_state}</dd></div>
            </dl>
          ) : !runId ? <p>当前没有关联任务</p> : null}
        </section>
        <section className="panel panel-pad">
          <h2>关联证据</h2>
          {runId && <Link to={`/R07?run=${encodeURIComponent(runId)}`}>任务审计记录</Link>}
          <Link to="/I11">履约与差异</Link>
        </section>
      </aside>
      </div>
      <section className="panel panel-pad section-space">
        <h2>定位原业务对象</h2>
        {cases.isError && <ErrorPanel error={cases.error} />}
        {cases.isPending && <StatusPanel state="loading" />}
        {cases.data && (
          <><div className="table-wrap"><table>
            <thead><tr><th scope="col">业务对象</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
            <tbody>{cases.data.items.map((item) => (
              <tr key={item.case_id}>
                <td>{item.title}<small>{item.case_id}</small></td>
                <td>{item.status}</td>
                <td><button type="button" className="text-button" onClick={() => {
                  setResourceKind("BUSINESS_OBJECT");
                  setResourceId(item.case_id);
                }}>核查此对象</button></td>
              </tr>
            ))}</tbody>
          </table></div>
          {cases.data.items.length === 0 && <StatusPanel state="empty" />}
          <CursorFooter
            next={cases.data.next_cursor}
            hasNext={Boolean(cases.data.next_cursor)}
            onNext={() => {
              if (!cases.data?.next_cursor) return;
              setCaseHistory((current) => [...current, cases.data!.next_cursor]);
              setCaseCursor(cases.data.next_cursor);
            }}
            hasBack={caseHistory.length > 1}
            onBack={() => {
              const previous = caseHistory[caseHistory.length - 2];
              if (previous === undefined) return;
              setCaseHistory((current) => current.slice(0, -1));
              setCaseCursor(previous);
            }}
          /></>
        )}
        <Link to="/I01">查看库存业务列表</Link>
      </section>
      <GrantTable api={api} context={context} actions />
    </section>
  );
}

export function AuthorizationRolePage({ context, api }: ScreenProps) {
  const query = useQuery({
    queryKey: resourceKey(context, "authorization-roles"),
    queryFn: ({ signal }) =>
      api.read("/api/v1/authorization-roles?limit=50", rolesValidator, signal),
  });
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  if (!query.data) return null;
  return (
    <section aria-label="角色授权">
      <h1>角色授权</h1>
      <div className="panel section-space">
        <div className="table-wrap">
          <table>
            <caption>授权角色</caption>
            <thead>
              <tr>
                <th scope="col">角色名称</th>
                <th scope="col">负责人</th>
                <th scope="col">权限集合</th>
                <th scope="col">职责分隔策略</th>
                <th scope="col">可授范围</th>
                <th scope="col">定义版本</th>
                <th scope="col">变更原因</th>
                <th scope="col">状态</th>
                <th scope="col">原决定</th>
              </tr>
            </thead>
            <tbody>
              {query.data.items.map((row) => (
                <tr key={row.resource_id}>
                  <td>{row.definition.name}</td>
                  <td>{row.definition.owner_id}</td>
                  <td>{row.definition.permission_set_ref}</td>
                  <td>{row.definition.separation_policy_ref}</td>
                  <td>{row.definition.grantable_scope_ref}</td>
                  <td>{row.definition.definition_revision}</td>
                  <td>{row.definition.reason}</td>
                  <td>{LIFECYCLE[row.status] ?? row.status}</td>
                  <td>{row.decision_ref ?? "未提供"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {query.data.items.length === 0 && <StatusPanel state="empty" />}
        <p className="caption">数据时点 {stamped(query.data.as_of)}</p>
      </div>
      <AdminRolesPanel context={context} api={api} />
    </section>
  );
}

export function ServiceIdentityPage({ context, api }: ScreenProps) {
  const query = useQuery({
    queryKey: resourceKey(context, "service-identities"),
    queryFn: ({ signal }) =>
      api.read("/api/v1/service-identities?limit=50", servicesValidator, signal),
  });
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  if (!query.data) return null;
  return (
    <section aria-label="服务身份">
      <h1>服务身份</h1>
      <div className="panel section-space">
        <div className="table-wrap">
          <table>
            <caption>受托服务身份</caption>
            <thead>
              <tr>
                <th scope="col">身份名称</th>
                <th scope="col">用途</th>
                <th scope="col">责任部门</th>
                <th scope="col">负责人</th>
                <th scope="col">成本中心</th>
                <th scope="col">服务主体</th>
                <th scope="col">有效期</th>
                <th scope="col">认证版本</th>
                <th scope="col">状态</th>
              </tr>
            </thead>
            <tbody>
              {query.data.items.map((row) => (
                <tr key={row.resource_id}>
                  <td>{row.definition.name}</td>
                  <td>{row.definition.purpose}</td>
                  <td>{row.definition.department_id}</td>
                  <td>{row.definition.responsible_employee_id}</td>
                  <td>{row.definition.cost_center_id}</td>
                  <td>{row.definition.external_subject}</td>
                  <td>
                    {stamped(row.definition.valid_from)} 至
                    {stamped(row.definition.valid_until)}
                  </td>
                  <td>{row.authentication_version}</td>
                  <td>{LIFECYCLE[row.status] ?? row.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {query.data.items.length === 0 && <StatusPanel state="empty" />}
        <p className="caption">数据时点 {stamped(query.data.as_of)}</p>
      </div>
    </section>
  );
}

export function CredentialReferencePage(props: ScreenProps) {
  return <CredentialReferenceScreen key={props.context.request_epoch} {...props} />;
}
