import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ModelView } from "@senly/contracts/capabilities";
import type {
  ApplicationView,
  ApplicationWorkflowInput,
  ApplicationWorkflowView,
  ProjectView,
  WorkflowGraph,
  WorkflowNode,
  WorkflowNodeKind,
} from "@senly/contracts/catalog";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageHead, icon } from "../../shell/ShellChrome";
import { modelPageValidator } from "../model_gateway/api";
import ProjectFlowRunRecords from "../runtime/ProjectFlowRunRecords";
import { listTools, type ToolView } from "../tooling/api";
import WorkflowFeaturesWorkbench from "./WorkflowFeaturesWorkbench";
import WorkflowTriggerWorkbench from "./WorkflowTriggerWorkbench";
import { WorkflowPackageWorkbench } from "./WorkflowPackageWorkbench";
import "../../../../../design/ui/new/Senly_AIplatform_v10/assets/vendor/editors.css";
import {
  getApplicationWorkflow,
  loadProjectConfiguration,
  readAll,
  saveApplicationWorkflow,
  scopeAllows,
} from "./api";
import { projectStage, projectTypes } from "./project-directory";
import {
  diagramData,
  diagramNode,
  loadWorkflowEditor,
  workflowGraph,
} from "./workflow-diagram";
import type { DiagramHistory, WorkflowDiagram } from "./workflow-diagram";
import WorkflowNodeInspector from "./WorkflowNodeInspector";
import WorkflowVariableWorkbench from "./WorkflowVariableWorkbench";
import { workflowNodes } from "./workflow-nodes";

const projectTabs = [
  ["D02", "配置与依赖"],
  ["F02", "构建"],
  ["D03", "调试"],
  ["J01", "评估"],
  ["D08", "发布与接入"],
  ["D05", "版本"],
  ["D09", "环境"],
] as const;
const workflowTabs = [
  ["F02", "流程编排"],
  ["D07", "Prompt"],
  ["D10", "代码Agent"],
  ["D11", "文件与产物"],
  ["F09", "变量"],
  ["F08", "触发器"],
  ["F10", "流程运行"],
  ["F11", "导入与导出"],
  ["F12", "Chatflow功能"],
  ["F13", "人工任务"],
  ["F14", "观测配置"],
] as const;
const categories = [
  ...new Set(workflowNodes.map(([, , category]) => category)),
];

function workflowRoute(
  screen: string,
  project: string,
  application: string,
  back: string | null,
) {
  const query = new URLSearchParams({ project, application });
  if (back) query.set("return", back);
  return "/" + screen + "?" + query;
}

function ProjectNavigation({
  tabs,
  selected,
  route,
  className,
  label,
}: {
  tabs: readonly (readonly [string, string])[];
  selected: string;
  route: (screen: string) => string;
  className: string;
  label: string;
}) {
  return (
    <nav className={className} aria-label={label}>
      {tabs.map(([screen, title]) => (
        <Link
          key={screen}
          to={route(screen)}
          className={
            className.startsWith("section-nav")
              ? "section-link" + (selected === screen ? " selected" : "")
              : "dev7-subnav-link" + (selected === screen ? " active" : "")
          }
          aria-current={selected === screen ? "page" : undefined}
        >
          {title}
        </Link>
      ))}
    </nav>
  );
}

