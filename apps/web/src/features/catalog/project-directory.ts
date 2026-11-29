import type {
  ApplicationKind,
  ApplicationView,
  ProjectDevelopmentState,
  ProjectView,
} from "@senly/contracts/catalog";
import { projectTabHref, parseRoute } from "../../app/routes";

export const projectTypes: Record<ApplicationKind, string> = {
  Workflow: "工作流",
  Chatflow: "对话 Agent",
  CodeAgent: "代码 Agent",
  Prompt: "Prompt",
  ExternalAgent: "外部 Agent",
};

export const projectStages: Record<ProjectDevelopmentState, string> = {
  DEVELOPING: "开发中",
  INTEGRATION_BLOCKED: "联调阻断",
  READY_TO_RELEASE: "待发布",
  BUSINESS_REVIEW: "待业务复核",
  RESTORED: "已恢复版本",
  ACCEPTANCE: "验收中",
  EVALUATION_BLOCKED: "评估阻断",
  RUNNING: "运行中",
  BUILD_FAILED: "构建失败",
  CANARY: "灰度验证",
};

export const templateKinds: ReadonlyArray<ApplicationKind> = [
  "Workflow",
  "Chatflow",
  "CodeAgent",
];

export function domainLabel(project: ProjectView) {
  return (
    project.definition.business_domain_label ??
    project.definition.business_domain_ref ??
    "未登记分类"
  );
}

export function developerLabel(project: ProjectView) {
  return project.creator_display_name ?? project.created_by;
}

export function projectStage(project: ProjectView) {
  return project.development_state
    ? projectStages[project.development_state]
    : "未登记阶段";
}

export function isBlocked(project: ProjectView) {
  return (
    project.development_blocked === true ||
    project.development_state === "INTEGRATION_BLOCKED" ||
    project.development_state === "EVALUATION_BLOCKED" ||
    project.development_state === "BUILD_FAILED"
  );
}

export function projectApplications(applications: ApplicationView[]) {
  const result = new Map<string, ApplicationView[]>();
  for (const application of applications) {
    const project = result.get(application.project_id);
    if (project) project.push(application);
    else result.set(application.project_id, [application]);
  }
  return result;
}

export function projectRoute(
  project: ProjectView,
  screen: string,
  source: string,
  application?: string,
) {
  const from = parseRoute(source);
  const params = new URLSearchParams({ project: project.project_id });
  const back = from.screen_id === "D01" ? source : from.params.get("return");
  if (back) params.set("return", back);
  if (!application && from.params.get("project") === project.project_id)
    application = from.params.get("application") ?? undefined;
  if (application) params.set("application", application);
  return projectTabHref(screen, params);
}

export function filterProjects(
  projects: ProjectView[],
  applications: Map<string, ApplicationView[]>,
  params: URLSearchParams,
) {
  const search = params.get("q")?.trim().toLocaleLowerCase() ?? "";
  const domain = params.get("domain");
  const kind = params.get("type");
  const stage = params.get("stage");
  const owner = params.get("owner");
  const matches = projects.filter((project) => {
    const visibleApplications = applications.get(project.project_id) ?? [];
    return (
      (!domain || domain === "all" || domainLabel(project) === domain) &&
      (!kind ||
        kind === "all" ||
        visibleApplications.some((app) => app.definition.kind === kind)) &&
      (!stage ||
        stage === "all" ||
        (stage === "blocked"
          ? isBlocked(project)
          : project.development_state === stage)) &&
      (!owner || owner === "all" || project.created_by === owner) &&
      [
        project.name,
        project.project_id,
        developerLabel(project),
        project.owner_display_name,
        project.definition.development_team,
        domainLabel(project),
        project.definition.description,
        ...visibleApplications.map((app) => app.name),
      ]
        .join(" ")
        .toLocaleLowerCase()
        .includes(search)
    );
  });
  return matches.sort((left, right) => {
    if (params.get("sort") === "name") {
      const order = left.name.localeCompare(right.name, "zh-CN");
      if (order) return order;
    }
    if (params.get("sort") === "runs") {
      const first = BigInt(left.debug_run_count ?? "-1");
      const second = BigInt(right.debug_run_count ?? "-1");
      if (first !== second) return first > second ? -1 : 1;
    }
    return (
      Date.parse(right.updated_at) - Date.parse(left.updated_at) ||
      left.project_id.localeCompare(right.project_id)
    );
  });
}
