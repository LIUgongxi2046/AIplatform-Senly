import { useMemo, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import type { RunState } from "@senly/contracts";
import type {
  TechnicalRunKind,
  TechnicalRunSummary,
} from "@senly/contracts/runtime";
import type { ScreenProps } from "../../app/SenlyApplication";
import { routeHref } from "../../app/routes";
import { PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { loadProjectDirectory } from "../catalog/api";
import { projectStage } from "../catalog/project-directory";
import { listTechnicalRuns } from "./api";
import { formatMoment, useLoad } from "./common";

const sourceNames: Record<TechnicalRunKind, string> = {
  debug: "项目调试",
  service: "线上运行",
};

const executionStates: Record<RunState, string> = {
  Created: "排队中",
  Running: "运行中",
  WaitingHuman: "待人工复核",
  WaitingDevice: "等待设备",
  Unknown: "结果待核查",
  Succeeded: "已完成",
  Failed: "失败",
  Rejected: "已拒绝",
  Expired: "已到期",
  Cancelled: "已取消",
};

const metrics: readonly {
  label: string;
  value: keyof TechnicalRunSummary;
  detail: string;
  filter?: readonly [string, string];
}[] = [
  { label: "全部运行", value: "total", detail: "当前项目范围" },
  {
    label: "项目调试",
    value: "debug",
    detail: "草稿、断点和接口检查",
    filter: ["kind", "debug"],
  },
  {
    label: "线上运行",
    value: "service",
    detail: "已发布服务的原始记录",
    filter: ["kind", "service"],
  },
  {
    label: "执行失败",
    value: "failed",
    detail: "按执行状态统计",
    filter: ["status", "Failed"],
  },
];

type Directory = Awaited<ReturnType<typeof loadProjectDirectory>>;

function count(value: string) {
  return BigInt(value).toLocaleString("zh-CN");
}

function displayNames(directory: Directory) {
  const names = new Map<string, string>([
    [directory.principal.principal_id, directory.principal.display_name],
  ]);
  for (const project of directory.projects) {
    names.set(project.project_id, project.name);
    if (project.owner_display_name)
      names.set(project.owner_id, project.owner_display_name);
    if (project.creator_display_name)
      names.set(project.created_by, project.creator_display_name);
  }
  for (const application of directory.applications ?? [])
    names.set(application.application_id, application.name);
  return names;
}

function TechnicalDirectory({
  api,
  context,
  params,
  directory,
}: Pick<ScreenProps, "api" | "context" | "params"> & { directory: Directory }) {
  const navigate = useNavigate();
  const requestedProject = params.get("project");
  const activeProject = requestedProject === "all" ? null : requestedProject;
  const requestedKind = params.get("kind");
  const kind =
    requestedKind === "debug" || requestedKind === "service"
      ? requestedKind
      : null;
  const requestedStatus = params.get("status");
  const state = (Object.keys(executionStates) as RunState[]).find(
    (value) =>
      value === requestedStatus || executionStates[value] === requestedStatus,
  );
  const search = params.get("q")?.trim() ?? "";
  const cursor = params.get("cursor");
  const projects = directory.projects;
  const selected = projects.find(
    (project) => project.project_id === activeProject,
  );
  const names = useMemo(() => displayNames(directory), [directory]);
  const results = useLoad(
    async (signal) => {
      if (activeProject !== null && selected === undefined)
        throw new Error("当前工作范围没有对应项目");
      if (requestedKind && requestedKind !== "all" && kind === null)
        throw new Error("运行来源不在支持范围内");
      if (requestedStatus && requestedStatus !== "all" && state === undefined)
        throw new Error("运行状态不在支持范围内");
      const folded = search.toLocaleLowerCase();
      const search_ref = folded
        ? [...names]
            .filter(([, name]) => name.toLocaleLowerCase().includes(folded))
            .map(([id]) => id)
        : [];
      const page = await listTechnicalRuns(api, signal, {
        project_id: activeProject,
        kind,
        execution_state: state ?? null,
        search,
        search_ref,
        cursor,
      });
      if (
        page.items.some(
          (item) =>
            item.environment_id !== context.environment_id ||
            item.organization_id !== context.organization_id ||
            (activeProject !== null && item.project_id !== activeProject) ||
            (kind !== null && item.kind !== kind) ||
            (state !== undefined && item.execution_state !== state),
        )
      )
        throw new Error("技术运行记录与当前查询范围不一致");
      return page;
    },
    [
      api,
      context.request_epoch,
      names,
      activeProject,
      selected,
      requestedKind,
      kind,
      requestedStatus,
      state,
      search,
      cursor,
    ],
  );
  const base = new URLSearchParams();
  if (activeProject) base.set("project", activeProject);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const filters = new URLSearchParams();
    for (const field of ["q", "project", "kind", "status"]) {
      const value = data.get(field);
      if (typeof value === "string" && value.trim())
        filters.set(field, value.trim());
    }
    navigate(routeHref("R01", filters));
  };
  const ready = results.status === "ready" ? results.data : null;
  const origin = `#${routeHref("R01", params)}`;
  const firstPage = new URLSearchParams(params);
  firstPage.delete("cursor");
  const nextPage = new URLSearchParams(firstPage);
  if (ready?.next_cursor) nextPage.set("cursor", ready.next_cursor);

  return (
    <>
      {selected && (
        <section
          className="dev7-context"
          data-dev7-project={selected.project_id}
        >
          <div>
            <span className="eyebrow">运行范围</span>
            <strong>{selected.name}</strong>
            <small>
              {selected.project_id} ·{" "}
              {selected.definition.development_team ?? "未登记团队"} · 草稿 r
              {selected.revision}
            </small>
          </div>
          <div>
            <Pill value={projectStage(selected)} />
            <label>
              <span className="sr-only">切换项目</span>
              <select
                aria-label="切换项目"
                value={selected.project_id}
                onChange={(event) => {
                  const target = new URLSearchParams(params);
                  target.set("project", event.currentTarget.value);
                  target.delete("cursor");
                  navigate(routeHref("R01", target));
                }}
              >
                {projects.map((project) => (
                  <option key={project.project_id} value={project.project_id}>
                    {project.name}
                  </option>
                ))}
              </select>
            </label>
            <Link to="/D01" className="text-button">
              全部项目
            </Link>
          </div>
        </section>
      )}
      <p className="dev7-intro">
        按 Run
        查看输入、执行节点、异常和输出。开发调试保留项目草稿快照。线上运行保留发布版本、原始
        Span 和调用回执。
      </p>
      <div className="metric-grid">
        {metrics.map(({ label, value, detail, filter }) => {
          const target = new URLSearchParams(base);
          if (filter) target.set(...filter);
          return (
            <Link
              key={value}
              className="metric dev7-metric"
              to={routeHref("R01", target)}
            >
              <div className="metric-label">
                {label}
                <span aria-hidden="true">↗</span>
              </div>
              <div className="metric-number">
                {ready ? count(ready.summary[value]) : "—"}
              </div>
              <small>{detail}</small>
            </Link>
          );
        })}
      </div>
      <form
        key={firstPage.toString()}
        className="dev7-filter"
        onSubmit={submit}
      >
        <label className="field">
          搜索运行
          <input
            type="search"
            name="q"
            defaultValue={search}
            maxLength={200}
            placeholder="Run编号、项目、业务对象或负责人"
          />
        </label>
        <label className="field">
          项目
          <select
            aria-label="项目"
            name="project"
            defaultValue={activeProject ?? ""}
          >
            <option value="">全部项目</option>
            {projects.map((project) => (
              <option key={project.project_id} value={project.project_id}>
                {project.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          运行来源
          <select aria-label="运行来源" name="kind" defaultValue={kind ?? ""}>
            <option value="">全部来源</option>
            <option value="debug">项目调试</option>
            <option value="service">线上运行</option>
          </select>
        </label>
        <label className="field">
          执行状态
          <select
            aria-label="执行状态"
            name="status"
            defaultValue={state ?? ""}
          >
            <option value="">全部状态</option>
            {Object.entries(executionStates).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className="button">
          查询
        </button>
        <Link className="text-button" to={routeHref("R01", base)}>
          重置
        </Link>
      </form>
      <Panel
        title={
          ready
            ? `技术运行列表 · ${count(ready.total_count)} 条`
            : "技术运行列表"
        }
      >
        {results.status === "loading" && <StatusPanel state="loading" />}
        {results.status === "error" && <ErrorPanel error={results.error} />}
        {ready && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {[
                    "Run / 任务",
                    "项目与来源",
                    "环境 / 版本",
                    "发起时间",
                    "耗时",
                    "执行状态",
                    "操作",
                  ].map((label) => (
                    <th key={label} scope="col">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ready.items.map((item) => {
                  const record = new URLSearchParams({
                    [item.kind === "debug" ? "devrun" : "run"]: item.run_id,
                    return: origin,
                  });
                  if (item.project_id) record.set("project", item.project_id);
                  const href = routeHref("R09", record);
                  return (
                    <tr key={item.run_id}>
                      <td>
                        <Link to={href} className="text-button">
                          {item.run_id}
                        </Link>
                        <small>{item.purpose}</small>
                      </td>
                      <td>
                        {names.get(item.project_id ?? item.application_id) ??
                          item.project_id ??
                          item.application_id}
                        <small>
                          {sourceNames[item.kind]} ·{" "}
                          {names.get(item.initiator_id) ?? item.initiator_id}
                        </small>
                      </td>
                      <td>
                        {item.environment_id}
                        <small>
                          {item.kind === "debug" && item.application_revision
                            ? `草稿 r${item.application_revision}`
                            : `发布 ${item.manifest_id}`}
                        </small>
                      </td>
                      <td>{formatMoment(item.created_at)}</td>
                      <td>
                        {item.elapsed_ms === null
                          ? "—"
                          : `${count(item.elapsed_ms)} ms`}
                      </td>
                      <td>
                        <Pill value={executionStates[item.execution_state]} />
                      </td>
                      <td>
                        <Link to={href} className="text-button">
                          查看运行
                        </Link>
                      </td>
                    </tr>
                  );
                })}
                {ready.items.length === 0 && (
                  <tr>
                    <td colSpan={7}>
                      <div className="empty">
                        <h3>当前范围没有记录</h3>
                        <p>调整筛选条件后查看。</p>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
        {ready && (cursor || ready.next_cursor) && (
          <nav className="form-actions" aria-label="技术运行分页">
            {cursor && (
              <Link className="button" to={routeHref("R01", firstPage)}>
                首页
              </Link>
            )}
            {ready.next_cursor && (
              <Link className="button" to={routeHref("R01", nextPage)}>
                下一页
              </Link>
            )}
          </nav>
        )}
      </Panel>
    </>
  );
}

export default function TechnicalRunListPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const directory = useLoad(
    (signal) => loadProjectDirectory(api, context, signal),
    [api, context.request_epoch],
  );
  return (
    <div className="dev7">
      <PageHead
        title="运行记录"
        breadcrumb={navigation?.breadcrumb}
        actions={
          <Link to="/V01" className="button">
            运行监控
          </Link>
        }
      />
      {navigation?.secondary}
      {directory.status === "loading" && <StatusPanel state="loading" />}
      {directory.status === "error" && <ErrorPanel error={directory.error} />}
      {directory.status === "ready" && (
        <TechnicalDirectory
          api={api}
          context={context}
          params={params}
          directory={directory.data}
        />
      )}
    </div>
  );
}
