import { useRef } from "react";
import type { FormEvent, ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ApplicationView, ProjectView } from "@senly/contracts/catalog";
import type {
  SchemaDebugInput,
  SchemaDebugView,
  WorkflowDebugStep,
} from "@senly/contracts/runtime";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageHead, icon } from "../../shell/ShellChrome";
import {
  getApplicationWorkflow,
  listSchemaDebug,
  loadProjectConfiguration,
  readWorkflowModelCall,
  reconcileWorkflowModelCall,
  resumeSchemaDebug,
  startSchemaDebug,
} from "./api";
import type { WorkflowCallScope } from "./api";
import { projectRoute, projectStage, projectTypes } from "./project-directory";
import { workflowNodes } from "./workflow-nodes";

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel panel-pad" aria-label={title}>
      <div className="panel-head">
        <h2>{title}</h2>
      </div>
      {children}
    </section>
  );
}

const stepStatus: Record<WorkflowDebugStep["state"], string> = {
  Succeeded: "已完成",
  Failed: "已失败",
  Running: "运行中",
  Pending: "等待上游",
  Cancelled: "已取消",
  Skipped: "未选中",
  WaitingHuman: "待人工复核",
  Rejected: "已退回",
  Expired: "已超时",
};

const stepTone: Record<WorkflowDebugStep["state"], string> = {
  Succeeded: "good",
  Failed: "bad",
  Running: "warn",
  Pending: "neutral",
  Cancelled: "neutral",
  Skipped: "neutral",
  WaitingHuman: "warn",
  Rejected: "bad",
  Expired: "warn",
};

function RunResult({
  item,
  retry,
  busy,
}: {
  item: SchemaDebugView | undefined;
  retry: () => void;
  busy: boolean;
}) {
  if (!item) return <p className="dev4-empty">填入业务参数后运行校验。</p>;
  const workflow = item.report.workflow;
  let status = stepStatus[item.execution_state];
  if (item.execution_state === "Succeeded")
    status = workflow ? "运行成功" : "校验通过";
  if (item.execution_state === "Failed")
    status = workflow ? "运行失败" : "校验失败";
  const waiting =
    item.execution_state === "WaitingHuman" &&
    workflow?.steps.find(
      (step) => step.state === "WaitingHuman" && step.wait_id,
    );
  return (
    <>
      <div className="dev4-run-header">
        <div>
          <span
            className={
              item.report.passed ? "dev4-badge good" : "dev4-badge warn"
            }
          >
            {status}
          </span>
          <code>{item.run_id}</code>
          <small>
            草稿 r{item.report.application_revision} · {item.session_id}
          </small>
        </div>
        {waiting ? (
          <Link
            className="button"
            to={`/R03?run=${item.run_id}&wait=${waiting.wait_id}`}
          >
            处理任务
          </Link>
        ) : (
          <button
            className="button"
            type="button"
            onClick={retry}
            disabled={busy}
          >
            {item.execution_state === "Running"
              ? "恢复原运行"
              : "从当前输入重试"}
          </button>
        )}
      </div>
      <dl className="dev4-facts">
        <div>
          <dt>配置指纹</dt>
          <dd>
            <code>{item.report.configuration_checksum}</code>
          </dd>
        </div>
        <div>
          <dt>输入 Schema</dt>
          <dd>
            <code>{item.report.input_schema_ref}</code>
          </dd>
        </div>
        <div>
          <dt>Schema 摘要</dt>
          <dd>
            <code>{item.report.input_schema_checksum}</code>
          </dd>
        </div>
        {workflow && (
          <>
            <div>
              <dt>工作流修订</dt>
              <dd>
                <code>{workflow.revision_ref}</code>
              </dd>
            </div>
            <div>
              <dt>输出 Schema</dt>
              <dd>
                <code>{workflow.output_schema_ref}</code>
              </dd>
            </div>
          </>
        )}
      </dl>
      {workflow?.output && (
        <pre className="dev4-code">
          {JSON.stringify(workflow.output, null, 2)}
        </pre>
      )}
    </>
  );
}

