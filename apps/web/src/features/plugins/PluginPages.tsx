import { Link, useInRouterContext, useNavigate } from "react-router";
import { useCallback, useEffect, useRef, useState, type FormEvent, type MutableRefObject, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  CredentialBrokerBindingView, McpDriftRecord, PluginInstallation, PluginPackage, PluginScanIssue,
} from "@senly/contracts/governance-upgrade-v1.8.0";
import type { ValidateFunction } from "ajv";
import { Ajv2020 } from "ajv/dist/2020.js";
import { fullFormats } from "ajv-formats/dist/formats.js";
import upgradeSchema from "../../../../../design/lld/governance-upgrade-v1.8.0.schema.json";
import sharedSchema from "../../../../../design/lld/shared.schema.json";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { arrayValidator, checked, validator } from "../../lib/schema";
import { icon } from "../../shell/ShellChrome";

const base = "/api/v1/plugins";
const schema = "urn:senly:lld:governance-upgrade:1.8.0";
const packages = arrayValidator<PluginPackage>(schema, ["PluginPackage"]);
const packageView = validator<PluginPackage>(schema, "PluginPackage");
const installation = validator<PluginInstallation>(schema, "PluginInstallation");
const driftRecords = arrayValidator<McpDriftRecord>(schema, ["McpDriftRecord"]);
const driftRecord = validator<McpDriftRecord>(schema, "McpDriftRecord");
const binding = validator<CredentialBrokerBindingView>(schema, "CredentialBrokerBindingView");
const bindings = arrayValidator<CredentialBrokerBindingView>(schema, ["CredentialBrokerBindingView"]);

interface Receipt {
  receipt_id: string;
  audit_event_id: string;
  actor_id: string;
  scope: "GLOBAL" | "ORGANIZATION";
  reason: string;
  disabled_at: string;
}

interface Directory {
  circuit_version: string;
  receipt: Receipt | null;
  installations: PluginInstallation[];
}

interface OrganizationDisableImpact {
  organization_id: string;
  organization_name: string | null;
  active_installation_count: number;
  counted_at: string;
  circuit_version: string;
  receipt: Receipt | null;
}

interface Report { package: PluginPackage; issues: PluginScanIssue[] }
interface Observation {
  plugin_id: string;
  installation_id: string;
  state: string;
  calls: number | null;
  p95_ms: number | null;
  error_rate: number | null;
  hook_block_rate: number | null;
  delegation_failures: number | null;
}

const pluginValidators = new Ajv2020({ strict: false, schemas: [sharedSchema, upgradeSchema] });
for (const [name, format] of Object.entries(fullFormats)) pluginValidators.addFormat(name, format);
const uuid = { type: "string", format: "uuid" };
const receiptSchema = {
  type: "object", additionalProperties: false,
  required: ["receipt_id", "audit_event_id", "actor_id", "scope", "reason", "disabled_at"],
  properties: {
    receipt_id: uuid, audit_event_id: uuid, actor_id: uuid,
    scope: { enum: ["GLOBAL", "ORGANIZATION"] }, reason: { type: "string" },
    disabled_at: { type: "string", format: "date-time" },
  },
};
const isReceipt = pluginValidators.compile<Receipt>(receiptSchema);
const isDirectory = pluginValidators.compile<Directory>({
  type: "object", required: ["circuit_version", "receipt", "installations"],
  properties: {
    circuit_version: { type: "string", pattern: "^[1-9][0-9]*$" },
    receipt: { anyOf: [receiptSchema, { type: "null" }] },
    installations: { type: "array", items: { $ref: `${schema}#/$defs/PluginInstallation` } },
  },
});
const isOrganizationImpact = pluginValidators.compile<OrganizationDisableImpact>({
  type: "object",
  additionalProperties: false,
  required: [
    "organization_id", "organization_name", "active_installation_count",
    "counted_at", "circuit_version", "receipt",
  ],
  properties: {
    organization_id: uuid,
    organization_name: { type: ["string", "null"] },
    active_installation_count: { type: "integer", minimum: 0 },
    counted_at: { type: "string", format: "date-time" },
    circuit_version: { type: "string", pattern: "^[1-9][0-9]*$" },
    receipt: { anyOf: [receiptSchema, { type: "null" }] },
  },
});
const isReport = pluginValidators.compile<Report>({
  type: "object", required: ["package", "issues"],
  properties: {
    package: { $ref: `${schema}#/$defs/PluginPackage` },
    issues: { type: "array", items: { $ref: `${schema}#/$defs/PluginScanIssue` } },
  },
});
const isCredentialTest = pluginValidators.compile<{ state: "Connected" }>({
  type: "object", additionalProperties: false, required: ["state"],
  properties: { state: { const: "Connected" } },
});
const observationMetrics = ["calls", "p95_ms", "error_rate", "hook_block_rate", "delegation_failures"];
const isObservations = pluginValidators.compile<Observation[]>({
  type: "array", items: {
    type: "object", additionalProperties: false,
    required: ["plugin_id", "installation_id", "state", ...observationMetrics],
    properties: {
      plugin_id: uuid, installation_id: uuid, state: { type: "string" },
      ...Object.fromEntries(observationMetrics.map(metric => [metric, { type: ["number", "null"] }])),
    },
  },
});

