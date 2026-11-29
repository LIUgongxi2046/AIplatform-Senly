import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type {
  ApplicationView,
  AssetRevisionPage,
  AssetRevisionView,
} from "@senly/contracts/catalog";
import type { ModelPage } from "@senly/contracts/capabilities";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey, sessionForView } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  ActionButton,
  ActionLink,
  ALL_FILTER,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import { validator } from "../../lib/schema";
import { getDataProcessingPolicy } from "../context/api";
import { modelPageValidator } from "../model_gateway/api";
import {
  createQualityAssetContent,
  getQualityRevisionContent,
} from "../quality/api";
import { listRuns, listTechnicalRuns, listTriggers } from "../runtime/api";
import { listApis, listMcpServices } from "../tooling/api";
import {
  exportWorkflowPackage,
  getApplicationWorkflow,
  listApplications,
  listSchemaDebug,
  loadProjectDirectory,
  publishApplication,
  readPublishedApplication,
  reviewApplication,
  scopeAllows,
  submitApplication,
} from "./api";
import {projectTabHref} from "../../app/routes";

function changeApplication(id: string, params: URLSearchParams, application: string) {
  const selected = new URLSearchParams(params);
  selected.set("application", application);
  return projectTabHref(id, selected);
}

const AGENT_DEV_SECTIONS = [
  { id: "D01", label: "开发项目" },
  { id: "D05", label: "版本管理" },
  { id: "D06", label: "智能体停用" },
  { id: "D07", label: "Prompt" },
  { id: "D09", label: "运行环境" },
  { id: "D10", label: "代码 Agent" },
  { id: "D12", label: "外部 Agent" },
  { id: "D13", label: "渠道与会话" },
  { id: "D14", label: "Chat SDK 嵌入" },
];

const WORKFLOW_DEV_SECTIONS = [
  { id: "F01", label: "工作流资产" },
  { id: "F02", label: "工作流画布" },
  { id: "F04", label: "流程验证与发布" },
  { id: "F06", label: "流程版本" },
  { id: "F14", label: "观测与追踪配置" },
];

const assetRevisionPageValidator = validator<AssetRevisionPage>(
  "urn:senly:lld:catalog:1.0.0",
  "AssetRevisionPage",
);
const assetRevisionViewValidator = validator<AssetRevisionView>(
  "urn:senly:lld:catalog:1.0.0",
  "AssetRevisionView",
);

function useDirectory(context: ScreenProps["context"], api: ScreenProps["api"]) {
  return useQuery({
    queryKey: resourceKey(context, "dev-project-directory"),
    queryFn: ({ signal }) => loadProjectDirectory(api, context, signal),
  });
}

function useSelectedApplication(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  appParam: string | null,
  kindFilter?: ApplicationView["definition"]["kind"][],
) {
  const dirQuery = useApplicationDirectory(context, api);
  const allApps = dirQuery.data ?? [];
  const filteredApps = kindFilter
    ? allApps.filter((a) => kindFilter.includes(a.definition.kind))
    : allApps;
  const candidateApps = filteredApps;
  const selectedApp = appParam
    ? allApps.find((app) => app.application_id === appParam) ?? null
    : candidateApps[0] ?? null;
  if (appParam && dirQuery.isSuccess && !selectedApp) {
    throw new Error("当前范围找不到所选应用，请返回开发项目重新选择。");
  }
  return { dirQuery, allApps, candidateApps, selectedApp };
}

function useApplicationDirectory(context: ScreenProps["context"], api: ScreenProps["api"]) {
  const [params] = useSearchParams();
  const project = params.get("project");
  return useQuery({
    queryKey: resourceKey(context, "dev-application-directory", project),
    queryFn: async ({ signal }) => {
      const session = await sessionForView(api, context, signal);
      if (!scopeAllows(session, context, context.organization_id, "application.read")) return [];
      return listApplications(api, signal, undefined, project);
    },
  });
}

export function AgentVersionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const dirQuery = useApplicationDirectory(context, api);
  const applicationId = params.get("application");
  const projectId = params.get("project");
  const apps = (dirQuery.data ?? []).filter(app =>
    (!applicationId || app.application_id === applicationId) && (!projectId || app.project_id === projectId));
  const scopedProject = projectId ?? (applicationId ? apps[0]?.project_id : null);
  const revisionsQuery = useQuery({
    queryKey: resourceKey(context, "dev-asset-revisions-all", [applicationId, scopedProject]),
    enabled: !applicationId || apps.length > 0,
    queryFn: ({ signal }) => {
      const query = new URLSearchParams({limit: "50"});
      if (scopedProject) query.set("project_id", scopedProject);
      return api.read("/api/v1/asset-revisions?" + query, assetRevisionPageValidator, signal);
    },
  });

  const revisions = revisionsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="版本管理"
        back={{ id: "D01", label: "开发项目" }}
        actions={
          <ActionLink href={`#/D06?${params}`} label="智能体停用控制" kind="button" />
        }
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D05" />

      {dirQuery.error ? <ErrorPanel error={dirQuery.error} /> : null}
      {revisionsQuery.error ? <ErrorPanel error={revisionsQuery.error} /> : null}

      <Panel title="应用与发布指针版本台账">
        {apps.length > 0 ? (
          <RecordTable
            columns={[
              { header: "应用名称" },
              { header: "类型" },
              { header: "草稿修订" },
              { header: "上线清单" },
              { header: "状态", pill: true },
            ]}
            rows={apps.map((app) => ({
              cells: [
                app.name,
                app.definition.kind,
                app.revision,
                app.release_pointer?.manifest_id ?? "未发布",
                app.status,
              ],
              target: `/D02?project=${encodeURIComponent(app.project_id)}&application=${encodeURIComponent(app.application_id)}`,
            }))}
            target="D02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">暂无应用版本记录。</p>
        )}
      </Panel>

      <Panel title="资产版本清单 (Asset Revisions)">
        {revisions.length > 0 ? (
          <RecordTable
            columns={[
              { header: "修订ID" },
              { header: "资产类型" },
              { header: "版本号" },
              { header: "状态", pill: true },
              { header: "审核状态", pill: true },
            ]}
            rows={revisions.map((rev) => ({
              cells: [
                rev.asset_revision_id.slice(0, 8),
                rev.kind,
                rev.revision,
                rev.status,
                rev.review_state,
              ],
              target: `/D06?${new URLSearchParams({...Object.fromEntries(params), revision: rev.asset_revision_id})}`,
            }))}
            target="D06"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">暂无已登记资产版本。</p>
        )}
      </Panel>
    </>
  );
}