function OriginalModelReceipt({
  api,
  scope,
}: Pick<ScreenProps, "api"> & { scope: WorkflowCallScope }) {
  const command = useRef<{ version: string; key: string }>(null);
  const receipt = useMutation({
    mutationFn: async () => {
      const signal = new AbortController().signal;
      const original = await readWorkflowModelCall(api, scope, signal);
      if (
        original.call_id !== scope.callId ||
        original.run_id !== scope.runId ||
        original.application_id !== scope.applicationId
      ) {
        throw new Error("调用记录与当前调试步骤不一致");
      }
      if (original.send_state !== "SendUnknown") return original;
      if (command.current?.version !== original.version) {
        command.current = {
          version: original.version,
          key: crypto.randomUUID(),
        };
      }
      return reconcileWorkflowModelCall(
        api,
        scope,
        original.version,
        command.current.key,
        signal,
      );
    },
    onSuccess: () => {
      command.current = null;
    },
  });
  const call = receipt.data;
  return (
    <>
      {(!call || call.send_state === "SendUnknown") && (
        <div className="dev4-buttons">
          <button
            type="button"
            className="button"
            disabled={receipt.isPending}
            onClick={() => receipt.mutate()}
          >
            {receipt.isPending ? "正在查询" : "查询原调用"}
          </button>
        </div>
      )}
      {receipt.error && <ErrorPanel error={receipt.error} />}
      {call && (
        <dl className="dev4-facts" aria-live="polite">
          <div>
            <dt>供应商回执</dt>
            <dd>
              {call.send_state === "Sent"
                ? "已取得"
                : call.send_state === "NotSent"
                  ? "确认未发送"
                  : "尚未取得"}
            </dd>
          </div>
          <div>
            <dt>确认费用</dt>
            <dd>
              {call.actual_amount === null
                ? "待核对"
                : `${call.actual_amount} ${call.currency}`}
            </dd>
          </div>
        </dl>
      )}
    </>
  );
}