function usePluginQuery<T>(props: ScreenProps, path: string, validate: ValidateFunction<T>) {
  return useQuery({
    queryKey: resourceKey(props.context, `plugin-${path}`),
    queryFn: async ({ signal }) => checked(validate,
      await (await props.api.response(`${base}/${path}`, signal)).json()),
  });
}

const tabs = [
  ["ALL", "全部插件"], ["StarterPack", "内置 Starter Pack"],
  ["OrgPrivate", "组织私有"], ["PendingReview", "待审核"],
] as const;

function Pill({ status }: { status: string }) {
  const color = ["Published", "Active", "PASS"].includes(status) ? "green" :
    ["ScanFailed", "Revoked", "DriftBlocked", "EmergencyDisabled", "BLOCKING"].includes(status)
      ? "red" : "blue";
  return <span className={`pill ${color}`}>{status}</span>;
}

function Dialog({ title, close, drawer, children }: {
  title: string; close: () => void; drawer?: boolean; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return <dialog ref={ref} aria-label={title} onCancel={close}
    className={drawer ? "panel gov-manifest-drawer" : "panel"}>
    <div className="panel-pad">
      <div className="panel-head"><h2>{title}</h2>
        <button className="button" type="button" onClick={close}>关闭</button></div>
      {children}
    </div>
  </dialog>;
}

export function MarketPage(props: ScreenProps) {
  const query = usePluginQuery(props, "market", packages);
  const [tab, selectTab] = useState<(typeof tabs)[number][0]>("ALL");
  const [term, setTerm] = useState("");
  const [key, selectPackage] = useState<string | null>(null);
  const employee = props.workbench === "employee";
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  const visible = query.data.filter((item) => !employee || item.status === "Published");
  const needle = term.trim().toLowerCase();
  const list = visible.filter((item) => (tab === "ALL" || item.category === tab ||
    (tab === "PendingReview" && item.status === "ReviewPending")) &&
    [item.name, item.plugin_id, item.manifest.plugin_code].some((value) =>
      value.toLowerCase().includes(needle)));
  const selected = visible.find((item) => item.plugin_id === key);
  return <>
    <div className="toolbar">
      <div className="filter-tabs">{tabs.filter(([id]) => id !== "PendingReview" || !employee)
        .map(([id, label]) => <button key={id} className={`tab ${tab === id ? "active" : ""}`}
          type="button" onClick={() => selectTab(id)}>{label}</button>)}</div>
      <label className="search-field">{icon("search")}<input id="market-search" type="search"
        aria-label="搜索插件名称或编号" placeholder="搜索插件名称或编号" value={term}
        onChange={(event) => setTerm(event.target.value)} /></label>
    </div>
    <section className="cards gov-plugin-cards">
      {list.length === 0 && <p className="muted">没有匹配的插件，请调整名称或分类。</p>}
      {list.map((item) => <article key={item.plugin_id} className="app-card">
        <div className="card-top"><span className="icon-tile">{icon("package")}</span>
          <Pill status={item.status} /></div>
        <h2>{item.name}</h2><p>可见范围：{item.visibility_scope} · 本体依赖：{item.manifest.ontology_deps.join(", ")}</p>
        <div className="app-meta"><span>{item.manifest.plugin_code}</span><span>{item.manifest.version}</span></div>
        <footer><span className="gov-diff-row">{item.manifest.rfc8785_digest}</span>
          <button className="text-button" type="button" onClick={() => selectPackage(item.plugin_id)}>查看清单</button>
        </footer>
      </article>)}
    </section>
    {selected && <Dialog title={`${selected.name} 清单详情`} close={() => selectPackage(null)} drawer>
      <dl className="facts">
        <div><dt>插件编号</dt><dd>{selected.plugin_id}</dd></div>
        <div><dt>版本</dt><dd>{selected.manifest.version}</dd></div>
        <div><dt>审核状态</dt><dd><Pill status={selected.status} /></dd></div>
        <div><dt>可见范围</dt><dd>{selected.visibility_scope}</dd></div>
      </dl>
      <h3 className="section-space">清单内容</h3>
      <div className="gov-inline-list">{[selected.manifest.entrypoint, ...selected.manifest.skill_refs,
        ...selected.manifest.mcp_tool_refs, selected.manifest.context_profile_ref,
        ...selected.manifest.ontology_deps].map((ref, index) => <div key={`${index}-${ref}`}
          className="gov-rule-row"><span>{ref}</span><span className="pill">固定修订</span></div>)}</div>
      {!employee && <div className="form-actions">
        <Link className="button" to={`/T16?record=${selected.plugin_id}`}>前往安全扫描</Link>
        {props.workbench === "governance" && selected.status === "Published" &&
          <Link className="button primary" to={`/T17?record=${selected.plugin_id}`}>按组织安装</Link>}
      </div>}
    </Dialog>}
  </>;
}

function useWrite(props: ScreenProps) {
  const client = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), [props.context.request_epoch]);
  async function run(action: (signal: AbortSignal) => Promise<unknown>, success?: () => void) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setError(null);
    setPending(true);
    try {
      await action(controller.signal);
      if (!controller.signal.aborted) {
        success?.();
        await client.invalidateQueries({ queryKey: resourceKey(props.context, "").slice(0, 5) });
      }
    } catch (error: unknown) {
      if (!controller.signal.aborted) setError(error);
    } finally {
      request.current = null;
      setPending(false);
    }
  }
  return { run, pending, feedback: error !== null ? <ErrorPanel error={error} /> : null };
}

