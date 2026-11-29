import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { resourceKey, sessionForView } from "../../app/context";
import { Link } from "react-router";
import type { ApplicationView, ProjectView } from "@senly/contracts/catalog";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { Facts, Icon, Metrics, PageHead, Panel, Pill } from "../../components/screen";
import { applicationActivity, listRuns, type Activity, type RunView } from "../runtime/api";
import { formatMoment, stateLabel, useLoad } from "../runtime/common";
import { listPublishedApplications, readAgentProject, readAgentProjects, readPublishedApplication, scopeAllows } from "./api";

type Period = "week" | "today";
type Agent = { application: ApplicationView; project: ProjectView; runs: RunView[] };
type DirectoryAgent = {application: ApplicationView; project: ProjectView | undefined};
const emptyActivity: Activity = { total: 0, succeeded: 0, unmetered: 0 };

function detailPath(id: string) {
  return `/A02?${new URLSearchParams({ agent: id })}`;
}

function launchPath(id: string) {
  return `/W02?${new URLSearchParams({ agent: id })}`;
}

function startOfPeriod(now: number, period: Period) {
  const day = 24 * 60 * 60 * 1000;
  const offset = 8 * 60 * 60 * 1000;
  const startOfToday = Math.floor((now + offset) / day) * day - offset;
  return new Date(startOfToday - (period === "week" ? 6 * day : 0)).toISOString();
}

function PeriodSelect({ period, onChange }: { period: Period; onChange: (period: Period) => void }) {
  return (
    <select aria-label="统计周期" value={period} onChange={(event) => onChange(event.target.value === "today" ? "today" : "week")}>
      <option value="week">近 7 天</option>
      <option value="today">今天</option>
    </select>
  );
}

function domain(agent: DirectoryAgent) {
  return agent.project?.definition.business_domain_label ?? (agent.project ? "未登记业务域" : "");
}

function owner(agent: DirectoryAgent) {
  return agent.project && agent.application.owner_id === agent.project.owner_id
    ? agent.project.owner_display_name ?? agent.application.owner_id
    : agent.application.owner_id;
}

function executionRate(runs: RunView[]) {
  if (!runs.length) return "—";
  const succeeded = runs.filter((run) => run.execution_state === "Succeeded").length;
  const rate = (100 * succeeded / runs.length).toLocaleString("zh-CN", {
    maximumFractionDigits: 1,
  });
  return `${rate}%`;
}

function cost(runs: RunView[]) {
  return runs.length && runs.every((run) => run.metering_state === "NotApplicable")
    ? "¥0.00" : "—";
}

async function readAgentRuns(
  api: ScreenProps["api"], context: ScreenProps["context"], application: ApplicationView,
  started: string, signal: AbortSignal,
) {
  const items: RunView[] = [];
  let cursor: string | null = null;
  do {
    const page = await listRuns(api, signal, {
      cursor, limit: 100, application_id: application.application_id, created_after: started,
    });
    if (page.items.some((run) =>
      run.environment_id !== context.environment_id || run.organization_id !== context.organization_id,
    ))
      throw new Error("运行记录与当前组织范围不一致");
    items.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor !== null);
  return items;
}

function checkAgentScope(application: ApplicationView, context: ScreenProps["context"]) {
  if (
    application.environment_id !== context.environment_id ||
    application.organization_id !== context.organization_id ||
    application.status !== "Published" ||
    application.release_pointer?.status !== "ACTIVE" ||
    application.release_pointer.application_id !== application.application_id
  ) throw new Error("生效应用与当前组织范围不一致");
}

function activityCost(activity?: Activity) {
  return activity?.total && activity.unmetered === activity.total ? "¥0.00" : "—";
}