function DebugWorkbench({
  api,
  context,
  application,
  params,
  permitted,
}: Pick<ScreenProps, "api" | "context" | "params"> & {
  application: ApplicationView;
  permitted: boolean;
}) {
  const navigate = useNavigate();
  const form = useRef<HTMLFormElement>(null);
  const command = useRef<{ serialized: string; key: string; deadline: string }>(
    null,
  );
  const app = application.application_id;
  const hasWorkflow = Boolean(application.definition.workflow_revision_ref);
  const revision = params.get("revision") ?? application.revision;
  const runId = params.get("devrun");
  const history = useQuery({
    queryKey: resourceKey(context, "schema-debug-history", app),
    queryFn: ({ signal }) => listSchemaDebug(api, app, signal),
    enabled: permitted,
    refetchInterval: (query) =>
      query.state.data?.items.some(
        (item) =>
          item.execution_state === "Running" ||
          item.execution_state === "WaitingHuman" ||
          item.report.workflow?.steps.some(
            (step) => step.output?.send_state === "Sending",
          ),
      )
        ? 3000
        : false,
  });
  const rows = permitted ? (history.data?.items ?? []) : [];
  const recent = runId ? rows.find((item) => item.run_id === runId) : rows[0];
  const readOriginal =
    permitted && runId !== null && !history.isPending && recent === undefined;
  const original = useQuery({
    queryKey: resourceKey(context, "schema-debug-record", [app, runId]),
    enabled: readOriginal,
    queryFn: async ({ signal }) => {
      if (runId === null) throw new Error("缺少原调试编号");
      const page = await listSchemaDebug(api, app, signal, { runId });
      const [result] = page.items;
      if (!result || result.run_id !== runId)
        throw new Error("当前应用范围没有所选调试记录");
      return result;
    },
    refetchInterval: (query) =>
      query.state.data?.execution_state === "Running" ||
      query.state.data?.execution_state === "WaitingHuman"
        ? 3000
        : false,
  });
  const selected = recent ?? (readOriginal ? original.data : undefined);
  const steps = selected?.report.workflow?.steps ?? [];
  const activeNode =
    steps.find((step) => step.node_id === params.get("node")) ??
    steps.find((step) => step.state === "Failed") ??
    steps.find(
      (step) => step.state === "Expired" || step.state === "Cancelled",
    ) ??
    steps.find((step) => step.wait_id) ??
    steps[0];
  const originalCall = activeNode?.output;
  const unknownCall =
    (activeNode?.node_kind === "llm" ||
      activeNode?.node_kind === "agent" ||
      activeNode?.node_kind === "agent-v2" ||
      activeNode?.node_kind === "question-classifier" ||
      activeNode?.node_kind === "parameter-extractor") &&
    (originalCall?.send_state === "SendUnknown" ||
      ((activeNode.state === "Expired" || activeNode.state === "Cancelled") &&
        (originalCall?.send_state === "Sent" ||
          originalCall?.send_state === "NotSent"))) &&
    typeof originalCall.call_id === "string"
      ? originalCall.call_id
      : null;
  const runLink = (id: string, node?: string) => {
    const current = new URLSearchParams(params);
    current.set("application", app);
    current.set("devrun", id);
    if (node) current.set("node", node);
    else current.delete("node");
    return "/D03?" + current;
  };
  const run = useMutation({
    mutationFn: async (fields: FormData) => {
      const input: unknown = JSON.parse(String(fields.get("input")));
      if (typeof input !== "object" || input === null || Array.isArray(input))
        throw new Error("输入必须为 JSON 对象");
      const session = String(fields.get("session"));
      const body: Omit<SchemaDebugInput, "deadline_at"> = {
        input: input as Record<string, unknown>,
        application_revision: revision,
        scope: fields.get("mode") === "service" ? "workflow" : "schema",
        scenario:
          fields.get("scenario") === "missing_required"
            ? "missing_required"
            : "standard",
        session_id: session || null,
      };
      const serialized = JSON.stringify(body);
      const signal = new AbortController().signal;
      if (command.current?.serialized !== serialized) {
        let reviewHours = 0;
        if (body.scope === "workflow") {
          const graph = await getApplicationWorkflow(
            api,
            app,
            signal,
            revision,
          );
          const review = graph.workflow?.nodes.find(
            (node) =>
              node.kind === "human-input" || node.kind === "human-input-v2",
          );
          const hours = String(review?.configuration?.["等待小时"] ?? "");
          if (/^[1-9][0-9]{0,3}$/.test(hours)) reviewHours = Number(hours);
        }
        command.current = {
          serialized,
          key: crypto.randomUUID(),
          deadline: new Date(
            Date.now() + 120_000 + reviewHours * 3_600_000,
          ).toISOString(),
        };
      }
      return startSchemaDebug(
        api,
        app,
        { ...body, deadline_at: command.current.deadline },
        command.current.key,
        signal,
      );
    },
    onSuccess: async (result) => {
      await history.refetch({ throwOnError: true });
      command.current = null;
      void navigate(runLink(result.run_id));
    },
  });
  const resume = useMutation({
    mutationFn: (id: string) =>
      resumeSchemaDebug(api, app, id, new AbortController().signal),
    onSuccess: async (result) => {
      await history.refetch({ throwOnError: true });
      if (readOriginal) await original.refetch({ throwOnError: true });
      void navigate(runLink(result.run_id));
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (permitted && !run.isPending && !resume.isPending)
      run.mutate(new FormData(event.currentTarget));
  }

  const locked = !permitted || run.isPending || resume.isPending;
  const sessions = [...new Set(rows.map((item) => item.session_id))];
  return (
    <div className="dev4-debug">
      <section className="dev4-debug-input">
        <Panel title="运行输入">
          <form ref={form} onSubmit={submit}>
            <div className="dev4-inline-fields">
              <label className="field">
                <span>执行范围</span>
                <select
                  name="mode"
                  aria-label="执行范围"
                  defaultValue="schema"
                  disabled={locked}
                >
                  <option value="schema">规则与规范</option>
                  <option value="service" disabled={!hasWorkflow}>
                    完整服务链路
                  </option>
                </select>
              </label>
              <label className="field">
                <span>会话</span>
                <select name="session" aria-label="会话" disabled={locked}>
                  <option value="">新建会话</option>
                  {sessions.map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="field">
              <span>验收场景</span>
              <select name="scenario" aria-label="验收场景" disabled={locked}>
                <option value="standard">标准请求</option>
                <option value="missing_required">缺少必填字段</option>
                <option disabled>工具超时</option>
                <option disabled>组织越权</option>
                <option disabled>来源版本不一致</option>
                <option disabled>业务复核</option>
              </select>
            </label>
            <label className="field full">
              <span>输入 JSON</span>
              <textarea
                name="input"
                aria-label="输入 JSON"
                rows={16}
                spellCheck={false}
                defaultValue="{}"
                required
                disabled={locked}
              />
            </label>
            <label className="field">
              <span>运行前断点</span>
              <select disabled aria-label="运行前断点">
                <option>不设断点</option>
              </select>
            </label>
            <label className="dev4-file">
              {icon("paperclip")} 附件
              <input type="file" disabled aria-label="附件" multiple />
            </label>
            <div className="form-actions">
              <button
                className="button primary"
                type="submit"
                disabled={locked}
              >
                {run.isPending ? "正在运行" : "运行调试"}
              </button>
            </div>
            {!permitted && (
              <StatusPanel state="denied">当前应用缺少调试授权</StatusPanel>
            )}
            {run.error && <ErrorPanel error={run.error} />}
            {resume.error && <ErrorPanel error={resume.error} />}
          </form>
        </Panel>
      </section>
      <section className="dev4-debug-main">
        <Panel title="运行结果">
          {readOriginal && original.isPending && (
            <StatusPanel state="loading" />
          )}
          {readOriginal && original.isError && (
            <ErrorPanel error={original.error} />
          )}
          <RunResult
            item={selected}
            busy={locked}
            retry={() => {
              if (selected?.execution_state === "Running")
                resume.mutate(selected.run_id);
              else form.current?.requestSubmit();
            }}
          />
        </Panel>
        <Panel title="节点执行与变量">
          {selected ? (
            <div className="dev4-trace">
              <div className="dev4-trace-list">
                {activeNode ? (
                  steps.map((step, index) => {
                    const isActive = activeNode.node_id === step.node_id;
                    const kind = workflowNodes.find(
                      ([id]) => id === step.node_kind,
                    )?.[1];
                    return (
                      <button
                        type="button"
                        key={step.node_id}
                        className={isActive ? "active" : undefined}
                        aria-label={step.title}
                        aria-pressed={isActive}
                        onClick={() =>
                          void navigate(
                            runLink(selected.run_id, step.node_id),
                            { replace: true },
                          )
                        }
                      >
                        <span
                          className={`dev4-step ${stepTone[step.state]}`}
                          aria-hidden="true"
                        >
                          {index + 1}
                        </span>
                        <span>
                          <strong>{step.title}</strong>
                          <small>
                            {kind && `${kind} · `}
                            {step.elapsed_ms === null
                              ? "—"
                              : `${step.elapsed_ms} ms`}
                          </small>
                        </span>
                        <span className={`dev4-badge ${stepTone[step.state]}`}>
                          {stepStatus[step.state]}
                        </span>
                      </button>
                    );
                  })
                ) : (
                  <div>
                    <strong>输入规则校验</strong>
                    <small>{stepStatus[selected.execution_state]}</small>
                  </div>
                )}
              </div>
              <div className="dev4-node-detail">
                <h3>{activeNode?.title ?? "规则检查结果"}</h3>
                {(!activeNode || activeNode.state === "Failed") &&
                  selected.report.issues.length > 0 && (
                    <ul>
                      {selected.report.issues.map((issue, index) => (
                        <li key={index}>
                          <code>
                            {issue.path.length
                              ? issue.path.join(" / ")
                              : "根对象"}
                          </code>
                          {" · "}
                          {issue.keyword}
                        </li>
                      ))}
                    </ul>
                  )}
                {!activeNode && selected.report.issues.length === 0 && (
                  <p>字段校验通过。</p>
                )}
                {(!activeNode || activeNode.state === "Failed") &&
                  selected.report.truncated && <p>仅显示前 50 项规则问题。</p>}
                {activeNode && (
                  <>
                    <h4>输入</h4>
                    {activeNode.input ? (
                      <pre className="dev4-code">
                        {JSON.stringify(activeNode.input, null, 2)}
                      </pre>
                    ) : (
                      <p>暂无节点输入。</p>
                    )}
                    <h4>输出</h4>
                    {activeNode.output ? (
                      <pre className="dev4-code">
                        {JSON.stringify(activeNode.output, null, 2)}
                      </pre>
                    ) : (
                      <p>暂无节点输出。</p>
                    )}
                    {unknownCall && permitted && (
                      <OriginalModelReceipt
                        key={unknownCall}
                        api={api}
                        scope={{
                          applicationId: app,
                          runId: selected.run_id,
                          callId: unknownCall,
                        }}
                      />
                    )}
                  </>
                )}
              </div>
            </div>
          ) : (
            <p className="muted">尚无运行记录。</p>
          )}
        </Panel>
        <Panel title="会话运行记录">
          {permitted && history.isPending && <StatusPanel state="loading" />}
          {history.isError && <ErrorPanel error={history.error} />}
          <div className="table-wrap dev4-table">
            <table aria-label="会话运行记录">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>状态</th>
                  <th>输入版本</th>
                  <th>发起人</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => (
                  <tr key={item.run_id}>
                    <td>
                      <code>{item.run_id}</code>
                      <small>{item.session_id}</small>
                    </td>
                    <td>
                      {item.execution_state === "Succeeded"
                        ? "通过"
                        : stepStatus[item.execution_state]}
                    </td>
                    <td>r{item.report.application_revision}</td>
                    <td>{item.initiator_id}</td>
                    <td>
                      <Link className="text-button" to={runLink(item.run_id)}>
                        打开
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </section>
    </div>
  );
}

function projectDestination(
  project: ProjectView,
  application: ApplicationView,
) {
  return (
    "/D02?" +
    new URLSearchParams({
      project: project.project_id,
      application: application.application_id,
    })
  );
}

export default function ProjectDebugPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const navigate = useNavigate();
  const projectId = params.get("project") ?? "";
  const selectedApp = params.get("application");
  const query = useQuery({
    queryKey: resourceKey(context, "project-configuration", projectId),
    enabled: projectId.length > 0,
    queryFn: ({ signal }) =>
      loadProjectConfiguration(api, context, projectId, signal, false),
  });
  const application = selectedApp
    ? query.data?.applications.find(
        (item) => item.application_id === selectedApp,
      )
    : query.data?.applications[0];
  const project = query.data?.project;
  const source = "#D03?" + params;
  const header = (
    <PageHead
      title="调试工作台"
      breadcrumb={navigation?.breadcrumb ?? []}
      actions={
        <Link
          className="button"
          to={
            project && application
              ? projectDestination(project, application)
              : "/D01"
          }
        >
          返回
        </Link>
      }
    />
  );
  return (
    <div className="dev4">
      {header}
      {projectId && query.isPending && <StatusPanel state="loading" />}
      {query.isError && <ErrorPanel error={query.error} />}
      {(!projectId || (query.data && !application)) && (
        <StatusPanel state="empty">请从开发项目选择可读取的应用。</StatusPanel>
      )}
      {project && application && (
        <>
          <div className="dev4-context">
            <div className="dev4-context-title">
              <span className="icon-tile">{icon("workflow")}</span>
              <div>
                <strong>{project.name}</strong>
                <small>
                  {projectTypes[application.definition.kind]} · 草稿 r
                  {params.get("revision") ?? application.revision}
                </small>
              </div>
            </div>
            <div className="dev4-context-actions">
              <label>
                <span className="sr-only">当前开发项目</span>
                <select
                  aria-label="当前开发项目"
                  value={projectId}
                  onChange={(event) =>
                    void navigate(
                      "/D03?" +
                        new URLSearchParams({ project: event.target.value }),
                    )
                  }
                >
                  {query.data?.projects.map((option) => (
                    <option key={option.project_id} value={option.project_id}>
                      {option.name}
                    </option>
                  ))}
                </select>
              </label>
              <span className="dev4-badge">{projectStage(project)}</span>
              <Link
                className="button"
                to={projectRoute(
                  project,
                  "F02",
                  source,
                  application.application_id,
                )}
              >
                打开编排
              </Link>
              <Link
                className="button primary"
                to={projectRoute(project, "D04", source)}
              >
                发布核查
              </Link>
            </div>
          </div>
          <nav
            className="section-nav persistent-secondary nav7-secondary"
            aria-label="当前项目功能"
          >
            <Link
              className="section-link"
              to={projectDestination(project, application)}
            >
              配置与依赖
            </Link>
            <Link
              className="section-link"
              to={projectRoute(
                project,
                "F02",
                source,
                application.application_id,
              )}
            >
              构建
            </Link>
            <Link
              className="section-link selected"
              aria-current="page"
              to={"/D03?" + params}
            >
              调试
            </Link>
            <Link
              className="section-link"
              to={projectRoute(project, "J01", source)}
            >
              评估
            </Link>
            <Link
              className="section-link"
              to={projectRoute(project, "D08", source)}
            >
              发布与接入
            </Link>
            <Link
              className="section-link"
              to={projectRoute(project, "D05", source)}
            >
              版本
            </Link>
            <Link
              className="section-link"
              to={projectRoute(project, "D09", source)}
            >
              环境
            </Link>
          </nav>
          <DebugWorkbench
            key={application.application_id}
            api={api}
            context={context}
            params={params}
            application={application}
            permitted={
              query.data?.debuggable.has(application.application_id) ?? false
            }
          />
        </>
      )}
    </div>
  );
}