export function ScanPage(props: ScreenProps) {
  const market = usePluginQuery(props, "market", packages);
  const [key, setKey] = useState(props.params.get("record") ?? "");
  const [creating, create] = useState(false);
  const [visibility, setVisibility] = useState("ORG_ONLY");
  const [manifestError, setManifestError] = useState(false);
  const write = useWrite(props);
  const report = useQuery({
    enabled: key !== "",
    queryKey: resourceKey(props.context, "plugin-scan", key),
    queryFn: ({ signal }) => props.api.read(`${base}/packages/${key}/scan`, isReport, signal),
  });
  if (market.isPending) return <StatusPanel state="loading" />;
  if (market.isError) return <ErrorPanel error={market.error} />;
  const selected = report.data?.package;
  return <div className="gov-split">
    <section className="panel panel-pad">
      <div className="panel-head"><h2>PluginManifest 打包与静态安全扫描</h2>
        {selected && <Pill status={selected.status} />}</div>
      {props.workbench === "developer" && <div className="form-actions">
        <button className="button" type="button" onClick={() => {
          setManifestError(false);
          create(true);
        }}>创建签名包</button>
      </div>}
      <label className="field"><span>插件修订</span><select value={key} onChange={(e) => setKey(e.target.value)}>
        <option value="">选择插件修订</option>
        {market.data.map((item) => <option key={item.plugin_id} value={item.plugin_id}>
          {item.name} · {item.manifest.version}</option>)}
      </select></label>
      {report.isFetching && <StatusPanel state="loading" />}
      {report.isError && <ErrorPanel error={report.error} />}
      {selected && report.data && <>
        <div className="gov-inline-list">{report.data.issues.map((issue) =>
          <div className="gov-rule-row" key={issue.issue_id}><div><strong>{issue.rule_code}</strong>
            <div className="caption"><code>{issue.target_path}</code> · {issue.detail}</div></div>
            <Pill status={issue.severity} /></div>)}</div>
        <div className="form-actions">
          <button className="button" type="button" disabled={write.pending || selected.status !== "Draft"}
            onClick={() => void write.run((signal) => props.api.writeVersioned(
              `${base}/packages/${key}/scan`, {}, crypto.randomUUID(), selected.version, isReport, signal))}>
            执行安全扫描</button>
          <button className="button primary" type="button" disabled={write.pending ||
            selected.status !== "ReviewPending" || props.workbench !== "governance"}
            onClick={() => void write.run((signal) => props.api.writeVersioned(
              `${base}/packages/${key}/approve`, {}, crypto.randomUUID(), selected.version, packageView, signal))}>
            {selected.status === "Published" ? "已签核上架私有注册中心" : "独立安全签核上架"}</button>
        </div>
      </>}
      {!creating && write.feedback}
      {creating && <Dialog title="创建签名包" close={() => create(false)}>
        <form onSubmit={(event) => {
          event.preventDefault();
          const entries = new FormData(event.currentTarget);
          let manifest: unknown;
          try {
            manifest = JSON.parse(String(entries.get("manifest")));
          } catch {
            setManifestError(true);
            return;
          }
          setManifestError(false);
          const positions = entries.get("positions");
          void write.run(async (signal) => {
            const result = await props.api.write(`${base}/packages`, {
              asset_revision_id: entries.get("asset"), name: entries.get("name"), category: "OrgPrivate",
              visibility_scope: visibility, manifest,
              position_ids: typeof positions === "string" ? positions.trim().split(/\s+/) : [],
            }, crypto.randomUUID(), packageView, signal);
            setKey(result.plugin_id);
          }, () => create(false));
        }}>
          <div className="form-grid one-column">
            <label className="field"><span>插件名称</span><input name="name" required maxLength={200} /></label>
            <label className="field"><span>已发布 Skill 修订 ID</span><input name="asset" required /></label>
            <label className="field"><span>可见范围</span><select value={visibility}
              onChange={(event) => setVisibility(event.target.value)}>
              <option value="ORG_ONLY">当前组织</option><option value="ROLE_SCOPED">指定岗位</option>
            </select></label>
            {visibility === "ROLE_SCOPED" && <label className="field"><span>岗位 ID（空格分隔）</span>
              <input name="positions" required /></label>}
            <label className="field"><span>PluginManifest（JSON）</span>
              <textarea name="manifest" required rows={8} /></label>
          </div>
          {manifestError && <p className="gov-callout-error" role="alert">请输入有效的 JSON 清单。</p>}
          {write.feedback}
          <div className="form-actions"><button className="button primary" disabled={write.pending}>签名并保存</button></div>
        </form>
      </Dialog>}
    </section>
    <aside className="panel panel-pad"><div className="panel-head"><h2>RFC8785 清单摘要与签名</h2></div>
      {selected && <pre className="gov-code-pre">{JSON.stringify({ ...selected.manifest,
        signature: selected.signature }, null, 2)}</pre>}
    </aside>
  </div>;
}