function WorkflowEditor({
  screen,
  application,
  project,
  projects,
  applications,
  source,
  editable,
}: {
  screen: ScreenProps;
  application: ApplicationView;
  project: ProjectView;
  projects: ProjectView[];
  applications: ApplicationView[];
  source: ApplicationWorkflowView;
  editable: boolean;
}) {
  const { api, context, navigation, params } = screen;
  const app = application.application_id;
  const projectId = project.project_id;
  const back = params.get("return");
  const navigate = useNavigate();
  const client = useQueryClient();
  const element = useRef<HTMLDivElement>(null);
  const editor = useRef<WorkflowDiagram>(null);
  const initial = useRef(source.workflow ?? { nodes: [], edges: [] });
  const [graph, setGraph] = useState<WorkflowGraph>(initial.current);
  const [current, setCurrent] = useState(source);
  const [mode, setMode] = useState(source.mode);
  const [selected, setSelected] = useState(initial.current.nodes[0]?.id);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [notes, setNotes] = useState(source.workflow?.notes ?? []);
  const [addingNote, setAddingNote] = useState(false);
  const [history, setHistory] = useState<DiagramHistory>({
    undoAble: false,
    redoAble: false,
  });
  const [ready, setReady] = useState(false);
  const [saved, setSaved] = useState(
    JSON.stringify({ ...initial.current, mode: source.mode }),
  );
  const request = useRef<{ input: string; key: string }>(null);
  const route = (to: string) => workflowRoute(to, projectId, app, back);
  const library = useQuery({
    queryKey: ["workflow-editor-library"],
    queryFn: loadWorkflowEditor,
    staleTime: Infinity,
    retry: false,
  });
  const runtimeOptions = useQuery({
    queryKey: resourceKey(context, "workflow-editor-runtime-options"),
    queryFn: async ({ signal }) => {
      const session = await api.session(signal);
      const canReadModels = session.capabilities.some(
        (grant) =>
          grant.action === "model.read" &&
          grant.environment_id === context.environment_id &&
          grant.organization_id === context.organization_id &&
          grant.purpose === context.purpose,
      );
      const canReadTools = scopeAllows(
        session,
        context,
        context.organization_id,
        "tool.read",
      );
      const [models, tools] = await Promise.all([
        canReadModels
          ? readAll((q) =>
              api.read(`/api/v1/models?${q}`, modelPageValidator, signal),
            )
          : ([] as ModelView[]),
        canReadTools
          ? listTools(api, signal).then((page) => page.items)
          : ([] as ToolView[]),
      ]);
      return { models, tools };
    },
  });

  function capture() {
    if (editor.current) setGraph(workflowGraph(editor.current.getValue()));
  }

  useEffect(() => {
    if (!element.current || !library.data) return;
    const instance = library.data.diagram(
      element.current,
      diagramData(initial.current),
      (node) => setSelected(node.id),
      (state) => {
        setHistory(state);
        capture();
      },
    );
    editor.current = instance;
    instance.graph.updateEditConfig({ isSilentMode: !editable });
    if (initial.current.nodes.length) instance.graph.fitView(50, 40);
    setReady(true);
    return () => {
      editor.current = null;
      instance.destroy();
    };
  }, [editable, library.data]);

  const save = useMutation({
    mutationFn: (draft: ApplicationWorkflowInput) => {
      const input = JSON.stringify(draft);
      if (request.current?.input !== input)
        request.current = { input, key: crypto.randomUUID() };
      return saveApplicationWorkflow(
        api,
        app,
        draft,
        request.current.key,
        current.application_revision,
        new AbortController().signal,
      );
    },
    onSuccess: (result, draft) => {
      setCurrent(result);
      setSaved(JSON.stringify(draft));
      request.current = null;
      client.setQueryData(
        resourceKey(context, "application-workflow", app),
        result,
      );
      void client.invalidateQueries({
        queryKey: resourceKey(context, "project-configuration", projectId),
      });
    },
  });
  const canEdit = editable && !save.isPending && ready;
  useEffect(() => {
    editor.current?.graph.updateEditConfig({ isSilentMode: !canEdit });
  }, [canEdit]);

  const node =
    graph.nodes.find((item) => item.id === selected) ?? graph.nodes[0];
  const matches = workflowNodes.filter(
    ([kind, label, group]) =>
      (!category || category === group) &&
      (kind + label)
        .toLocaleLowerCase()
        .includes(search.trim().toLocaleLowerCase()),
  );
  const draft = { ...graph, ...(notes.length ? { notes } : {}), mode };
  const changed = JSON.stringify(draft) !== saved;
  function addNode(kind: WorkflowNodeKind, title: string, copy?: WorkflowNode) {
    if (!canEdit || !editor.current) return;
    const count = graph.nodes.length;
    const value = {
      ...copy,
      id: "node-" + crypto.randomUUID(),
      kind,
      title,
      x: copy ? copy.x + 80 : 130 + (count % 4) * 220,
      y: copy ? copy.y + 80 : 100 + Math.floor(count / 4) * 170,
    };
    editor.current.graph.addNode(diagramNode(value));
    setSelected(value.id);
    capture();
    editor.current.graph.fitView(50, 40);
  }
  const toolbar = [
    ["撤销", !canEdit || !history.undoAble, () => editor.current?.graph.undo()],
    ["重做", !canEdit || !history.redoAble, () => editor.current?.graph.redo()],
    ["缩小", !ready, () => editor.current?.graph.zoom(false)],
    ["放大", !ready, () => editor.current?.graph.zoom(true)],
    [
      "适应",
      !ready || !graph.nodes.length,
      () => editor.current?.graph.fitView(50, 40),
    ],
    ["注释", !canEdit, () => setAddingNote(true)],
  ] as const;

  return (
    <>
      <PageHead
        title={application.name}
        breadcrumb={navigation?.breadcrumb ?? []}
        actions={
          <>
            <Link className="button" to={route("D02")}>
              返回
            </Link>
            <button
              className="button"
              type="button"
              disabled={!canEdit || !changed}
              onClick={() => {
                if (editor.current)
                  save.mutate({
                    ...workflowGraph(editor.current.getValue()),
                    ...(notes.length ? { notes } : {}),
                    mode,
                  });
              }}
            >
              {save.isPending ? "正在保存" : "保存草稿"}
            </button>
            <Link className="button primary" to={route("D03")}>
              运行调试
            </Link>
            <Link className="button primary" to={route("F07")}>
              发布
            </Link>
          </>
        }
      />
      <div className="dev4-context">
        <div className="dev4-context-title">
          <span className="icon-tile">{icon("workflow")}</span>
          <div>
            <strong>{project.name}</strong>
            <small>
              {projectTypes[mode]} · 草稿 r{current.application_revision}
            </small>
          </div>
        </div>
        <div className="dev4-context-actions">
          <select
            aria-label="切换项目"
            value={projectId}
            onChange={(event) => {
              void navigate(
                "/F02?" + new URLSearchParams({ project: event.target.value }),
              );
            }}
          >
            {projects.map((item) => (
              <option value={item.project_id} key={item.project_id}>
                {item.name}
              </option>
            ))}
          </select>
          {applications.length > 1 && (
            <select
              aria-label="当前应用"
              value={app}
              onChange={(event) => {
                void navigate(
                  workflowRoute("F02", projectId, event.target.value, back),
                );
              }}
            >
              {applications.map((item) => (
                <option value={item.application_id} key={item.application_id}>
                  {item.name}
                </option>
              ))}
            </select>
          )}
          <span className="dev4-badge">{projectStage(project)}</span>
        </div>
      </div>
      <ProjectNavigation
        tabs={projectTabs}
        selected="F02"
        route={route}
        label="当前项目"
        className="section-nav persistent-secondary nav7-secondary"
      />
      <ProjectNavigation
        tabs={workflowTabs}
        selected="F02"
        route={route}
        label="当前项目功能"
        className="dev7-subnav"
      />
      {library.isPending && <StatusPanel state="loading" />}
      {library.isError && <ErrorPanel error={library.error} />}
      {save.isError && <ErrorPanel error={save.error} />}
      <div className="workflow-workspace">
        <aside className="node-library" aria-label="节点库">
          <div className="vault-heading">
            <strong>节点库</strong>
            <span>{workflowNodes.length}</span>
          </div>
          <input
            id="wf-search"
            aria-label="搜索节点"
            placeholder="搜索节点"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select
            id="wf-category"
            aria-label="节点分类"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="">全部</option>
            {categories.map((group) => (
              <option key={group}>{group}</option>
            ))}
          </select>
          <div id="wf-library">
            {matches.map(([kind, label, group]) => (
              <button
                className="node-library-item"
                type="button"
                key={kind}
                disabled={!canEdit}
                onClick={() => addNode(kind, label)}
              >
                <span className="node-type-icon" aria-hidden="true">
                  {group === "逻辑"
                    ? "◇"
                    : group === "入口"
                      ? "↗"
                      : group === "输出"
                        ? "↳"
                        : "▣"}
                </span>
                <span>
                  {label}
                  <small>{kind}</small>
                </span>
                <span aria-hidden="true">＋</span>
              </button>
            ))}
          </div>
        </aside>
        <section className="flow-work-area" aria-label="流程画布">
          <div className="flow-toolbar">
            <select
              id="wf-mode"
              aria-label="应用编排类型"
              value={mode}
              disabled={!canEdit}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if (value === "Workflow" || value === "Chatflow")
                  setMode(value);
              }}
            >
              <option>Workflow</option>
              <option>Chatflow</option>
            </select>
            {toolbar.map(([label, disabled, activate]) => (
              <button
                className="button"
                type="button"
                key={label}
                disabled={disabled}
                onClick={activate}
              >
                {label}
              </button>
            ))}
            <span id="wf-status" role="status">
              {!editable
                ? "只读草稿"
                : changed
                  ? "有未保存的更改"
                  : current.asset_revision
                    ? "草稿已保存"
                    : "草稿"}
            </span>
          </div>
          <div
            ref={element}
            id="workflow-canvas"
            aria-label="Workflow 节点画布"
          />
          <div
            className="flow-map"
            id="wf-minimap"
            role="group"
            aria-label="画布缩略图"
          >
            {graph.nodes.map((item) => (
              <button
                type="button"
                key={item.id}
                aria-pressed={item.id === node?.id}
                onClick={() => {
                  setSelected(item.id);
                  editor.current?.graph.focusOn({ id: item.id });
                }}
              >
                {item.title}
              </button>
            ))}
          </div>
          <div id="wf-notes" className="workflow-notes">
            {notes.map((note, index) => (
              <div key={index}>{note}</div>
            ))}
          </div>
          <div className="workflow-debug">
            <div className="panel-head">
              <h2>调试</h2>
              <Link className="button" to={route("D03")}>
                查看调试记录
              </Link>
            </div>
            <div id="wf-debug-output">
              当前草稿 r{current.application_revision}
              {current.asset_revision && " · 工作流 r" + current.asset_revision}
            </div>
          </div>
        </section>
        <WorkflowNodeInspector
          key={node?.id}
          node={node}
          graph={graph}
          editable={canEdit}
          editors={library.data}
          models={runtimeOptions.data?.models ?? []}
          tools={runtimeOptions.data?.tools ?? []}
          apply={(value) => {
            editor.current?.graph.updateText(value.id, value.title);
            editor.current?.graph.setProperties(value.id, { workflow: value });
            capture();
          }}
          addConnection={(sourceId, targetId, condition) => {
            if (!targetId || !condition) return;
            editor.current?.graph.addEdge({
              id: "edge-" + crypto.randomUUID(),
              type: "polyline",
              sourceNodeId: sourceId,
              targetNodeId: targetId,
              text: condition,
            });
            capture();
          }}
          removeConnection={(edge) => {
            editor.current?.graph.deleteEdge(edge.id);
            capture();
          }}
          copy={(value) => addNode(value.kind, value.title, value)}
          remove={(value) => {
            editor.current?.graph.deleteNode(value.id);
            capture();
          }}
        />
      </div>
      {addingNote && (
        <Dialog title="添加画布注释" close={() => setAddingNote(false)}>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const note = String(
                new FormData(event.currentTarget).get("note"),
              ).trim();
              if (note) {
                setNotes([...notes, note]);
                setAddingNote(false);
              }
            }}
          >
            <label className="field">
              <span>注释</span>
              <textarea name="note" required maxLength={2000} />
            </label>
            <button type="submit" className="button primary">
              保存注释
            </button>
          </form>
        </Dialog>
      )}
    </>
  );
}