function AgentCard({ agent, activity }: { agent: DirectoryAgent; activity: Activity | undefined }) {
  const { application, project } = agent;
  return (
    <article className="panel product-agent-card">
      <div className="product-card-top">
        <span className="icon-tile"><Icon name="workflow" /></span>
        <div>
          <Link className="product-title-link" to={detailPath(application.application_id)}>{application.name}</Link>
          <span className="caption block">{project && <>{domain(agent)} · {owner(agent)} · </>}修订 {application.revision}</span>
        </div>
        <Pill value="已发布" />
      </div>
      <p className="product-description">{project?.definition.description}</p>
      <div className="product-system-tags">
        <span><Icon name="monitor" />Senly 工作台</span>
        {application.definition.channel_config_refs.length > 0 &&
          <span>{application.definition.channel_config_refs.length} 项渠道配置</span>}
      </div>
      <div className="product-entry"><Icon name="arrow-up" /><span>当前发布修订 {application.revision}</span></div>
      <dl className="product-card-metrics">
        <div><dt>执行次数</dt><dd>{activity?.total.toLocaleString("zh-CN") ?? "—"}</dd></div>
        <div><dt>执行成功率</dt><dd>{activity?.total ? `${(100 * activity.succeeded / activity.total).toLocaleString("zh-CN", {maximumFractionDigits: 1})}%` : "—"}</dd></div>
        <div><dt>已确认费用</dt><dd>{activityCost(activity)}</dd></div>
      </dl>
      <div className="product-card-footer">
        <Link className="text-button" to={detailPath(application.application_id)}>查看管理详情 →</Link>
        <Link className="button" to={launchPath(application.application_id)}>使用智能体</Link>
      </div>
    </article>
  );
}

function AgentDirectory({ api, context, navigation }: ScreenProps) {
  const [period, setPeriod] = useState<Period>("week");
  const [domainFilter, setDomain] = useState("");
  const [search, setSearch] = useState("");
  const [now] = useState(() => Date.now());
  const data = useLoad(async (signal) => {
    const applications = await listPublishedApplications(api, signal);
    applications.forEach(application => checkAgentScope(application, context));
    return applications;
  }, [api, context.request_epoch]);
  const applications = data.status === "ready" ? data.data : [];
  const projectIds = [...new Set(applications.map(item => item.project_id))];
  const projects = useQuery({
    queryKey: resourceKey(context, "agent-projects", projectIds),
    enabled: projectIds.length > 0,
    queryFn: async ({signal}) => {
      const rows = await readAgentProjects(api, context, projectIds, signal);
      const map = new Map(rows.map(project => [project.project_id, project]));
      if (projectIds.some(id => map.get(id)?.environment_id !== context.environment_id ||
          map.get(id)?.organization_id !== context.organization_id))
        throw new Error("发布项目与当前组织范围不一致");
      return map;
    },
  });
  const agents = applications.map(application => ({application, project: projects.data?.get(application.project_id)}));
  const ids = agents.map(agent => agent.application.application_id);
  const started = startOfPeriod(now, period);
  const activity = useQuery({
    queryKey: resourceKey(context, "agent-activity", [ids, started]),
    enabled: ids.length > 0,
    queryFn: ({signal}) => applicationActivity(api, ids, started, signal),
  });
  const domains = [...new Set(agents.map(domain).filter(Boolean))];
  const term = search.trim().toLowerCase();
  const filtered = agents.filter((agent) => {
    if (domainFilter && domain(agent) !== domainFilter) return false;
    return [
      agent.application.name,
      agent.project?.definition.description,
      domain(agent),
      "Senly 工作台",
      ...agent.application.definition.channel_config_refs,
    ].some((value) => value?.toLowerCase().includes(term));
  });
  const totals = filtered.reduce((sum, agent) => {
    const counts = activity.data?.[agent.application.application_id] ?? emptyActivity;
    return {total: sum.total + counts.total, succeeded: sum.succeeded + counts.succeeded, unmetered: sum.unmetered + counts.unmetered};
  }, emptyActivity);
  const reset = () => {
    setSearch("");
    setDomain("");
  };
  return (
    <div className="product-v3">
      <PageHead title="智能体中心" breadcrumb={navigation?.breadcrumb} />
      <p className="product-page-intro">查看业务系统中的智能体、管理接入与效果，也可以在这里直接发起任务。</p>
      {data.status === "loading" && <StatusPanel state="loading" />}
      {data.status === "error" && <ErrorPanel error={data.error} onRead={data.reload} />}
      {data.status === "ready" && <>
        <div className="product-registry-summary">
          <div><strong>{filtered.length}</strong><span>个智能体</span></div>
          <div><strong>{filtered.length ? 1 : 0}</strong><span>个接入系统</span></div>
          <div><strong>{activity.data || !ids.length ? totals.total.toLocaleString("zh-CN") : "—"}</strong><span>次执行</span></div>
          <div><strong>{activityCost(totals)}</strong><span>已确认费用</span></div>
          <div className="product-summary-period">
            <PeriodSelect period={period} onChange={setPeriod} />
            <small>当前授权范围 · {formatMoment(new Date(now).toISOString())}</small>
          </div>
        </div>
        <div className="toolbar">
          <div className="filter-tabs" role="tablist" aria-label="智能体业务域">
            {["", ...domains].map((value) => (
              <button
                className={`tab${value === domainFilter ? " active" : ""}`}
                role="tab"
                aria-selected={value === domainFilter}
                type="button"
                key={value}
                onClick={() => setDomain(value)}
              >
                {value || "全部"}
              </button>
            ))}
          </div>
          <label className="search-field">
            <Icon name="search" />
            <input
              id="product-agent-search"
              type="search"
              aria-label="搜索智能体或业务系统"
              placeholder="搜索智能体、业务系统"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
        </div>
        {activity.isError && <ErrorPanel error={activity.error} onRead={() => void activity.refetch()} />}
        {projects.isError && <ErrorPanel error={projects.error} onRead={() => void projects.refetch()} />}
        <div className="product-agent-grid" id="product-agent-results">
          {filtered.map((agent) => <AgentCard key={agent.application.application_id} agent={agent}
            activity={activity.data && (activity.data[agent.application.application_id] ?? emptyActivity)} />)}
          {!filtered.length && <section className="panel product-no-results"><h2>没有找到匹配的智能体</h2><p>换一个名称，或查看其他业务域。</p><button className="button" type="button" onClick={reset}>清除筛选</button></section>}
        </div>
      </>}
    </div>
  );
}