type InstallationAction = "install" | "GLOBAL" | "ORGANIZATION" | PluginInstallation;

export function InstallationsPage(props: ScreenProps) {
  const directory = usePluginQuery(props, "installations", isDirectory);
  const market = usePluginQuery(props, "market", packages);
  const [action, setAction] = useState<InstallationAction | null>(null);
  const [reason, setReason] = useState("");
  const [confirmed, confirm] = useState(false);
  const [openedOrgId, setOpenedOrgId] = useState<string | null>(null);
  const [impactNonce, setImpactNonce] = useState(0);
  const write = useWrite(props);

  useEffect(() => {
    setAction(null);
    setReason("");
    confirm(false);
    setOpenedOrgId(null);
  }, [props.context.organization_id, props.context.request_epoch]);

  const impact = useQuery({
    enabled: action === "ORGANIZATION",
    queryKey: resourceKey(props.context, "plugin-disable-impact", impactNonce),
    queryFn: ({ signal }) => props.api.read(`${base}/emergency-disable/impact`, isOrganizationImpact, signal),
  });

  if (directory.isPending || market.isPending) return <StatusPanel state="loading" />;
  if (directory.isError) return <ErrorPanel error={directory.error} />;
  if (market.isError) return <ErrorPanel error={market.error} />;
  const { receipt, circuit_version, installations: installed } = directory.data;
  const writable = props.workbench === "governance" && receipt === null;
  const orgDisableAllowed = props.workbench === "governance" && receipt === null;
  const globalDisableAllowed = props.workbench === "governance" && receipt?.scope !== "GLOBAL";
  const disabling = action === "GLOBAL" || action === "ORGANIZATION";

  function open(next: InstallationAction) {
    setReason("");
    confirm(false);
    setOpenedOrgId(props.context.organization_id);
    if (next === "ORGANIZATION") setImpactNonce((value) => value + 1);
    setAction(next);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!action) return;
    if (action === "GLOBAL" && !globalDisableAllowed) return;
    if (action === "ORGANIZATION" && (!orgDisableAllowed || openedOrgId !== props.context.organization_id)) return;
    if ((action === "install" || typeof action === "object") && !writable) return;
    const data = new FormData(event.currentTarget);
    const key = crypto.randomUUID();
    const done = () => {
      setAction(null);
      setReason("");
      confirm(false);
      setOpenedOrgId(null);
    };
    if (action === "GLOBAL" || action === "ORGANIZATION") {
      if (!confirmed || !reason.trim()) return;
      const version = action === "ORGANIZATION"
        ? (impact.data?.circuit_version ?? circuit_version)
        : circuit_version;
      void write.run((signal) => props.api.writeVersioned(`${base}/emergency-disable`, {
        expected_version: version, scope: action, reason: reason.trim(),
      }, key, version, isReceipt, signal), done);
    } else if (action === "install") {
      void write.run((signal) => props.api.write(`${base}/installations`, {
        plugin_id: data.get("plugin"), target_organization_id: props.context.organization_id,
        canary_pct: Number(data.get("canary")),
      }, key, installation, signal), done);
    } else {
      void write.run((signal) => props.api.patchVersioned(`${base}/installations/${action.installation_id}/canary`,
        { canary_pct: Number(data.get("canary")) }, key, action.version, installation, signal), done);
    }
  }

  const dialogTitle = action === "GLOBAL"
    ? "确认全域紧急停用"
    : action === "ORGANIZATION"
      ? "确认停用本组织全部插件调用"
      : action === "install"
        ? "按组织安装插件"
        : "调整灰度";

  return <div className="panel">
    <div className="panel-head panel-pad"><h2>插件安装灰度与全域紧急熔断控制台</h2>
      <div className="actions"><button className="button" type="button" disabled={!writable}
        onClick={() => open("install")}>按组织安装插件</button>
      <button className="button danger" type="button" disabled={!orgDisableAllowed}
        onClick={() => open("ORGANIZATION")}>停用本组织全部插件调用</button>
      <button className="button danger" type="button" disabled={!globalDisableAllowed}
        onClick={() => open("GLOBAL")}>全域紧急停用</button></div>
    </div>
    {receipt && <p className="panel-pad gov-callout-warn">
      {receipt.scope === "GLOBAL" ? "已全域停用" : "已停用当前组织"} · 范围：{receipt.scope} · <span title={receipt.actor_id}>操作人 #{receipt.actor_id.slice(0, 8)}</span> ·
      <time dateTime={receipt.disabled_at}>{new Date(receipt.disabled_at).toLocaleString("zh-CN")}</time><br />
      停用原因：{receipt.reason}<br />审计编号：<span title={receipt.audit_event_id}>AUD-{receipt.audit_event_id.slice(0, 8)}</span>
    </p>}
    <div className="table-wrap"><table><thead><tr>{["安装号", "插件包", "目标组织", "安装版本", "灰度比例",
      "回滚指针", "运行状态", "操作"].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
      <tbody>{installed.map((item) => {
        const pluginName = market.data?.find((pkg) => pkg.plugin_id === item.plugin_id)?.name
          ?? `插件 #${item.plugin_id.slice(0, 8)}`;
        const orgLabel = organizationName(props.context, item.organization_id);
        return <tr key={item.installation_id}>
          <td title={item.installation_id}>INST-{item.installation_id.slice(0, 8)}</td>
          <td title={item.plugin_id}>{pluginName}</td>
          <td>{orgLabel}</td>
          <td>{item.plugin_version} (rev {item.version})</td><td>{item.canary_pct}%</td>
          <td>{item.rollback_version ?? "—"}</td><td><Pill status={item.state} /></td>
          <td>{item.state === "DriftBlocked" ? <Link className="text-button"
            to={`/T18?installation_id=${encodeURIComponent(item.installation_id)}`}>查看阻断</Link> :
            item.state === "Active" && <div className="actions">
              <button className="button" type="button" disabled={!writable} onClick={() => open(item)}>调整灰度</button>
              {item.rollback_version && <button className="button" type="button" disabled={!writable || write.pending}
                onClick={() => void write.run(signal => props.api.writeVersioned(
                  `${base}/installations/${item.installation_id}/rollback`,
                  {}, crypto.randomUUID(), item.version, installation, signal,
                ))}>回滚至 {item.rollback_version}</button>}
            </div>}</td>
        </tr>;
      })}</tbody></table></div>
    {installed.length === 0 && <p className="panel-pad muted">当前组织没有插件安装。</p>}
    {!action && write.feedback}
    {action && <Dialog title={dialogTitle}
      close={() => setAction(null)}><form onSubmit={submit} onKeyDown={(event) => {
        if (event.key === "Enter" && event.nativeEvent.isComposing) event.preventDefault();
      }}>
        {action === "ORGANIZATION" ? <>
          <dl className="facts">
            <div><dt>当前组织</dt><dd>{impact.data?.organization_name ?? organizationName(props.context)}</dd></div>
            <div><dt>受影响启用安装数量</dt><dd>{impact.isPending
              ? "正在统计…"
              : impact.isError
                ? "影响数量暂不可用"
                : `${impact.data.active_installation_count} 个`}</dd></div>
            <div><dt>计数时间</dt><dd>{impact.isPending
              ? "正在获取…"
              : impact.isError
                ? "暂不可用"
                : new Date(impact.data.counted_at).toLocaleString("zh-CN")}</dd></div>
          </dl>
          {impact.isError && <p className="gov-callout-warn" role="status">
            影响数量暂不可用，获准管理员仍可继续执行组织级紧急停用。</p>}
          <p className="gov-callout-warn">确认后，本组织不能发起新的插件调用。</p>
          <label className="field"><span>停用原因</span><textarea required value={reason}
            onChange={(event) => setReason(event.target.value)} maxLength={2000} /></label>
          <label><input type="checkbox" checked={confirmed} onChange={(e) => confirm(e.target.checked)} />确认影响范围</label>
        </> : action === "GLOBAL" ? <>
          <p className="gov-callout-warn">当前环境全部组织的新插件调用将被阻断。</p>
          <label className="field"><span>停用原因</span><textarea required value={reason}
            onChange={(event) => setReason(event.target.value)} maxLength={2000} /></label>
          <label><input type="checkbox" checked={confirmed} onChange={(e) => confirm(e.target.checked)} />确认影响范围</label>
        </> : <>
          {action === "install" && <label className="field"><span>插件包</span>
            <select name="plugin" required defaultValue={props.params.get("record") ?? ""}>
              <option value="">选择已上架插件</option>
              {market.data.filter(({ status }) => status === "Published").map((item) =>
                <option key={item.plugin_id} value={item.plugin_id}>{item.name}</option>)}
            </select></label>}
          <label className="field"><span>灰度比例</span><input required name="canary" type="number"
            min={action === "install" ? 5 : 0} max={100} defaultValue={typeof action === "object" ? action.canary_pct : 100} /></label>
        </>}
        <div className="form-actions"><button className={`button ${disabling ? "danger" : "primary"}`}
          disabled={write.pending || (disabling && (!confirmed || !reason.trim())) || (action === "ORGANIZATION" && openedOrgId !== props.context.organization_id)}>确认{disabling ? "停用" : "保存"}</button></div>
        {write.feedback}
      </form></Dialog>}
  </div>;
}