function supportsWorkflow(application: ApplicationView) {
  return ["Workflow", "Chatflow"].includes(application.definition.kind);
}

export default function WorkflowEditorPage(screen: ScreenProps) {
  const { api, context, params, navigation } = screen;
  const navigate = useNavigate();
  const variablePage = context.screen_id === "F09";
  const recordPage = context.screen_id === "F10";
  const packagePage = context.screen_id === "F11";
  const featurePage = context.screen_id === "F12";
  const triggerPage = context.screen_id === "F08";
  const project = params.get("project") ?? "";
  const selectedApp = params.get("application");
  const configurationKey = resourceKey(
    context,
    "project-configuration",
    project,
  );
  const directory = useQuery({
    queryKey: [...configurationKey, "workflows"],
    enabled: !!project,
    queryFn: ({ signal }) =>
      loadProjectConfiguration(api, context, project, signal, false),
  });
  const applications =
    directory.data?.applications.filter(supportsWorkflow) ?? [];
  const application = selectedApp
    ? applications.find((item) => item.application_id === selectedApp)
    : applications[0];
  const app = application?.application_id ?? "";
  const workflow = useQuery({
    queryKey: resourceKey(context, "application-workflow", app),
    enabled: !!application && !recordPage && !featurePage,
    queryFn: ({ signal }) => getApplicationWorkflow(api, app, signal),
  });
  if (directory.data && application) {
    if (
      variablePage ||
      recordPage ||
      packagePage ||
      featurePage ||
      triggerPage
    ) {
      const route = (to: string, targetApp = app) =>
        workflowRoute(to, project, targetApp, params.get("return"));
      const selectedPage = context.screen_id;
      const navigationBar = (
        <>
          <div className="dev4-context-bar">
            <div className="dev4-context-actions">
              <select
                aria-label="切换项目"
                value={project}
                onChange={(event) =>
                  void navigate(
                    `/${selectedPage}?` +
                      new URLSearchParams({ project: event.target.value }),
                  )
                }
              >
                {directory.data.projects.map((item) => (
                  <option value={item.project_id} key={item.project_id}>
                    {item.name}
                  </option>
                ))}
              </select>
              {applications.length > 1 && (
                <select
                  aria-label="当前应用"
                  value={app}
                  onChange={(event) =>
                    void navigate(
                      workflowRoute(
                        selectedPage,
                        project,
                        event.target.value,
                        params.get("return"),
                      ),
                    )
                  }
                >
                  {applications.map((item) => (
                    <option
                      value={item.application_id}
                      key={item.application_id}
                    >
                      {item.name}
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>
          <ProjectNavigation
            tabs={projectTabs}
            selected="F02"
            route={route}
            label="当前项目"
            className="section-nav persistent-secondary nav7-secondary"
          />
          <ProjectNavigation
            tabs={workflowTabs}
            selected={selectedPage}
            route={route}
            label="当前项目功能"
            className="dev7-subnav"
          />
          {variablePage && workflow.data && (
            <div className="state-strip">
              <strong>{application.name}</strong>
              <span>{workflow.data.workflow_revision_ref ?? "尚未保存"}</span>
              <span className="pill">当前流程草稿</span>
              <Link className="text-button" to={route("F02")}>
                返回编排
              </Link>
            </div>
          )}
        </>
      );
      if (featurePage)
        return (
          <WorkflowFeaturesWorkbench
            key={app}
            screen={screen}
            application={application}
            projectId={project}
            editable={directory.data.editable.includes(app)}
            route={route}
            navigationBar={navigationBar}
          />
        );
      if (triggerPage && workflow.data)
        return (
          <WorkflowTriggerWorkbench
            key={app}
            screen={screen}
            application={application}
            current={workflow.data}
            projectId={project}
            editable={directory.data.editable.includes(app)}
            route={route}
            navigationBar={navigationBar}
          />
        );
      if (recordPage)
        return (
          <ProjectFlowRunRecords
            key={app}
            screen={screen}
            projectId={project}
            applicationId={app}
            canDebug={directory.data.debuggable.has(app)}
            route={route}
            navigationBar={navigationBar}
          />
        );
      if (packagePage && workflow.data)
        return (
          <WorkflowPackageWorkbench
            key={app}
            screen={screen}
            application={application}
            current={workflow.data}
            projectId={project}
            editable={directory.data.editable.includes(app)}
            exportable={directory.data.exportable.has(app)}
            canCreate={directory.data.canCreateApplication}
            route={route}
            navigationBar={navigationBar}
          />
        );
      if (workflow.data)
        return (
          <WorkflowVariableWorkbench
            key={app}
            screen={screen}
            current={workflow.data}
            projectId={project}
            editable={directory.data.editable.includes(app)}
            route={route}
            navigationBar={navigationBar}
          />
        );
    }
    if (workflow.data)
      return (
        <WorkflowEditor
          key={app}
          screen={screen}
          application={application}
          source={workflow.data}
          project={directory.data.project}
          projects={directory.data.projects}
          applications={applications}
          editable={directory.data.editable.includes(app)}
        />
      );
  }
  return (
    <>
      <PageHead
        title={
          recordPage
            ? "运行历史与日志"
            : variablePage
              ? "变量与作用域"
              : packagePage
                ? "流程模板与 DSL"
                : featurePage
                  ? "Chatflow 功能"
                  : triggerPage
                    ? "流程触发器"
                    : "流程编排"
        }
        breadcrumb={navigation?.breadcrumb ?? []}
        actions={
          <Link className="button" to="/D01">
            开发项目
          </Link>
        }
      />
      {directory.isError || workflow.isError ? (
        <ErrorPanel error={directory.error ?? workflow.error} />
      ) : project &&
        (directory.isPending ||
          (!recordPage &&
            !featurePage &&
            application &&
            workflow.isPending)) ? (
        <StatusPanel state="loading" />
      ) : (
        <StatusPanel state="empty">请选择当前项目的工作流应用。</StatusPanel>
      )}
    </>
  );
}