function RunRows({ agent }: { agent: Agent }) {
  if (!agent.runs.length) return (
    <div className="product-no-results"><h3>当前没有待查看的运行记录</h3><p>发起任务后，运行过程和业务结果会出现在这里。</p><Link className="button primary" to={launchPath(agent.application.application_id)}>使用智能体</Link></div>
  );
  return <div className="table-wrap"><table>
    <thead><tr>{["任务 / Run", "来源", "执行状态", "业务状态", "费用", "操作"].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
    <tbody>{agent.runs.map((run) => <tr key={run.run_id}>
      <td><strong>{agent.application.name}</strong><small className="caption block">{run.run_id} · {formatMoment(run.created_at)}</small></td>
      <td>发布清单 {run.manifest_id}</td>
      <td><Pill value={stateLabel(run.execution_state)} /></td>
      <td>{run.business_state.state ?? "—"}</td>
      <td>{run.metering_state === "NotApplicable" ? "不适用" : "待核对"}</td>
      <td><Link className="text-button" to={`/R05?${new URLSearchParams({ run: run.run_id })}`}>节点详情 →</Link></td>
    </tr>)}</tbody>
  </table></div>;
}

function AgentDetail({ api, context, navigation, params }: ScreenProps) {
  const id = params.get("agent") ?? context.object_id;
  const [period, setPeriod] = useState<Period>("week");
  const [tab, setTab] = useState("概览");
  const [now] = useState(() => Date.now());
  const [channel, setChannel] = useState<string | null>(null);
  const data = useLoad(async (signal) => {
    if (id === null) throw new Error("缺少智能体编号");
    const application = await readPublishedApplication(api, id, signal);
    checkAgentScope(application, context);
    if (application.application_id !== id) throw new Error("生效应用编号不一致");
    const [project, canInspectProject] = await Promise.all([
      readAgentProject(api, application.project_id, signal),
      api.workbenchProfile?.allowed_workbenches.includes("developer") ??
        sessionForView(api, context, signal).then(session => scopeAllows(session, context, id, "application.update_draft")),
    ]);
    return { application, project, canInspectProject };
  }, [api, context.request_epoch, id]);
  const published = data.status === "ready" ? data.data.application : undefined;
  const since = startOfPeriod(now, period);
  const history = useQuery({
    queryKey: resourceKey(context, "published-agent-history", [id, since]),
    enabled: !!published,
    queryFn: ({ signal }) => readAgentRuns(api, context, published!, since, signal),
  });
  if (data.status !== "ready") return <div className="product-v3">
    <PageHead title="智能体详情" backHref="#A01" breadcrumb={navigation?.breadcrumb} />
    {data.status === "loading" ? <StatusPanel state="loading" /> : <ErrorPanel error={data.error} onRead={data.reload} />}
  </div>;
  const agent = data.data;
  const { application, project } = agent;
  const runs = history.data;
  const records = history.error ? <ErrorPanel error={history.error} onRead={history.refetch} /> :
    runs ? <RunRows agent={{application, project, runs}} /> : <StatusPanel state="loading">正在读取运行记录</StatusPanel>;
  const skill = application.definition.dependency_bindings?.skill;
  const projectParams = new URLSearchParams({project: project.project_id, application: application.application_id});
  const launch = launchPath(application.application_id);
  const action = <Link className="button primary" to={launch}>使用智能体</Link>;
  const entries = <div className="product-integration-list">
    <div className="product-integration-row"><span className="icon-tile"><Icon name="monitor" /></span><div><strong>Senly 工作台</strong><p>使用当前发布版本发起任务</p></div><Pill value="已发布" /><Link className="button" to={launch}>查看入口</Link></div>
    {application.definition.channel_config_refs.map((ref) => <div className="product-integration-row" key={ref}><span className="icon-tile"><Icon name="monitor" /></span><div><strong>业务系统渠道</strong><p>{ref}</p></div><Pill value="已登记" /><button className="button" type="button" onClick={() => setChannel(ref)}>查看入口</button></div>)}
  </div>;
  const facts = <Facts fields={[
    { name: "业务负责人", value: owner(agent) }, { name: "当前版本", value: `修订 ${application.revision}` },
    { name: "业务域", value: domain(agent) }, { name: "最近变更", value: formatMoment(application.updated_at) },
    { name: "状态", value: "已发布" },
    { name: "开发项目", value: project.name },
  ]} />;
  return <div className="product-v3">
    <PageHead title={application.name} breadcrumb={navigation?.breadcrumb} backHref="#A01" actions={<><Link className="button" to="/A01">返回智能体中心</Link>{action}</>} />
    <p className="product-page-intro">{project.definition.description}</p>
    <div className="product-agent-meta"><Pill value="已发布" /><span>{domain(agent)}</span><span>{owner(agent)}</span><span>修订 {application.revision}</span><span>Senly 工作台</span></div>
    <div className="product-period-row"><span>业务运行与采用</span><PeriodSelect period={period} onChange={setPeriod} /></div>
    <Metrics items={[{ label: "执行次数", value: runs?.length.toLocaleString("zh-CN") ?? "—" }, { label: "执行成功率", value: runs ? executionRate(runs) : "—" }, { label: "结果采用率", value: "—" }, { label: "已确认费用", value: runs ? cost(runs) : "—" }]} />
    <nav className="section-nav product-tabs" aria-label="智能体功能">
      {["概览", "运行记录", "系统接入"].map((name) => <button className={`section-link${name === tab ? " selected" : ""}`} aria-current={name === tab ? "page" : undefined} key={name} type="button" onClick={() => setTab(name)}>{name}</button>)}
    </nav>
    {tab === "概览" && <div className="product-detail-columns">
      <section><Panel title="业务系统中的使用入口">{entries}</Panel><Panel title="最近运行" action={<button className="text-button" type="button" onClick={() => setTab("运行记录")}>查看全部运行 →</button>}>{records}</Panel></section>
      <aside><Panel title="在中台使用"><p className="product-description">{project.definition.description}</p><Link className="button primary" to={launch}>开始处理</Link><div className="product-related-link"><button className="text-button" type="button" onClick={() => setTab("运行记录")}>打开相关业务记录 →</button></div></Panel>
        <Panel title="使用的 Skills">{skill ? <div className="product-skill-bindings"><code>{skill.resource_id} · {skill.version}</code></div> : <p className="caption">当前发布版本未登记 Skill</p>}</Panel><Panel title="责任与版本">{facts}</Panel></aside>
    </div>}
    {tab === "运行记录" && <Panel title="运行记录">{records}</Panel>}
    {tab === "系统接入" && <div className="product-detail-columns"><Panel title="系统接入">{entries}</Panel>
      <Panel title="版本与发布">{facts}
        {agent.canInspectProject && <div className="form-actions">
          <Link className="button" to={`/D02?${projectParams}`}>打开开发项目</Link>
          {application.definition.workflow_revision_ref && <Link className="button" to={`/F02?${projectParams}`}>打开工作流资产</Link>}
        </div>}
      </Panel></div>}
    {channel !== null && <dialog open className="product-v3-dialog" aria-label="系统入口" onCancel={() => setChannel(null)}><Panel title="系统入口"><Facts fields={[{ name: "应用", value: application.name }, { name: "渠道配置", value: channel }, { name: "当前版本", value: application.revision }]} /><button className="button" type="button" onClick={() => setChannel(null)}>关闭</button></Panel></dialog>}
  </div>;
}

export default function PublishedAgentsPage(props: ScreenProps) {
  return props.context.screen_id === "A01"
    ? <AgentDirectory {...props} />
    : <AgentDetail key={props.params.get("agent")} {...props} />;
}