function RouteSyncBind({ targetRef }: { targetRef: MutableRefObject<(to: string) => void> }) {
  const navigate = useNavigate();
  useEffect(() => {
    targetRef.current = (to) => navigate(to, { replace: true });
  }, [navigate, targetRef]);
  return null;
}

function useRouteSync(screenId: string) {
  const inRouter = useInRouterContext();
  const navigateRef = useRef<(to: string) => void>((to) => {
    window.history.replaceState(null, "", `#${to}`);
  });
  const sync = useCallback((next: URLSearchParams) => {
    const search = next.toString();
    navigateRef.current(`/${screenId}${search ? `?${search}` : ""}`);
  }, [screenId]);
  const binding = inRouter ? <RouteSyncBind targetRef={navigateRef} /> : null;
  return { sync, binding };
}

export function DriftPage(props: ScreenProps) {
  const installationId = props.params.get("installation_id")?.trim() || null;
  const recordParam = props.params.get("record")?.trim() || null;
  const driftPath = installationId
    ? `mcp-drifts?installation_id=${encodeURIComponent(installationId)}`
    : "mcp-drifts";
  const queue = useQuery({
    queryKey: resourceKey(props.context, "plugin-mcp-drifts", installationId),
    queryFn: async ({ signal }) => checked(driftRecords,
      await (await props.api.response(`${base}/${driftPath}`, signal)).json()),
  });
  const directory = usePluginQuery(props, "installations", isDirectory);
  const [selectedId, setSelectedId] = useState<string | null>(recordParam);
  const [reviewing, review] = useState<"REVOKE_SERVICE" | "APPROVE_BASELINE" | null>(null);
  const write = useWrite(props);
  const routeSync = useRouteSync("T18");
  const paramsKey = props.params.toString();

  useEffect(() => {
    setSelectedId(recordParam);
    review(null);
  }, [recordParam, installationId, props.context.organization_id, props.context.request_epoch]);

  const candidates = queue.data
    ? (installationId
      ? queue.data.filter((item) => item.installation_id === installationId)
      : queue.data)
    : [];
  const effectiveId = selectedId ?? recordParam;

  useEffect(() => {
    if (!queue.data || !installationId || effectiveId !== null) return;
    const [only] = candidates;
    if (candidates.length === 1 && only) {
      setSelectedId(only.drift_id);
      const next = new URLSearchParams(paramsKey);
      next.set("record", only.drift_id);
      routeSync.sync(next);
    }
  }, [queue.data, installationId, effectiveId, candidates, paramsKey, routeSync]);

  if (queue.isPending || directory.isPending) return <>{routeSync.binding}<StatusPanel state="loading" /></>;
  if (queue.isError) return <>{routeSync.binding}<ErrorPanel error={queue.error} /></>;
  if (directory.isError) return <>{routeSync.binding}<ErrorPanel error={directory.error} /></>;

  function selectDrift(driftId: string) {
    setSelectedId(driftId);
    review(null);
    const next = new URLSearchParams(paramsKey);
    next.set("record", driftId);
    routeSync.sync(next);
  }

  if (installationId && candidates.length === 0) {
    return <section className="panel panel-pad">{routeSync.binding}
      <h2>当前阻断记录不可处理</h2>
      <p className="muted">指定安装记录（{installationId}）没有可处理的 MCP 能力变更记录，或当前权限不可访问。</p>
    </section>;
  }

  if (!installationId && !effectiveId && candidates.length === 0) {
    return <section className="panel panel-pad">{routeSync.binding}<p>当前范围没有 MCP 能力变更记录。</p></section>;
  }

  if (installationId && effectiveId === null && candidates.length > 1) {
    return <section className="panel panel-pad">{routeSync.binding}
      <div className="panel-head"><h2>选择待重审的 MCP 阻断记录</h2>
        <span className="pill blue">{candidates.length} 条记录</span></div>
      <p className="muted">安装记录 <code>{installationId}</code> 存在多条能力变更记录，请先选择一条后再进行签核或吊销。</p>
      <div className="table-wrap section-space"><table>
        <thead><tr><th>MCP 服务</th><th>变更类型</th><th>发现时间</th><th>状态</th><th>阻断记录</th><th>操作</th></tr></thead>
        <tbody>{candidates.map((item) => <tr key={item.drift_id}>
          <td>{item.mcp_service_name}</td>
          <td>{item.drift_kind}</td>
          <td>{new Date(item.detected_at).toLocaleString("zh-CN")}</td>
          <td><Pill status={item.status} /></td>
          <td><code>{item.drift_id}</code></td>
          <td><button className="button" type="button" onClick={() => selectDrift(item.drift_id)}>选择记录</button></td>
        </tr>)}</tbody>
      </table></div>
    </section>;
  }

  const active = effectiveId !== null
    ? candidates.find((item) => item.drift_id === effectiveId) ?? null
    : (candidates[0] ?? null);

  if (!active) {
    return <section className="panel panel-pad">{routeSync.binding}
      <h2>当前阻断记录不可处理</h2>
      <p className="muted">指定阻断记录不存在、与所选安装记录不匹配或当前权限已被撤销，不提供其他记录的操作入口。</p>
    </section>;
  }

  const installed = directory.data.installations.find((item) => item.installation_id === active.installation_id);
  const allowed = installed && active.status === "DriftBlocked" && props.workbench === "governance";
  const enabledInstallation = allowed ? installed : null;
  return <section className="panel panel-pad">{routeSync.binding}
    <div className="panel-head"><h2>MCP 能力漂移比对与重审</h2><Pill status={active.status} /></div>
    {candidates.length > 1 && <label className="field"><span>漂移记录</span><select value={active.drift_id}
      onChange={(e) => selectDrift(e.target.value)}>
      {candidates.map((item) => <option key={item.drift_id} value={item.drift_id}>
        {item.mcp_service_name} · {item.drift_kind} · {item.drift_id}</option>)}
    </select></label>}
    <dl className="facts"><div><dt>MCP 服务</dt><dd>{active.mcp_service_name}</dd></div>
      <div><dt>安装编号</dt><dd>{active.installation_id}</dd></div>
      <div><dt>阻断记录</dt><dd>{active.drift_id}</dd></div>
      <div><dt>漂移类型与发现时间</dt><dd>{active.drift_kind} · {active.detected_at}</dd></div></dl>
    <div className="gov-diff-grid section-space">
      <div className="gov-diff-box"><strong>已审核基线快照</strong><div className="gov-diff-row">{active.baseline_digest}</div></div>
      <div className="gov-diff-box"><strong>远端发现快照</strong><div className="gov-diff-row gov-diff-del">{active.remote_digest}</div></div>
    </div>
    <section className="section-space"><h3>字段级差异详情</h3>{active.diffs.map((diff, index) =>
      <div className={`gov-diff-row gov-diff-${diff.change_type}`} key={`${diff.path}-${index}`}>
        {diff.path} · {diff.detail}</div>)}</section>
    <div className="form-actions">
      <button className="button primary" type="button" disabled={!enabledInstallation}
        onClick={() => review("APPROVE_BASELINE")}>签核当前发现并恢复</button>
      <button className="button danger" type="button" disabled={!enabledInstallation}
        onClick={() => review("REVOKE_SERVICE")}>维持阻断并吊销</button>
    </div>
    {reviewing && enabledInstallation && <Dialog title={reviewing === "REVOKE_SERVICE" ? "确认吊销" : "确认新基线"}
      close={() => review(null)}>
      <dl className="facts">
        <div><dt>MCP 服务</dt><dd>{active.mcp_service_name}</dd></div>
        <div><dt>安装记录</dt><dd>{active.installation_id}</dd></div>
        <div><dt>阻断记录</dt><dd>{active.drift_id}</dd></div>
        <div><dt>操作结果</dt><dd>{reviewing === "REVOKE_SERVICE"
          ? "维持阻断并吊销该 MCP 服务，对应安装状态将变为 EmergencyDisabled。"
          : "签核当前远端发现为新基线，并将对应安装恢复为 Active。"}</dd></div>
      </dl>
      <form className="section-space" onSubmit={(event) => {
        event.preventDefault();
        const reason = String(new FormData(event.currentTarget).get("reason")).trim();
        if (!reason) return;
        const version = enabledInstallation.version;
        void write.run((signal) => props.api.writeVersioned(`${base}/mcp-drifts/${active.drift_id}/decision`,
          { decision: reviewing, reason, expected_version: version }, crypto.randomUUID(),
          version, driftRecord, signal), () => review(null));
      }}><label className="field"><span>{reviewing === "REVOKE_SERVICE" ? "吊销原因" : "签核依据"}</span>
        <textarea name="reason" required maxLength={2000} /></label>
        <div className="form-actions"><button className={`button ${reviewing === "REVOKE_SERVICE" ? "danger" : "primary"}`}
          disabled={write.pending}>{reviewing === "REVOKE_SERVICE" ? "确认吊销" : "确认签核"}</button></div>
        {write.feedback}
      </form>
    </Dialog>}
  </section>;
}