export function AgentDisablePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const revParam = params.get("revision");
  const project = params.get("project");
  const application = params.get("application");

  const revisionsQuery = useQuery({
    queryKey: resourceKey(context, "dev-disable-revisions", [project, revParam]),
    queryFn: async ({ signal }) => {
      if (revParam && !project) {
        const revision = await api.read(`/api/v1/asset-revisions/${encodeURIComponent(revParam)}`, assetRevisionViewValidator, signal);
        if (revision.asset_revision_id !== revParam) throw new Error("修订编号与当前选择不一致");
        return [revision];
      }
      const query = new URLSearchParams({limit: "50"});
      if (project) query.set("project_id", project);
      const items: AssetRevisionView[] = [];
      let cursor: string | null = null;
      do {
        if (cursor) query.set("cursor", cursor);
        const result = await api.read("/api/v1/asset-revisions?" + query, assetRevisionPageValidator, signal);
        items.push(...result.items);
        cursor = result.next_cursor;
      } while (revParam && cursor && !items.some(item => item.asset_revision_id === revParam));
      return items;
    },
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "dev-disable-runs", [project, application]),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 15, project_id: project, application_id: application }),
  });

  const revisions = revisionsQuery.data ?? [];
  const selectedRev = revParam ? revisions.find(r => r.asset_revision_id === revParam) : revisions[0];

  const [reason, setReason] = useState("");
  const [snapshotRef, setSnapshotRef] = useState("");

  const disableMutation = useMutation({
    mutationFn: () =>
      api.writeVersioned(
        `/api/v1/asset-revisions/${encodeURIComponent(selectedRev!.asset_revision_id)}/disable`,
        {
          revision: selectedRev!.revision,
          reason: reason.trim(),
          effective_at: new Date().toISOString(),
          open_work_snapshot_ref: snapshotRef.trim(),
          handoff_ref: null,
        },
        `disable-${crypto.randomUUID()}`,
        selectedRev!.version,
        assetRevisionViewValidator,
        new AbortController().signal,
      ),
    onSuccess: () => revisionsQuery.refetch(),
  });

  return (
    <>
      <PageHead
        title="智能体停用"
        back={{ id: "D05", label: "版本管理" }}
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D06" />

      {revisionsQuery.isPending && <StatusPanel state="loading" />}
      {revisionsQuery.error && <ErrorPanel error={revisionsQuery.error} onRead={revisionsQuery.refetch} />}
      {runsQuery.error && <ErrorPanel error={runsQuery.error} onRead={runsQuery.refetch} />}

      {revisions.length > 0 ? (
        <Panel title="选择已发布资产修订">
          <label className="field">
            <span>目标修订</span>
            <select
              value={selectedRev?.asset_revision_id ?? ""}
              onChange={(e) =>
                navigate(`/D06?${new URLSearchParams({...Object.fromEntries(params), revision: e.target.value})}`)
              }
            >
              {revisions.map((item) => (
                <option key={item.asset_revision_id} value={item.asset_revision_id}>
                  {item.kind} · v{item.revision} ({item.status})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {selectedRev ? (
        <Panel title="在途影响核查与停用提交">
          <Facts
            fields={{
              修订ID: selectedRev.asset_revision_id,
              类型与版本: `${selectedRev.kind} · v${selectedRev.revision}`,
              当前状态: selectedRev.status,
              当前记录版本: selectedRev.version,
              当前页可见运行数: runsQuery.data ? String(runsQuery.data.items.length) : "—",
            }}
          />
          <form
            className="form-grid one-column"
            onSubmit={(event) => {
              event.preventDefault();
              disableMutation.mutate();
            }}
          >
            <label className="field">
              <span>在途工作快照引用 UUID</span>
              <input
                value={snapshotRef}
                onChange={(e) => setSnapshotRef(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>停用原因与接管说明</span>
              <textarea
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={disableMutation.isPending || selectedRev.status !== "Published"}
              >
                {selectedRev.status !== "Published"
                  ? "仅已发布修订可执行停用"
                  : disableMutation.isPending
                    ? "停用提交中..."
                    : "确认停用该修订"}
              </button>
            </div>
          </form>
          {disableMutation.error ? <ErrorPanel error={disableMutation.error} /> : null}
        </Panel>
      ) : revisionsQuery.isSuccess ? (
        <EmptyState
          title={revParam ? "当前项目中没有所选修订" : "暂无可停用的资产修订"}
          description="请从版本管理选择当前项目的资产修订。"
          onClear={() => revisionsQuery.refetch()}
        />
      ) : null}
    </>
  );
}

export function PromptEditorPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { selectedApp, candidateApps, dirQuery } = useSelectedApplication(
    context,
    api,
    params.get("application"),
    ["Prompt", "Chatflow", "Workflow"],
  );
  const workflowApp = selectedApp?.definition.workflow_revision_ref ? selectedApp : null;
  const workflow = useQuery({
    queryKey: resourceKey(context, "application-prompt-workflow", [workflowApp?.application_id, workflowApp?.revision]),
    enabled: !!workflowApp,
    queryFn: async ({ signal }) => {
      if (!workflowApp) throw new Error("缺少工作流应用");
      const result = await getApplicationWorkflow(api, workflowApp.application_id, signal, workflowApp.revision);
      if (result.workflow_revision_ref !== workflowApp.definition.workflow_revision_ref ||
          result.application_id !== workflowApp.application_id || result.application_revision !== workflowApp.revision)
        throw new Error("工作流修订与当前应用不一致");
      return result;
    },
  });
  const revisionsQuery = useQuery({
    queryKey: resourceKey(context, "prompt-asset-revisions"),
    enabled: !!selectedApp && !workflowApp,
    queryFn: ({ signal }) =>
      api.read("/api/v1/asset-revisions?limit=50", assetRevisionPageValidator, signal),
  });
  const firstRevId = revisionsQuery.data?.items[0]?.asset_revision_id ?? null;
  const contentQuery = useQuery({
    queryKey: resourceKey(context, "prompt-rev-content", firstRevId),
    enabled: Boolean(firstRevId),
    queryFn: ({ signal }) => getQualityRevisionContent(api, firstRevId!, signal),
  });

  const [systemPrompt, setSystemPrompt] = useState(
    "你是严谨的医药连锁企业AI助手，回答必须附带原始出处编号与合规提示，禁止捏造事实。",
  );
  const [schemaVersion, setSchemaVersion] = useState("1.0.0");

  const saveContentMutation = useMutation({
    mutationFn: () =>
      createQualityAssetContent(
        api,
        {
          kind: "PROMPT_TEMPLATE",
          schema_version: schemaVersion.trim(),
          content: {
            application_id: selectedApp?.application_id ?? null,
            system_prompt: systemPrompt.trim(),
          },
        },
        `prompt-content-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
  });

  if (dirQuery.isPending) return <StatusPanel state="loading" />;
  if (dirQuery.error) return <ErrorPanel error={dirQuery.error} onRead={dirQuery.refetch} />;
  if (!selectedApp) return <StatusPanel state="empty">
    <p>当前范围没有可编辑提示词的应用。</p>
    <ActionLink href="#D01" label="返回开发项目" kind="button" />
  </StatusPanel>;

  return (
    <>
      <PageHead
        title="Prompt"
        back={{ id: "D02", label: "项目配置" }}
        actions={
          selectedApp ? (
            <ActionLink
              href={`#D15?application=${encodeURIComponent(selectedApp.application_id)}`}
              label="Prompt与运行比较"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D07" />

      {candidateApps.length > 0 ? (
        <Panel title="选择关联应用">
          <label className="field">
            <span>应用</span>
            <select
              value={selectedApp?.application_id ?? ""}
              onChange={(e) =>
                navigate(changeApplication("D07", params, e.target.value))
              }
            >
              {candidateApps.map((app) => (
                <option key={app.application_id} value={app.application_id}>
                  {app.name} ({app.definition.kind} · rev {app.revision})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {workflowApp ? <Panel title={workflowApp.name + " · 工作流提示词"}>
        {workflow.isPending && <p role="status">正在读取工作流修订</p>}
        {workflow.isError && <ErrorPanel error={workflow.error} />}
        {workflow.data?.workflow?.nodes.filter(node => node.kind === "llm").map(node => (
          <section key={node.id} aria-label={node.title}>
            <h3>{node.title}</h3>
            <Facts fields={Object.entries({
              模型: node.configuration?.["模型"], 系统提示词: node.configuration?.System,
              用户输入: node.configuration?.User, 工作流修订: workflow.data.workflow_revision_ref,
            }).flatMap(([name, value]) => typeof value === "string" ? [{name, value}] : [])} />
          </section>
        ))}
        <ActionLink href={`#F02?${new URLSearchParams({project: workflowApp.project_id, application: workflowApp.application_id})}`}
          label="打开对应工作流" kind="button" />
      </Panel> : <div className="configuration">
        <Panel title="Prompt 模板内容登记">
          <form
            className="form-grid one-column"
            onSubmit={(event) => {
              event.preventDefault();
              saveContentMutation.mutate();
            }}
          >
            <label className="field">
              <span>模板 Schema 版本</span>
              <input
                value={schemaVersion}
                onChange={(e) => setSchemaVersion(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>系统提示词正文</span>
              <textarea
                rows={6}
                value={systemPrompt}
                onChange={(e) => setSystemPrompt(e.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={saveContentMutation.isPending}
              >
                {saveContentMutation.isPending ? "登记中..." : "保存不可变资产内容"}
              </button>
            </div>
          </form>
          {saveContentMutation.data ? (
            <Facts
              fields={{
                资产内容ID: saveContentMutation.data.content_id,
                内容校验和: saveContentMutation.data.checksum,
              }}
            />
          ) : null}
          {saveContentMutation.error ? <ErrorPanel error={saveContentMutation.error} /> : null}
        </Panel>

        <Panel title="当前应用推理策略与已登记内容">
          {selectedApp ? (
            <Facts
              fields={{
                应用名称: selectedApp.name,
                处理区域: selectedApp.definition.processing_region,
                配置修订: selectedApp.definition.configuration_revision_id,
                主模型引用:
                  selectedApp.definition.inference_policy?.primary_model.resource_id ??
                  "默认目录策略",
              }}
            />
          ) : null}
          {contentQuery.data ? (
            <Facts
              fields={{
                最新资产内容校验和: contentQuery.data.content.checksum,
                内容摘要: JSON.stringify(contentQuery.data.content.content).slice(0, 120),
              }}
            />
          ) : null}
        </Panel>
      </div>}
    </>
  );
}

export function PromptComparePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { candidateApps, selectedApp } = useSelectedApplication(
    context,
    api,
    params.get("application"),
  );

  const debugQuery = useQuery({
    queryKey: resourceKey(context, "prompt-compare-debugs", selectedApp?.application_id ?? null),
    enabled: Boolean(selectedApp),
    queryFn: ({ signal }) => listSchemaDebug(api, selectedApp!.application_id, signal, { limit: 20 }),
  });

  const runs = debugQuery.data?.items ?? [];
  const [leftRunId, setLeftRunId] = useState("");
  const [rightRunId, setRightRunId] = useState("");

  const leftRun =
    runs.find((r) => r.run_id === leftRunId) ?? runs[0] ?? null;
  const rightRun =
    runs.find((r) => r.run_id === rightRunId) ?? runs[1] ?? runs[0] ?? null;

  return (
    <>
      <PageHead
        title="Prompt与运行比较"
        back={{ id: "D07", label: "Prompt" }}
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D15" />

      {candidateApps.length > 0 ? (
        <Panel title="选择调试对比应用">
          <label className="field">
            <span>应用</span>
            <select
              value={selectedApp?.application_id ?? ""}
              onChange={(e) =>
                navigate(changeApplication("D15", params, e.target.value))
              }
            >
              {candidateApps.map((app) => (
                <option key={app.application_id} value={app.application_id}>
                  {app.name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {debugQuery.error ? <ErrorPanel error={debugQuery.error} /> : null}

      {runs.length > 0 ? (
        <>
          <Panel title="选择两次真实调试运行">
            <div className="form-grid">
              <label className="field">
                <span>基准运行 A</span>
                <select
                  value={leftRun?.run_id ?? ""}
                  onChange={(e) => setLeftRunId(e.target.value)}
                >
                  {runs.map((r) => (
                    <option key={r.run_id} value={r.run_id}>
                      {r.run_id.slice(0, 8)} · rev {r.report.application_revision} · {r.execution_state}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>对比运行 B</span>
                <select
                  value={rightRun?.run_id ?? ""}
                  onChange={(e) => setRightRunId(e.target.value)}
                >
                  {runs.map((r) => (
                    <option key={r.run_id} value={r.run_id}>
                      {r.run_id.slice(0, 8)} · rev {r.report.application_revision} · {r.execution_state}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </Panel>

          <div className="configuration">
            <Panel title="运行 A 报告">
              {leftRun ? (
                <Facts
                  fields={{
                    运行ID: leftRun.run_id,
                    修订号: leftRun.report.application_revision,
                    执行状态: leftRun.execution_state,
                    校验结果: leftRun.report.passed ? "通过" : "未通过",
                    配置校验和: leftRun.report.configuration_checksum,
                  }}
                />
              ) : null}
            </Panel>
            <Panel title="运行 B 报告">
              {rightRun ? (
                <Facts
                  fields={{
                    运行ID: rightRun.run_id,
                    修订号: rightRun.report.application_revision,
                    执行状态: rightRun.execution_state,
                    校验结果: rightRun.report.passed ? "通过" : "未通过",
                    配置校验和: rightRun.report.configuration_checksum,
                  }}
                />
              ) : null}
            </Panel>
          </div>
        </>
      ) : (
        <EmptyState
          title="暂无可比较的调试运行记录"
          description="请先在项目调试页面发起至少一次运行后再对比。"
          onClear={() => debugQuery.refetch()}
        />
      )}
    </>
  );
}

export function RuntimeEnvironmentPage({ context, api, params }: ScreenProps) {
  const dirQuery = useDirectory(context, api);
  const policyQuery = useQuery({
    queryKey: resourceKey(context, "dev-runtime-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });
  const modelsQuery = useQuery({
    queryKey: resourceKey(context, "dev-runtime-models"),
    queryFn: ({ signal }) =>
      api.read("/api/v1/models?limit=50", modelPageValidator, signal) as Promise<ModelPage>,
  });

  const project = params.get("project");
  const projects = (dirQuery.data?.projects ?? []).filter(item => !project || item.project_id === project);
  const models = modelsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="运行环境"
        back={{ id: "D01", label: "开发项目" }}
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D09" />

      {policyQuery.error ? <ErrorPanel error={policyQuery.error} /> : null}
      {modelsQuery.error ? <ErrorPanel error={modelsQuery.error} /> : null}

      {policyQuery.data ? (
        <Panel title="组织默认运行区域与合规约束">
          <Facts
            fields={{
              处理区域: policyQuery.data.processing_region,
              默认服务提供方: policyQuery.data.provider,
              任务保留规则: policyQuery.data.task_retention,
              审计保留规则: policyQuery.data.audit_retention,
              区域政策版本: policyQuery.data.region_policy_version,
            }}
          />
        </Panel>
      ) : null}

      <Panel title="项目环境隔离与模型可用状态">
        {projects.length > 0 ? (
          <RecordTable
            columns={[
              { header: "项目名称" },
              { header: "处理区域" },
              { header: "预算范围ID" },
              { header: "研发阶段", pill: true },
            ]}
            rows={projects.map((p) => ({
              cells: [
                p.name,
                p.definition.processing_region,
                p.definition.budget_scope_id.slice(0, 8),
                p.development_state ?? p.status,
              ],
            }))}
            target="D02"
          />
        ) : null}
        {models.length > 0 ? (
          <RecordTable
            columns={[
              { header: "模型名称" },
              { header: "提供商" },
              { header: "验证状态", pill: true },
              { header: "运行状态", pill: true },
            ]}
            rows={models.map((m) => ({
              cells: [m.name, m.definition.provider, m.verification_state, m.status],
            }))}
            target="M01"
          />
        ) : null}
      </Panel>
    </>
  );
}

export function CodeAgentPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const { allApps, dirQuery } = useSelectedApplication(context, api, null);
  const codeApps = allApps.filter((app) => app.definition.kind === "CodeAgent");
  const firstCodeApp = codeApps[0] ?? null;

  const debugQuery = useQuery({
    queryKey: resourceKey(context, "code-agent-debugs", firstCodeApp?.application_id ?? null),
    enabled: Boolean(firstCodeApp),
    queryFn: ({ signal }) =>
      listSchemaDebug(api, firstCodeApp!.application_id, signal, { limit: 10 }),
  });

  return (
    <>
      <PageHead
        title="代码 Agent"
        back={{ id: "D01", label: "开发项目" }}
        actions={
          firstCodeApp ? (
            <ActionLink
              href={`#D03?project=${encodeURIComponent(firstCodeApp.project_id)}&application=${encodeURIComponent(firstCodeApp.application_id)}`}
              label="进入沙箱调试"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D10" />

      {dirQuery.error ? <ErrorPanel error={dirQuery.error} /> : null}

      <Panel title="CodeAgent 受控执行边界与目录">
        {codeApps.length > 0 ? (
          <RecordTable
            columns={[
              { header: "应用名称" },
              { header: "处理区域" },
              { header: "状态", pill: true },
              { header: "修订" },
            ]}
            rows={codeApps.map((app) => ({
              cells: [app.name, app.definition.processing_region, app.status, app.revision],
              target: `/D03?project=${encodeURIComponent(app.project_id)}&application=${encodeURIComponent(app.application_id)}`,
            }))}
            target="D03"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无 CodeAgent 类型应用"
            description="可在开发项目中新建 kind=CodeAgent 的受控代码助手。"
            onClear={() => navigate("/D01")}
          />
        )}
        <Facts
          fields={{
            最近调试运行数: String(debugQuery.data?.items.length ?? 0),
            隔离要求: "禁止直接在宿主机执行非授权脚本，工具写操作需经过 CP03 门禁",
          }}
        />
      </Panel>
    </>
  );
}

export function ExternalAgentPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const { allApps, dirQuery } = useSelectedApplication(context, api, null);
  const externalApps = allApps.filter((app) => app.definition.kind === "ExternalAgent");
  const apisQuery = useQuery({
    queryKey: resourceKey(context, "ext-agent-apis"),
    queryFn: ({ signal }) => listApis(api, signal, { direction: "Enterprise" }),
  });
  const mcpQuery = useQuery({
    queryKey: resourceKey(context, "ext-agent-mcp"),
    queryFn: ({ signal }) => listMcpServices(api, signal),
  });

  return (
    <>
      <PageHead
        title="外部 Agent 与 A2A"
        back={{ id: "D01", label: "开发项目" }}
        actions={
          <ActionLink href="#T11" label="管理外部连接接口" kind="button" />
        }
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D12" />

      {dirQuery.error ? <ErrorPanel error={dirQuery.error} /> : null}
      {apisQuery.error ? <ErrorPanel error={apisQuery.error} /> : null}

      <Panel title="ExternalAgent 目录">
        {externalApps.length > 0 ? (
          <RecordTable
            columns={[
              { header: "应用名称" },
              { header: "区域" },
              { header: "状态", pill: true },
              { header: "修订" },
            ]}
            rows={externalApps.map((app) => ({
              cells: [app.name, app.definition.processing_region, app.status, app.revision],
              target: `/D02?project=${encodeURIComponent(app.project_id)}&application=${encodeURIComponent(app.application_id)}`,
            }))}
            target="D02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">当前组织暂无独立登记的 ExternalAgent 应用。</p>
        )}
      </Panel>

      <div className="configuration">
        <Panel title="已登记企业外连 API">
          <Facts fields={{ 接口总数: String(apisQuery.data?.items.length ?? 0) }} />
        </Panel>
        <Panel title="可用受控 MCP 服务">
          <Facts fields={{ MCP服务数: String(mcpQuery.data?.length ?? 0) }} />
        </Panel>
      </div>
    </>
  );
}

export function ChannelSessionPage({ context, api, params }: ScreenProps) {
  const project = params.get("project"), application = params.get("application");
  const publishedQuery = useQuery({
    queryKey: resourceKey(context, "channel-published-apps"),
    queryFn: ({ signal }) => listApplications(api, signal, "Published", project),
  });
  const triggersQuery = useQuery({
    queryKey: resourceKey(context, "channel-triggers"),
    queryFn: ({ signal }) => listTriggers(api, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "channel-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 15, project_id:project, application_id:application }),
  });

  const apps = (publishedQuery.data ?? []).filter(item => !application || item.application_id === application);
  const triggers = (triggersQuery.data?.items ?? []).filter(item =>
    !project || apps.some(app => app.application_id === item.application_id));

  return (
    <>
      <PageHead
        title="渠道与会话"
        back={{ id: "D01", label: "开发项目" }}
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D13" />

      {publishedQuery.error && <ErrorPanel error={publishedQuery.error} onRead={publishedQuery.refetch} />}
      {triggersQuery.error && <ErrorPanel error={triggersQuery.error} onRead={triggersQuery.refetch} />}
      {runsQuery.error && <ErrorPanel error={runsQuery.error} onRead={runsQuery.refetch} />}
      {(publishedQuery.isPending || triggersQuery.isPending || runsQuery.isPending) &&
        <StatusPanel state="loading" title="正在读取渠道与运行记录" />}

      <Metrics
        items={[
          { label: "已发布渠道应用", value: publishedQuery.isSuccess ? String(apps.length) : "—" },
          { label: "Webhook/定时触发器", value: triggersQuery.isSuccess ? String(triggers.length) : "—" },
          { label: "近期会话运行", value: runsQuery.isSuccess ? String(runsQuery.data.items.length) : "—" },
          { label: "回调安全边界", value: "受控范围验证" },
        ]}
      />

      <Panel title="渠道接入清单">
        {apps.length > 0 ? (
          <RecordTable
            columns={[
              { header: "应用名称" },
              { header: "类型" },
              { header: "绑定渠道数" },
              { header: "在线状态", pill: true },
            ]}
            rows={apps.map((app) => ({
              cells: [
                app.name,
                app.definition.kind,
                app.definition.channel_config_refs.length,
                app.release_pointer?.status ?? app.status,
              ],
            }))}
            target="D14"
          />
        ) : publishedQuery.isSuccess ? (
          <p className="caption">暂无已发布渠道应用。</p>
        ) : null}
      </Panel>
    </>
  );
}

export function ChatSdkEmbedPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const appParam = params.get("application");
  const publishedQuery = useQuery({
    queryKey: resourceKey(context, "sdk-published-apps"),
    queryFn: ({ signal }) => listApplications(api, signal, "Published", params.get("project")),
  });
  const apps = publishedQuery.data ?? [];
  const selectedId = appParam ? apps.find(item => item.application_id === appParam)?.application_id : apps[0]?.application_id;

  const detailQuery = useQuery({
    queryKey: resourceKey(context, "sdk-published-detail", selectedId),
    enabled: Boolean(selectedId),
    queryFn: ({ signal }) => readPublishedApplication(api, selectedId!, signal),
  });

  const app = detailQuery.data;
  const manifestId = app?.release_pointer?.manifest_id ?? app?.evaluation_manifest_id ?? "";

  return (
    <>
      <PageHead
        title="Chat SDK 嵌入"
        back={{ id: "D13", label: "渠道与会话" }}
      />
      <SectionNav items={AGENT_DEV_SECTIONS} currentId="D14" />

      {publishedQuery.error ? <ErrorPanel error={publishedQuery.error} /> : null}
      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {apps.length > 0 ? (
        <Panel title="选择已发布应用获取 SDK 嵌入参数">
          <label className="field">
            <span>已发布应用</span>
            <select
              value={selectedId ?? ""}
              onChange={(e) =>
                navigate(changeApplication("D14", params, e.target.value))
              }
            >
              {apps.map((item) => (
                <option key={item.application_id} value={item.application_id}>
                  {item.name} ({item.definition.kind})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {app ? (
        <Panel title="受控身份嵌入配置与标准 Run 入口">
          <Facts
            fields={{
              应用编号: app.application_id,
              清单编号: manifestId || "待发布指针生效",
              SDK兼容性引用: app.definition.sdk_compatibility_ref,
              发布版本号: app.release_pointer?.version ?? app.revision,
              标准创建运行接口: "POST /api/v1/runs",
              安全提示: "客户端不持有模型供应商密钥，凭可信范围会话访问",
            }}
          />
          <label className="field field-full">
            <span>标准请求体结构示例</span>
            <textarea
              rows={8}
              readOnly
              value={JSON.stringify(
                {
                  application_id: app.application_id,
                  manifest_id: manifestId,
                  input: { text: "", resource_ids: [], variables: {} },
                  purpose: app.definition.purpose,
                },
                null,
                2,
              )}
            />
          </label>
        </Panel>
      ) : (
        <EmptyState
          title="暂无可嵌入的已发布应用"
          description="请先完成应用评估与签核发布流程。"
          onClear={() => navigate("/D04")}
        />
      )}
    </>
  );
}

export function WorkflowAssetsPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [searchText, setSearchText] = useState("");
  const [statusFilter, setStatusFilter] = useState(ALL_FILTER);
  const dirQuery = useApplicationDirectory(context, api);

  const workflowApps = (dirQuery.data ?? []).filter((app) => {
    const isWorkflow = app.definition.kind === "Workflow" || app.definition.kind === "Chatflow";
    if (!isWorkflow) return false;
    if (statusFilter !== ALL_FILTER && app.status !== statusFilter) return false;
    if (searchText.trim()) {
      return app.name.toLowerCase().includes(searchText.trim().toLowerCase());
    }
    return true;
  });

  return (
    <>
      <PageHead
        title="工作流资产"
        actions={<ActionLink href="#D01" label="在项目中新建工作流" kind="button primary" />}
      />
      <SectionNav items={WORKFLOW_DEV_SECTIONS} currentId="F01" />

      <Toolbar
        statuses={[ALL_FILTER, "Draft", "Validating", "ReviewPending", "Published", "Disabled"]}
        activeStatus={statusFilter}
        onStatusChange={setStatusFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => dirQuery.refetch()}
        exportLabel="刷新列表"
        searchPlaceholder="搜索工作流或对话流名称"
      />

      {dirQuery.error ? <ErrorPanel error={dirQuery.error} /> : null}

      {dirQuery.isPending ? <StatusPanel state="loading" /> : dirQuery.isError ? null : workflowApps.length > 0 ? (
        <RecordTable
          columns={[
            { header: "工作流名称" },
            { header: "模式" },
            { header: "当前修订" },
            { header: "发布状态", pill: true },
            { header: "审核状态", pill: true },
          ]}
          rows={workflowApps.map((app) => ({
            cells: [
              app.name,
              app.definition.kind,
              app.revision,
              app.status,
              app.review_state,
            ],
            target: `/F02?project=${encodeURIComponent(app.project_id)}&application=${encodeURIComponent(app.application_id)}`,
          }))}
          target="F02"
          onOpen={(row) => {
            if (row.target) navigate(row.target);
          }}
        />
      ) : (
        <EmptyState
          title="暂无匹配的工作流资产"
          description="请调整状态筛选或前往开发项目新增 Workflow / Chatflow。"
          onClear={() => {
            setStatusFilter(ALL_FILTER);
            setSearchText("");
          }}
        />
      )}
    </>
  );
}

export function WorkflowValidatePublishPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { selectedApp, candidateApps, dirQuery } = useSelectedApplication(
    context,
    api,
    params.get("application"),
    ["Workflow", "Chatflow"],
  );
  const workflowQuery = useQuery({
    queryKey: resourceKey(context, "wf-validate-detail", selectedApp?.application_id ?? null),
    enabled: Boolean(selectedApp),
    queryFn: ({ signal }) => getApplicationWorkflow(api, selectedApp!.application_id, signal),
  });

  const [reason, setReason] = useState("已完成节点结构、依赖版本与安全边界验证");

  const submitMutation = useMutation({
    mutationFn: () =>
      submitApplication(
        api,
        selectedApp!,
        {
          revision: selectedApp!.revision,
          reason: reason.trim(),
          evaluation_ref: selectedApp!.evaluation_ref,
          dependency_versions: selectedApp!.definition.dependency_versions,
        },
        `wf-submit-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: () => dirQuery.refetch(),
  });

  const reviewMutation = useMutation({
    mutationFn: () =>
      reviewApplication(
        api,
        selectedApp!,
        {
          revision: selectedApp!.revision,
          reason: reason.trim(),
          evaluation_ref: selectedApp!.evaluation_ref ?? "",
          decision: "APPROVE",
          evidence_refs: [selectedApp!.evaluation_ref ?? selectedApp!.application_id],
        },
        `wf-review-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: () => dirQuery.refetch(),
  });

  const publishMutation = useMutation({
    mutationFn: () =>
      publishApplication(
        api,
        selectedApp!,
        {
          application_id: selectedApp!.application_id,
          revision: selectedApp!.revision,
          evaluation_id: selectedApp!.evaluation_ref ?? "",
          dependency_versions: selectedApp!.definition.dependency_versions,
          review_ref: selectedApp!.review_ref ?? "",
          reason: reason.trim(),
        },
        `wf-publish-${crypto.randomUUID()}`,
        new AbortController().signal,
      ),
    onSuccess: () => dirQuery.refetch(),
  });

  const wf = workflowQuery.data;

  return (
    <>
      <PageHead
        title="流程验证与发布"
        back={{ id: "F01", label: "工作流资产" }}
        actions={
          selectedApp ? (
            <ActionLink
              href={`#D04?project=${encodeURIComponent(selectedApp.project_id)}&application=${encodeURIComponent(selectedApp.application_id)}`}
              label="打开完整发布台"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={WORKFLOW_DEV_SECTIONS} currentId="F04" />

      {candidateApps.length > 0 ? (
        <Panel title="选择待验证工作流">
          <label className="field">
            <span>工作流应用</span>
            <select
              value={selectedApp?.application_id ?? ""}
              onChange={(e) =>
                navigate(changeApplication("F04", params, e.target.value))
              }
            >
              {candidateApps.map((app) => (
                <option key={app.application_id} value={app.application_id}>
                  {app.name} ({app.status} · 审核:{app.review_state})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {workflowQuery.error ? <ErrorPanel error={workflowQuery.error} /> : null}

      {selectedApp && wf ? (
        <Panel title="流程拓扑门禁与发布状态机">
          <Facts
            fields={{
              应用名称: selectedApp.name,
              流程模式: wf.mode,
              节点数量: String(wf.workflow?.nodes.length ?? 0),
              连线数量: String(wf.workflow?.edges.length ?? 0),
              工作流校验和: wf.checksum ?? "待生成",
              评估引用: selectedApp.evaluation_ref ?? "未绑定评估",
              签核引用: selectedApp.review_ref ?? "待签核",
              当前状态: `${selectedApp.status} / ${selectedApp.review_state}`,
            }}
          />
          <label className="field field-full">
            <span>验证/发布意见</span>
            <input value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="form-actions">
            <ActionButton
              action="wf-submit"
              label={submitMutation.isPending ? "提交中..." : "提交审核"}
              onClick={() => submitMutation.mutate()}
            />
            <ActionButton
              action="wf-review"
              label={reviewMutation.isPending ? "签核中..." : "独立审核通过"}
              onClick={() => reviewMutation.mutate()}
            />
            <ActionButton
              action="wf-publish"
              label={publishMutation.isPending ? "发布中..." : "正式发布上线"}
              primary
              onClick={() => publishMutation.mutate()}
            />
          </div>
          {submitMutation.error ? <ErrorPanel error={submitMutation.error} /> : null}
          {reviewMutation.error ? <ErrorPanel error={reviewMutation.error} /> : null}
          {publishMutation.error ? <ErrorPanel error={publishMutation.error} /> : null}
        </Panel>
      ) : null}
    </>
  );
}

export function WorkflowVersionPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { selectedApp, candidateApps } = useSelectedApplication(
    context,
    api,
    params.get("application"),
    ["Workflow", "Chatflow"],
  );
  const wfQuery = useQuery({
    queryKey: resourceKey(context, "wf-version-view", selectedApp?.application_id ?? null),
    enabled: Boolean(selectedApp),
    queryFn: ({ signal }) => getApplicationWorkflow(api, selectedApp!.application_id, signal),
  });
  const pkgQuery = useQuery({
    queryKey: resourceKey(
      context,
      "wf-version-package",
      selectedApp ? `${selectedApp.application_id}:${selectedApp.revision}` : null,
    ),
    enabled: Boolean(selectedApp),
    queryFn: async ({ signal }) => {
      const session = await sessionForView(api, context, signal);
      if (!scopeAllows(session, context, selectedApp!.application_id, "application.export")) return null;
      return exportWorkflowPackage(api, selectedApp!.application_id, selectedApp!.revision, signal);
    },
  });

  return (
    <>
      <PageHead
        title="流程版本"
        back={{ id: "F01", label: "工作流资产" }}
      />
      <SectionNav items={WORKFLOW_DEV_SECTIONS} currentId="F06" />

      {candidateApps.length > 0 ? (
        <Panel title="选择工作流">
          <label className="field">
            <span>工作流应用</span>
            <select
              value={selectedApp?.application_id ?? ""}
              onChange={(e) =>
                navigate(changeApplication("F06", params, e.target.value))
              }
            >
              {candidateApps.map((app) => (
                <option key={app.application_id} value={app.application_id}>
                  {app.name} (rev {app.revision})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {wfQuery.isLoading && <StatusPanel state="loading" />}
      {wfQuery.error && <ErrorPanel error={wfQuery.error} onRead={wfQuery.refetch} />}
      {pkgQuery.error && <ErrorPanel error={pkgQuery.error} onRead={pkgQuery.refetch} />}

      {wfQuery.data ? (
        <Panel title="工作流版本与标准包定义">
          <Facts
            fields={{
              应用修订号: wfQuery.data.application_revision,
              工作流版本引用: wfQuery.data.workflow_revision_ref ?? "未绑定资产版本",
              资产版本号: wfQuery.data.asset_revision ?? "-",
              工作流校验和: wfQuery.data.checksum ?? "-",
              导出包格式版本: pkgQuery.data ? `${pkgQuery.data.kind} v${pkgQuery.data.version}` :
                pkgQuery.isLoading ? "正在读取" : pkgQuery.data === null ? "需要应用导出权限" : "未取得",
              包含依赖数: pkgQuery.data ? String(pkgQuery.data.workflow.dependencies.length) : "—",
            }}
          />
          {pkgQuery.data ? (
            <label className="field field-full">
              <span>工作流版本包快照 (JSON)</span>
              <textarea
                rows={10}
                readOnly
                value={JSON.stringify(pkgQuery.data, null, 2)}
              />
            </label>
          ) : null}
        </Panel>
      ) : null}
    </>
  );
}

export function WorkflowObservabilityConfigPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { selectedApp, candidateApps } = useSelectedApplication(
    context,
    api,
    params.get("application"),
    ["Workflow", "Chatflow"],
  );
  const triggersQuery = useQuery({
    queryKey: resourceKey(context, "wf-obs-triggers"),
    queryFn: ({ signal }) => listTriggers(api, signal),
  });
  const techRunsQuery = useQuery({
    queryKey: resourceKey(context, "wf-obs-tech-runs", selectedApp?.project_id ?? null),
    queryFn: ({ signal }) =>
      listTechnicalRuns(api, signal, {
        project_id: selectedApp?.project_id ?? null,
        kind: null,
        execution_state: null,
        search: null,
        search_ref: [],
        cursor: null,
      }),
  });

  const matchingTriggers = (triggersQuery.data?.items ?? []).filter(
    (t) => !selectedApp || t.application_id === selectedApp.application_id,
  );
  const techRuns = techRunsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="观测与追踪配置"
        back={{ id: "F01", label: "工作流资产" }}
        actions={<ActionLink href="#V02" label="打开链路查询" kind="button primary" />}
      />
      <SectionNav items={WORKFLOW_DEV_SECTIONS} currentId="F14" />

      {candidateApps.length > 0 ? (
        <Panel title="选择工作流">
          <label className="field">
            <span>工作流应用</span>
            <select
              value={selectedApp?.application_id ?? ""}
              onChange={(e) =>
                navigate(changeApplication("F14", params, e.target.value))
              }
            >
              {candidateApps.map((app) => (
                <option key={app.application_id} value={app.application_id}>
                  {app.name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <Panel title="OpenTelemetry / Span 采样与触发器绑定">
        <Facts
          fields={{
            应用编号: selectedApp?.application_id ?? "全部",
            关联定时触发器: String(matchingTriggers.length),
            历史追踪运行数: String(techRuns.length),
            Trace记录策略: "Run -> Step -> Call (CP01/CP03) 全链路持久化记录，敏感正文脱敏且不写入普通日志",
          }}
        />
        {techRuns.length > 0 ? (
          <RecordTable
            columns={[
              { header: "运行ID" },
              { header: "类型" },
              { header: "执行状态", pill: true },
              { header: "工作流修订" },
            ]}
            rows={techRuns.map((item) => ({
              cells: [
                item.run_id,
                item.kind,
                item.execution_state,
                item.workflow_revision_id ?? "-",
              ],
              target: `/V02?run=${encodeURIComponent(item.run_id)}`,
            }))}
            target="V02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">当前工作流尚无技术追踪运行记录。</p>
        )}
      </Panel>
    </>
  );
}
