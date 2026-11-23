import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ApplicationView, ProjectView } from "@senly/contracts/catalog";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { icon, PageHead } from "../../shell/ShellChrome";
import { formatMoment } from "../runtime/common";
import { loadProjectDirectory } from "./api";
import { ProjectTemplateDialog } from "./ProjectTemplateDialog";
import {
  developerLabel,
  domainLabel,
  filterProjects,
  isBlocked,
  projectApplications,
  projectRoute,
  projectStage,
  projectStages,
  projectTypes,
  templateKinds,
} from "./project-directory";

const pageSize = 12;
const initialDomains = [
  "经营分析",
  "库存供应链",
  "门店运营",
  "药事服务",
  "客户服务",
  "财务管理",
  "技术研发",
];

function metric(label: string, value: ReactNode, description: string) {
  return (
    <>
      <div className="metric-label">
        {label}
        <span aria-hidden="true">↗</span>
      </div>
      <div className="metric-number">{value}</div>
      <small>{description}</small>
    </>
  );
}

function filterSelect(
  label: string,
  name: string,
  value: string | null,
  options: Iterable<readonly [string, string]>,
) {
  return (
    <label className="field">
      <span>{label}</span>
      <select name={name} defaultValue={value ?? "all"}>
        {Array.from(options, ([id, text]) => (
          <option key={id} value={id}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function kinds(applications: ApplicationView[]) {
  return [...new Set(applications.map((item) => item.definition.kind))];
}

function releaseVersion(project: ProjectView, applications: ApplicationView[]) {
  const released = applications.some(
    (item) => item.release_pointer?.status === "ACTIVE",
  );
  return `${released ? "已发布" : "未发布"} / r${project.revision}`;
}

function ProjectCard({
  project,
  applications,
  source,
}: {
  project: ProjectView;
  applications: ApplicationView[];
  source: string;
}) {
  const kind = applications[0]?.definition.kind;
  return (
    <article
      className="dev4-project-card"
      data-dev8-project={project.project_id}
    >
      <div className="dev4-card-top">
        <span className="icon-tile">
          {icon(
            kind === "CodeAgent"
              ? "code-xml"
              : kind === "Chatflow"
                ? "messages-square"
                : "workflow",
          )}
        </span>
        <span className="pill">{projectStage(project)}</span>
      </div>
      <Link
        to={projectRoute(project, "D02", source)}
        className="dev4-project-name"
      >
        {project.name}
      </Link>
      {project.definition.description && (
        <p>{project.definition.description}</p>
      )}
      <div className="dev4-project-labels">
        {kinds(applications).map((kind) => (
          <span key={kind} className="pill">
            {projectTypes[kind]}
          </span>
        ))}
        <span className="pill">{domainLabel(project)}</span>
      </div>
      <dl>
        <div>
          <dt>研发负责人</dt>
          <dd>
            {[developerLabel(project), project.definition.development_team]
              .filter(Boolean)
              .join(" · ")}
          </dd>
        </div>
        <div>
          <dt>发布 / 草稿</dt>
          <dd>{releaseVersion(project, applications)}</dd>
        </div>
        <div>
          <dt>最近运行</dt>
          <dd>
            {project.debug_run_count == null
              ? "未记录"
              : `调试 ${project.debug_run_count} 条`}
          </dd>
        </div>
        <div>
          <dt>质量检查</dt>
          <dd>{project.evaluation_ref ? "已有评估" : "待运行"}</dd>
        </div>
      </dl>
      <div className="dev8-project-systems">
        <small>更新于 {formatMoment(project.updated_at)}</small>
      </div>
      <footer className="dev7-card-actions">
        <Link
          className="button primary"
          to={projectRoute(project, "D02", source)}
        >
          进入项目
        </Link>
        <Link className="text-button" to={projectRoute(project, "D03", source)}>
          调试
        </Link>
        <Link className="text-button" to={projectRoute(project, "J01", source)}>
          评估
        </Link>
        <Link className="text-button" to={projectRoute(project, "D08", source)}>
          发布与接入
        </Link>
      </footer>
    </article>
  );
}

function ProjectTable({
  projects,
  applications,
  source,
}: {
  projects: ProjectView[];
  applications: Map<string, ApplicationView[]>;
  source: string;
}) {
  return (
    <div className="table-wrap">
      <table aria-label="开发项目列表">
        <thead>
          <tr>
            {[
              "项目",
              "业务分类 / 类型",
              "当前阶段",
              "负责人",
              "发布 / 草稿",
              "质量检查",
              "操作",
            ].map((header) => (
              <th key={header}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {projects.map((project) => {
            const apps = applications.get(project.project_id) ?? [];
            return (
              <tr key={project.project_id}>
                <td>
                  <Link
                    className="text-button"
                    to={projectRoute(project, "D02", source)}
                  >
                    {project.name}
                  </Link>
                  <small>{project.project_id}</small>
                </td>
                <td>
                  {domainLabel(project)}
                  <small>
                    {kinds(apps)
                      .map((kind) => projectTypes[kind])
                      .join(" · ")}
                  </small>
                </td>
                <td>
                  <span className="pill">{projectStage(project)}</span>
                </td>
                <td>
                  {developerLabel(project)}
                  <small>{project.definition.development_team}</small>
                </td>
                <td>{releaseVersion(project, apps)}</td>
                <td>{project.evaluation_ref ? "已有评估" : "待运行"}</td>
                <td>
                  <Link
                    className="text-button"
                    to={projectRoute(project, "D02", source)}
                  >
                    进入项目
                  </Link>
                  <Link
                    className="text-button"
                    to={projectRoute(project, "D03", source)}
                  >
                    调试
                  </Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function ProjectDirectoryPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const navigate = useNavigate();
  const query = useQuery({
    queryKey: resourceKey(context, "project-directory"),
    queryFn: ({ signal }) => loadProjectDirectory(api, context, signal),
  });
  const [dialog, setDialog] = useState<
    "create" | "systems" | "dependencies" | null
  >(null);
  const [receipt, setReceipt] = useState<ProjectView | null>(null);
  const list = params.get("view") === "list";
  const route = (changes: Record<string, string>) =>
    `/D01?${new URLSearchParams({ ...Object.fromEntries(params), ...changes })}`;
  const reset = list ? "/D01?view=list" : "/D01";
  const source = `#D01${params.size ? `?${params}` : ""}`;

  const header = (
    <PageHead
      title="开发项目"
      breadcrumb={navigation?.breadcrumb ?? []}
      actions={
        <button
          type="button"
          className="button primary"
          disabled={!query.data?.canCreate}
          onClick={() => setDialog("create")}
        >
          创建项目
        </button>
      }
    />
  );
  if (query.isPending)
    return (
      <div className="dev4 dev7 dev8-projects">
        {header}
        <StatusPanel state="loading" />
      </div>
    );
  if (query.isError || !query.data)
    return (
      <div className="dev4 dev7 dev8-projects">
        {header}
        <ErrorPanel error={query.error} />
      </div>
    );
  const { projects, applications: visibleApplications, principal } = query.data;
  const applications = projectApplications(visibleApplications ?? []);
  const matches = filterProjects(projects, applications, params);
  const pages = Math.max(1, Math.ceil(matches.length / pageSize));
  const requested = Number(params.get("page"));
  const page = Number.isSafeInteger(requested)
    ? Math.min(pages, Math.max(1, requested))
    : 1;
  const visible = matches.slice((page - 1) * pageSize, page * pageSize);
  const developers = new Map(
    projects.map((item) => [item.created_by, developerLabel(item)]),
  );
  const owners = new Map([
    [principal.principal_id, principal.display_name],
    ...projects.map((item): [string, string] => [
      item.owner_id,
      item.owner_display_name ?? item.owner_id,
    ]),
  ]);
  const domains = new Map<string, string | null>(
    initialDomains.map((name) => [name, null]),
  );
  for (const project of projects)
    domains.set(
      domainLabel(project),
      project.definition.business_domain_ref ?? null,
    );
  const templates = projects.flatMap((project) =>
    (applications.get(project.project_id) ?? [])
      .filter((application) =>
        templateKinds.includes(application.definition.kind),
      )
      .map((application) => ({ project, application })),
  );
  const dependencies = (visibleApplications ?? []).flatMap((app) =>
    app.definition.dependency_versions.map((dependency) => ({
      app,
      dependency,
    })),
  );
  const createdVisible =
    receipt &&
    projects.some((project) => project.project_id === receipt.project_id);

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const filters = Object.fromEntries(
      [...fields].map(([key, value]) => [key, String(value).trim()]),
    );
    void navigate(route({ ...filters, page: "1" }));
  }

  return (
    <div className="dev4 dev7 dev8-projects">
      {header}
      {receipt && (
        <p role="status" className="caption">
          已创建项目草稿「{receipt.name}」。
          {createdVisible ? (
            <Link to={projectRoute(receipt, "D02", source)}>进入项目</Link>
          ) : (
            "取得项目读取授权后可在目录打开。"
          )}
        </p>
      )}
      <div className="metric-grid dev4-metrics">
        <Link className="metric dev7-metric" to={reset}>
          {metric("开发项目", projects.length, "全部项目")}
        </Link>
        <Link
          className="metric dev7-metric"
          to={route({ stage: "blocked", page: "1" })}
        >
          {metric(
            "待处理阻断",
            projects.filter(isBlocked).length,
            "需要研发处理",
          )}
        </Link>
        <button
          type="button"
          className="metric dev7-metric"
          onClick={() => setDialog("systems")}
        >
          {metric("已接入系统", "未记录", "按系统查看所属项目")}
        </button>
        <button
          type="button"
          className="metric dev7-metric"
          onClick={() => setDialog("dependencies")}
        >
          {metric(
            "固定版本依赖",
            visibleApplications ? dependencies.length : "未记录",
            "知识、工具和 Skill 绑定",
          )}
        </button>
      </div>
      <section className="panel dev8-project-directory" aria-label="项目目录">
        <div className="panel-head">
          <h2>
            项目目录 <span className="dev8-count">{matches.length}</span>
          </h2>
          <div
            className="dev8-view-switch"
            role="group"
            aria-label="项目展示方式"
          >
            <Link
              className={`text-button${list ? "" : " selected"}`}
              to={route({ view: "grid", page: "1" })}
              aria-current={list ? undefined : "true"}
            >
              卡片
            </Link>
            <Link
              className={`text-button${list ? " selected" : ""}`}
              to={route({ view: "list", page: "1" })}
              aria-current={list ? "true" : undefined}
            >
              列表
            </Link>
          </div>
        </div>
        <form
          key={params.toString()}
          className="dev7-filter dev8-project-filter"
          onSubmit={applyFilters}
        >
          <input type="hidden" name="view" value={list ? "list" : "grid"} />
          <label className="field">
            <span>搜索项目</span>
            <input
              type="search"
              name="q"
              defaultValue={params.get("q") ?? ""}
              placeholder="名称、编号、负责人或接入系统"
            />
          </label>
          {filterSelect("业务分类", "domain", params.get("domain"), [
            ["all", "全部分类"],
            ...[...domains.keys()].map((label): [string, string] => [
              label,
              label,
            ]),
          ])}
          {filterSelect("项目类型", "type", params.get("type"), [
            ["all", "全部类型"],
            ...Object.entries(projectTypes),
          ])}
          {filterSelect("当前阶段", "stage", params.get("stage"), [
            ["all", "全部阶段"],
            ["blocked", "存在阻断"],
            ...Object.entries(projectStages),
          ])}
          {filterSelect("研发负责人", "owner", params.get("owner"), [
            ["all", "全部负责人"],
            ...developers,
          ])}
          {filterSelect("排序", "sort", params.get("sort") ?? "updated", [
            ["updated", "最近更新"],
            ["name", "项目名称"],
            ["runs", "调试次数"],
          ])}
          <button className="button primary" type="submit">
            查询
          </button>
          <Link to={reset} className="text-button">
            重置
          </Link>
        </form>
        {visible.length === 0 ? (
          <div className="dev8-empty">
            <span className="icon-tile">{icon("search")}</span>
            <h3>没有符合条件的项目</h3>
            <p>调整分类、阶段或搜索词后重试。</p>
            <Link className="button" to={reset}>
              清除筛选
            </Link>
          </div>
        ) : list ? (
          <ProjectTable
            projects={visible}
            applications={applications}
            source={source}
          />
        ) : (
          <div className="dev4-project-grid dev8-project-grid">
            {visible.map((project) => (
              <ProjectCard
                key={project.project_id}
                project={project}
                applications={applications.get(project.project_id) ?? []}
                source={source}
              />
            ))}
          </div>
        )}
        <div className="table-footer">
          <span>
            共 {matches.length} 个项目 · 当前第 {page} / {pages} 页
          </span>
          <div>
            {page > 1 && (
              <Link className="button" to={route({ page: String(page - 1) })}>
                上一页
              </Link>
            )}
            {page < pages && (
              <Link className="button" to={route({ page: String(page + 1) })}>
                下一页
              </Link>
            )}
          </div>
        </div>
      </section>
      {dialog === "create" && (
        <ProjectTemplateDialog
          api={api}
          context={context}
          templates={templates}
          owners={owners}
          domains={domains}
          close={() => setDialog(null)}
          created={(project) => {
            setReceipt(project);
            setDialog(null);
            void query.refetch();
          }}
        />
      )}
      {dialog === "systems" && (
        <Dialog title="已接入业务系统" close={() => setDialog(null)}>
          <p>当前范围没有已确认的系统接入记录。</p>
        </Dialog>
      )}
      {dialog === "dependencies" && (
        <Dialog title="固定版本依赖" close={() => setDialog(null)}>
          {dependencies.length ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>应用</th>
                    <th>资源</th>
                    <th>固定版本</th>
                  </tr>
                </thead>
                <tbody>
                  {dependencies.map(({ app, dependency }) => (
                    <tr key={`${app.application_id}/${dependency.resource_id}`}>
                      <td>{app.name}</td>
                      <td>{dependency.resource_id}</td>
                      <td>{dependency.version}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>当前范围没有可读取的固定依赖。</p>
          )}
        </Dialog>
      )}
    </div>
  );
}