export function CredentialsPage(props: ScreenProps) {
  const market = usePluginQuery(props, "market", packages);
  const stored = usePluginQuery(props, "credentials", bindings);
  const observations = usePluginQuery(props, "observability", isObservations);
  const [plugin, setPlugin] = useState(props.params.get("record") ?? "");
  const [testedBinding, setTestedBinding] = useState<string | null>(null);
  const write = useWrite(props);
  if (stored.isPending || market.isPending) return <StatusPanel state="loading" />;
  if (stored.isError) return <ErrorPanel error={stored.error} />;
  if (market.isError) return <ErrorPanel error={market.error} />;
  const active = stored.data.find((item) => item.plugin_id === plugin);
  const version = active?.version ?? "1";
  return <><div className="gov-split">
    <section className="panel panel-pad">
      <div className="panel-head"><h2>CredentialBrokerBinding（OAuth 2.1 On-Behalf-Of）</h2>
        <span className="pill green">密钥只写</span></div>
      <label className="field"><span>目标插件</span><select value={plugin} onChange={(e) => {
        setTestedBinding(null);
        setPlugin(e.target.value);
      }}>
        <option value="">选择目标插件</option>{market.data.filter((item) => item.status === "Published")
          .map((item) => <option key={item.plugin_id} value={item.plugin_id}>{item.name}</option>)}</select></label>
      {plugin && props.workbench === "governance" && <form key={plugin} onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const entries = new FormData(form);
        const secret = form.elements.namedItem("secret");
        if (!(secret instanceof HTMLInputElement)) throw new Error("缺少密钥输入框");
        const client_secret = secret.value;
        secret.value = "";
        setTestedBinding(null);
        void write.run((signal) => props.api.putVersioned(`${base}/credentials`, {
          plugin_id: plugin, expected_version: version, client_secret,
          token_endpoint: entries.get("endpoint"), client_id: entries.get("client"),
          delegated_scopes: String(entries.get("scopes")).trim().split(/\s+/),
        }, crypto.randomUUID(), version, binding, signal));
      }}>
        <div className="form-grid one-column">
          <label className="field"><span>IdP Token 端点</span><input name="endpoint" type="url" required defaultValue={active?.token_endpoint} /></label>
          <label className="field"><span>Client ID</span><input name="client" required defaultValue={active?.client_id} /></label>
          <label className="field"><span>委托 Scope（最小权限）</span><input name="scopes" required defaultValue={active?.delegated_scopes.join(" ")} /></label>
          <label className="field"><span>Client Secret（仅写入服务端托管）</span>
            <span className="gov-secret-box"><input name="secret" type="password" required minLength={8}
              autoComplete="new-password" placeholder="输入新密钥" />
              {active && <span className="pill">{active.secret_mask}</span>}</span></label>
        </div>
        <div className="form-actions"><button className="button primary" disabled={write.pending}>保存加密凭据引用</button></div>
        {write.feedback}
      </form>}
    </section>
    <aside className="panel panel-pad"><div className="panel-head"><h2>委托凭据</h2><span className="pill blue">BR42</span></div>
      <p className="muted">凭据保存后显示掩码。委托换票使用员工当前权限与插件已登记的 Scope。</p>
      {active && props.workbench === "governance" && <form className="section-space" onSubmit={event => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        setTestedBinding(null);
        void write.run(signal => props.api.write(
          `${base}/credentials/${plugin}/test`,
          { audience: String(data.get("audience")).trim(), scope: data.get("scope") },
          crypto.randomUUID(), isCredentialTest, signal,
        ), () => setTestedBinding(active.binding_id));
      }}>
        <label className="field"><span>获准的工具端点</span><input name="audience" type="url" required /></label>
        <label className="field"><span>测试委托权限</span><select name="scope">
          {active.delegated_scopes.map(scope => <option key={scope} value={scope}>{scope}</option>)}
        </select></label>
        <button className="button" type="submit" disabled={write.pending}>测试委托连接</button>
        {testedBinding === active.binding_id && <p role="status">已取得委托令牌并读取工具列表</p>}
      </form>}
    </aside>
  </div>
    <section className="panel section-space">
      <div className="panel-head panel-pad"><h2>插件维度运行观测与熔断状态</h2></div>
      {observations.isPending && <StatusPanel state="loading" />}
      {observations.isError && <ErrorPanel error={observations.error} />}
      {observations.data?.length === 0 && <p className="panel-pad">当前范围没有插件安装记录。</p>}
      {!!observations.data?.length && <div className="table-wrap"><table>
        <thead><tr>{["插件编号", "调用总量", "P95 时延", "错误率", "Hook 拦截率", "委托失败", "熔断器"]
          .map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody>{observations.data.map(item => <tr key={item.installation_id}>
          <td>{item.plugin_id}</td><td>{item.calls ?? "未采集"}</td>
          <td>{item.p95_ms === null ? "未采集" : `${item.p95_ms.toFixed(1)} ms`}</td>
          <td>{item.error_rate === null ? "未采集" : `${(item.error_rate * 100).toFixed(1)}%`}</td>
          <td>{item.hook_block_rate === null ? "未采集" : `${(item.hook_block_rate * 100).toFixed(1)}%`}</td>
          <td>{item.delegation_failures ?? "未采集"}</td><td><Pill status={item.state} /></td>
        </tr>)}</tbody>
      </table></div>}
    </section>
  </>;
}
