import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import {ProjectTabs} from "../../shell/ProjectTabs";
import {evaluationOrigin} from "../../app/routes";
import {useSectionHref} from "../../app/section-route";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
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
import {
  getEvaluation,
  currentDirectoryProject,
  listPublishedAssets,
  loadProjectDirectory,
  projectConfigurationQuery,
  startEvaluation,
} from "../catalog/api";
import { listRuns } from "../runtime/api";
import {
  getEvaluationSnapshot,
  getQualityRevisionContent,
  idempotencyKey,
  listEvaluationSamples,
  listQualityRevisions,
  type VerificationItemState,
} from "./api";

const QUALITY_SECTIONS = [
  { id: "J01", label: "测试与评估" },
  { id: "J02", label: "评估样本集" },
  { id: "J03", label: "运行评估" },
  { id: "J04", label: "评估报告" },
  { id: "J05", label: "实验比较" },
  { id: "J06", label: "评分规则" },
  { id: "J07", label: "人工复核" },
  { id: "J08", label: "线上反馈" },
];

function EvaluationNavigation({id}: {id: string}) {
  const [params] = useSearchParams();
  const project = params.has("project") && evaluationOrigin(params) === "D01";
  return <>
    {project && <ProjectTabs id={id} params={params} />}
    <SectionNav label="评估栏目" items={project ? QUALITY_SECTIONS.map(item =>
      item.id === "J01" ? {...item,label:"评估总览"} : item) : QUALITY_SECTIONS} currentId={id} />
  </>;
}

function useEvaluationApplications(context: ScreenProps["context"], api: ScreenProps["api"]) {
  const [params] = useSearchParams();
  const project = params.get("project") ?? "";
  const application = params.get("application");
  const client = useQueryClient();
  const scoped = useQuery(projectConfigurationQuery(api, context, project));
  const directory = useQuery({
    queryKey: resourceKey(context, "quality-directory"),
    enabled: !project,
    queryFn: ({ signal }) => loadProjectDirectory(api, context, signal),
  });
  const dirQuery = project ? scoped : directory;
  const fromDirectory = context.screen_id === "J01" && project && scoped.isPending
    ? currentDirectoryProject(client, context, project) : undefined;
  const apps = (fromDirectory?.applications ?? dirQuery.data?.applications ?? []).filter(app => !project ||
    (app.project_id === project && (!application || app.application_id === application)));
  return {dirQuery, apps, project, projectName: scoped.data?.project.name ?? fromDirectory?.project.name};
}

function useQualityDirectory(context: ScreenProps["context"], api: ScreenProps["api"]) {
  const source = useEvaluationApplications(context, api);
  const datasetsQuery = useQuery({
    queryKey: resourceKey(context, "quality-datasets", source.project),
    staleTime: 15_000,
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATION_DATASET", signal, source.project),
  });
  const evaluatorsQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluators", source.project),
    staleTime: 15_000,
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATOR", signal, source.project),
  });
  return { ...source, datasetsQuery, evaluatorsQuery };
}

function useSelectedEvaluation(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  evalParam: string | null,
) {
  const { dirQuery, apps, project } = useEvaluationApplications(context, api);
  const evalRefs = apps.flatMap((app) =>
    app.evaluation_ref ? [{ appName: app.name, evalId: app.evaluation_ref }] : [],
  );
  const resolvedEvalId = evalParam || evalRefs[0]?.evalId || null;
  const evalQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluation", [project, resolvedEvalId]),
    enabled: Boolean(resolvedEvalId),
    queryFn: async ({ signal }) => {
      const record = await getEvaluation(api, resolvedEvalId!, signal);
      if (project && record.project_id !== project) throw new Error("所选评估记录属于其他项目");
      return record;
    },
  });
  return { dirQuery, evalRefs, evalQuery, resolvedEvalId };
}

export function EvaluationHubPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const scopedHref = useSectionHref();
  const { dirQuery, datasetsQuery, evaluatorsQuery, apps, project, projectName } = useQualityDirectory(context, api);
  const evaluatedApps = apps.filter((a) => Boolean(a.evaluation_ref));

  return (
    <>
      <PageHead
        title={project ? (projectName ? `${projectName} · 项目评估` : "项目评估") : "测试与评估"}
        actions={<ActionLink href="#J03" label="启动运行评估" kind="button primary" />}
      />
      <EvaluationNavigation id="J01" />

      {dirQuery.error && <ErrorPanel error={dirQuery.error} onRead={dirQuery.refetch} />}
      {datasetsQuery.error && <ErrorPanel error={datasetsQuery.error} onRead={datasetsQuery.refetch} />}
      {evaluatorsQuery.error && <ErrorPanel error={evaluatorsQuery.error} onRead={evaluatorsQuery.refetch} />}

      <Metrics
        items={[
          { label: "评估数据集版本", value: datasetsQuery.isSuccess ? String(datasetsQuery.data.items.length) : "—" },
          { label: "评分规则/评估器", value: evaluatorsQuery.isSuccess ? String(evaluatorsQuery.data.items.length) : "—" },
          { label: "已关联评估应用", value: dirQuery.isSuccess ? String(evaluatedApps.length) : "—" },
          { label: "候选应用总数", value: dirQuery.isSuccess ? String(apps.length) : "—" },
        ]}
      />

      <Panel title="应用与最近评估记录">
        {apps.length > 0 ? (
          <RecordTable
            columns={[
              { header: "应用名称" },
              { header: "类型" },
              { header: "应用状态", pill: true },
              { header: "评估版本/ID" },
              { header: "发布清单" },
            ]}
            rows={apps.map((app) => ({
              cells: [
                app.name,
                app.definition.kind,
                app.status,
                app.evaluation_ref ?? "未运行评估",
                app.release_pointer?.manifest_id ?? app.evaluation_manifest_id ?? "-",
              ],
              target: (app.evaluation_ref ? "/J04?" : "/J03?") + new URLSearchParams({
                project: app.project_id, application: app.application_id,
                ...(!project ? {evalFrom:"J01"} : {}),
                ...(app.evaluation_ref ? {evaluation:app.evaluation_ref} : {}),
              }),
            }))}
            target="J04"
            onOpen={(row) => {
              if (row.target) navigate(scopedHref("#"+row.target).slice(1));
            }}
          />
        ) : (
          dirQuery.isPending ? <StatusPanel state="loading" /> : !dirQuery.isError && <EmptyState
            title="暂无可评估应用"
            description="请先在智能体开发中配置应用并绑定评估清单。"
            onClear={() => dirQuery.refetch()}
          />
        )}
      </Panel>
    </>
  );
}

export function DatasetListPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scopedHref = useSectionHref();
  const project = params.get("project") ?? "";
  const revParam = params.get("revision");
  const datasetsQuery = useQuery({
    queryKey: resourceKey(context, "quality-datasets", revParam && project ? [project,revParam] : project),
    staleTime: 15_000,
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATION_DATASET", signal, project, revParam),
  });
  const items = datasetsQuery.data?.items ?? [];
  const activeRevisionId = revParam && project
    ? items.find(item => item.asset_revision_id === revParam)?.asset_revision_id
    : revParam || items[0]?.asset_revision_id;

  const contentQuery = useQuery({
    queryKey: resourceKey(context, "quality-dataset-content", activeRevisionId),
    enabled: Boolean(activeRevisionId),
    queryFn: ({ signal }) => getQualityRevisionContent(api, activeRevisionId!, signal),
  });

  return (
    <>
      <PageHead
        title="评估样本集"
        back={{ id: "J01", label: "测试与评估" }}
        actions={<ActionLink href={activeRevisionId ? "#/J03?datasetVersion="+encodeURIComponent(activeRevisionId) : "#J03"} label="使用样本集运行评估" kind="button primary" />}
      />
      <EvaluationNavigation id="J02" />
      {project && revParam && datasetsQuery.isSuccess && !activeRevisionId && <StatusPanel state="selection">请选择当前项目的数据集修订。</StatusPanel>}

      {datasetsQuery.error ? <ErrorPanel error={datasetsQuery.error} /> : null}

      <div className="configuration">
        <Panel title="已登记数据集版本">
          {items.length > 0 ? (
            <RecordTable
              columns={[
                { header: "修订ID" },
                { header: "版本号" },
                { header: "状态", pill: true },
                { header: "审核状态", pill: true },
              ]}
              rows={items.map((item) => ({
                cells: [
                  item.asset_revision_id.slice(0, 8),
                  item.revision,
                  item.status,
                  item.review_state,
                ],
                target: `/J02?revision=${encodeURIComponent(item.asset_revision_id)}`,
              }))}
              target="J02"
              onOpen={(row) => {
              if (row.target) navigate(scopedHref("#"+row.target).slice(1));
              }}
            />
          ) : (
            <p className="caption">当前组织暂未发布 EVALUATION_DATASET 资产修订。</p>
          )}
        </Panel>

        <Panel title="样本集固定定义与来源边界">
          {contentQuery.error ? <ErrorPanel error={contentQuery.error} /> : null}
          {contentQuery.data ? (
            <Facts
              fields={{
                修订版本: contentQuery.data.revision.revision,
                内容校验和: contentQuery.data.content.checksum,
                Schema参考: contentQuery.data.content.schema_ref,
                定义详情: JSON.stringify(contentQuery.data.content.content),
              }}
            />
          ) : (
            <p className="caption">请选择左侧数据集修订查看来源分区与通过阈值配置。</p>
          )}
        </Panel>
      </div>
    </>
  );
}

export function RunEvaluationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scopedHref = useSectionHref();
  const {dirQuery, apps: availableApps} = useEvaluationApplications(context, api);
  const apps = availableApps.filter(
    (app) => Boolean(app.evaluation_manifest_id || app.release_pointer?.manifest_id),
  );
  const [manifestId, setManifestId] = useState("");
  const selectedApp = manifestId ? apps.find(app =>
    (app.evaluation_manifest_id ?? app.release_pointer?.manifest_id) === manifestId) : apps[0];
  const activeManifest = selectedApp?.evaluation_manifest_id ?? selectedApp?.release_pointer?.manifest_id ?? "";
  const project = selectedApp?.project_id ?? params.get("project") ?? "";
  const datasetsQuery = useQuery({
    queryKey: resourceKey(context, "quality-published-datasets", project),
    enabled: Boolean(project),
    staleTime: 15_000,
    queryFn: ({ signal }) => listPublishedAssets(api, "EVALUATION_DATASET", signal, project),
  });
  const evaluatorsQuery = useQuery({
    queryKey: resourceKey(context, "quality-published-evaluators", project),
    enabled: Boolean(project),
    staleTime: 15_000,
    queryFn: ({ signal }) => listPublishedAssets(api, "EVALUATOR", signal, project),
  });

  const datasets = datasetsQuery.data ?? [];
  const evaluators = evaluatorsQuery.data ?? [];

  const [datasetVersion, setDatasetVersion] = useState(params.get("datasetVersion") ?? "");
  const [evaluatorVersion, setEvaluatorVersion] = useState(params.get("evaluatorVersion") ?? "");

  const activeDataset = datasetVersion
    ? datasets.find(item => item.asset_revision_id === datasetVersion)?.asset_revision_id ?? ""
    : datasets[0]?.asset_revision_id ?? "";
  const activeEvaluator = evaluatorVersion
    ? evaluators.find(item => item.asset_revision_id === evaluatorVersion)?.asset_revision_id ?? ""
    : evaluators[0]?.asset_revision_id ?? "";

  const startMutation = useMutation({
    mutationFn: () =>
      startEvaluation(
        api,
        {
          manifest_id: activeManifest,
          dataset_version: activeDataset,
          evaluator_version: activeEvaluator,
        },
        idempotencyKey("eval-start"),
        new AbortController().signal,
      ),
    onSuccess: (created) => {
      navigate(scopedHref(`#/J04?evaluation=${encodeURIComponent(created.evaluation_id)}`).slice(1));
    },
  });

  return (
    <>
      <PageHead
        title="运行评估"
        back={{ id: "J02", label: "评估样本集" }}
      />
      <EvaluationNavigation id="J03" />
      {datasetVersion && datasetsQuery.isSuccess && !activeDataset &&
        <StatusPanel state="selection">所选数据集版本未发布或不可用，请选择可用版本。</StatusPanel>}
      {evaluatorVersion && evaluatorsQuery.isSuccess && !activeEvaluator &&
        <StatusPanel state="selection">所选评分器版本未发布或不可用，请选择可用版本。</StatusPanel>}

      {dirQuery.error && <ErrorPanel error={dirQuery.error} onRead={dirQuery.refetch} />}
      {datasetsQuery.error && <ErrorPanel error={datasetsQuery.error} onRead={datasetsQuery.refetch} />}
      {evaluatorsQuery.error && <ErrorPanel error={evaluatorsQuery.error} onRead={evaluatorsQuery.refetch} />}

      <Panel title="固定配置与样本集发起评估">
        <form
          className="form-grid"
          onSubmit={(event) => {
            event.preventDefault();
            if (activeManifest && activeDataset && activeEvaluator) {
              startMutation.mutate();
            }
          }}
        >
          <label className="field field-full">
            <span>目标应用运行清单 (Manifest)</span>
            <select
              value={activeManifest}
              onChange={(e) => {
                setManifestId(e.target.value);
                setDatasetVersion("");
                setEvaluatorVersion("");
              }}
              required
            >
              {apps.map((app) => {
                const mId = app.evaluation_manifest_id ?? app.release_pointer?.manifest_id ?? "";
                return (
                  <option key={app.application_id} value={mId}>
                    {app.name} · {mId}
                  </option>
                );
              })}
            </select>
          </label>
          <label className="field">
            <span>已发布数据集修订</span>
            <select
              value={activeDataset}
              onChange={(e) => setDatasetVersion(e.target.value)}
              required
            >
              {datasets.map((ds) => (
                <option key={ds.asset_revision_id} value={ds.asset_revision_id}>
                  v{ds.revision} · {ds.asset_revision_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>已发布评分器修订</span>
            <select
              value={activeEvaluator}
              onChange={(e) => setEvaluatorVersion(e.target.value)}
              required
            >
              {evaluators.map((ev) => (
                <option key={ev.asset_revision_id} value={ev.asset_revision_id}>
                  v{ev.revision} · {ev.asset_revision_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <div className="form-actions">
            <button
              type="submit"
              className="button primary"
              disabled={
                startMutation.isPending || !activeManifest || !activeDataset || !activeEvaluator
              }
            >
              {startMutation.isPending ? "启动中..." : "固定配置快照并开始评估"}
            </button>
          </div>
        </form>
        {startMutation.error ? <ErrorPanel error={startMutation.error} /> : null}
      </Panel>
    </>
  );
}

export function EvaluationReportPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scopedHref = useSectionHref();
  const [stateFilter, setStateFilter] = useState(ALL_FILTER);
  const { evalRefs, evalQuery, resolvedEvalId } = useSelectedEvaluation(
    context,
    api,
    params.get("evaluation"),
  );
  const snapshotQuery = useQuery({
    queryKey: resourceKey(context, "quality-eval-snapshot", resolvedEvalId),
    enabled: Boolean(resolvedEvalId) && (!params.has("project") || evalQuery.isSuccess),
    queryFn: ({ signal }) => getEvaluationSnapshot(api, resolvedEvalId!, signal),
  });
  const samplesQuery = useQuery({
    queryKey: resourceKey(context, "quality-eval-samples", { resolvedEvalId, stateFilter }),
    enabled: Boolean(resolvedEvalId) && (!params.has("project") || evalQuery.isSuccess),
    queryFn: ({ signal }) =>
      listEvaluationSamples(
        api,
        resolvedEvalId!,
        signal,
        stateFilter === ALL_FILTER ? undefined : (stateFilter as VerificationItemState),
      ),
  });

  const evalView = evalQuery.data;
  const samples = samplesQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="评估报告"
        back={{ id: "J03", label: "运行评估" }}
        actions={
          <ActionLink href={resolvedEvalId ? "#/J05?baseline="+encodeURIComponent(resolvedEvalId) : "#J05"} label="实验比较" kind="button primary" />
        }
      />
      <EvaluationNavigation id="J04" />

      {evalRefs.length > 0 ? (
        <Panel title="切换评估任务">
          <label className="field">
            <span>评估记录</span>
            <select
              value={resolvedEvalId ?? ""}
              onChange={(e) => navigate(scopedHref(`#/J04?evaluation=${encodeURIComponent(e.target.value)}`).slice(1))}
            >
              {evalRefs.map((ref) => (
                <option key={ref.evalId} value={ref.evalId}>
                  {ref.appName} · {ref.evalId}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {evalQuery.error ? <ErrorPanel error={evalQuery.error} /> : null}

      {evalView ? (
        <>
          <Metrics
            items={[
              { label: "评估状态", value: evalView.state },
              { label: "评估结论", value: evalView.verdict },
              { label: "通过/原始分母", value: `${evalView.summary.passed_count} / ${evalView.summary.original_denominator}` },
              { label: "通过率", value: evalView.summary.passed_ratio === null ? "未计算" : `${(evalView.summary.passed_ratio * 100).toFixed(1)}%` },
            ]}
          />

          <Panel title="固定配置快照核对">
            <Facts
              fields={{
                评估编号: evalView.resource_id,
                配置快照引用: evalView.configuration_snapshot_ref,
                快照校验和: snapshotQuery.data?.snapshot_sha256 ?? "加载中",
                关联运行ID: evalView.run_id,
                审核状态: evalView.review_state,
              }}
            />
          </Panel>

          <Toolbar
            statuses={[ALL_FILTER, "Passed", "Failed", "PendingReview", "Blocked", "NOT_RUN"]}
            activeStatus={stateFilter}
            onStatusChange={setStateFilter}
            query=""
            onQueryChange={() => {}}
            onExport={() => samplesQuery.refetch()}
            exportLabel="刷新样本结果"
          />

          {samples.length > 0 ? (
            <RecordTable
              columns={[
                { header: "样本ID" },
                { header: "风险等级" },
                { header: "必测项" },
                { header: "结果状态", pill: true },
                { header: "得分" },
              ]}
              rows={samples.map((s) => ({
                cells: [
                  s.sample.sample_id.slice(0, 8),
                  s.sample.risk_class,
                  s.sample.required ? "必测" : "可选",
                  s.state,
                  s.score === null ? "未打分" : String(s.score),
                ],
              }))}
              target="J04"
            />
          ) : (
            <p className="caption">当前筛选条件下暂无样本明细。</p>
          )}
        </>
      ) : (
        <EmptyState
          title="尚未选定评估报告"
          description="请先从测试评估入口或运行评估发起一次正式评估。"
          onClear={() => navigate(scopedHref("#/J03").slice(1))}
        />
      )}
    </>
  );
}

export function ExperimentComparePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const {apps, project} = useEvaluationApplications(context, api);
  const evalRefs = apps.flatMap(app => app.evaluation_ref ? [{appName:app.name,evalId:app.evaluation_ref}] : []);
  const activeBase = params.get("baseline") ?? evalRefs[0]?.evalId ?? null;
  const activeCand = params.get("candidate") ?? evalRefs[1]?.evalId ?? evalRefs[0]?.evalId ?? null;
  const change = (name: string, value: string) => {
    const query = new URLSearchParams(params);
    query.set(name,value);
    navigate("/J05?"+query);
  };
  const read = async (id: string, signal: AbortSignal) => {
    const result = await getEvaluation(api,id,signal);
    if (project && result.project_id !== project) throw new Error("所选评估记录属于其他项目");
    return result;
  };

  const baseQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluation", [project, activeBase]),
    enabled: Boolean(activeBase),
    queryFn: ({ signal }) => read(activeBase!, signal),
  });
  const candQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluation", [project, activeCand]),
    enabled: Boolean(activeCand),
    queryFn: ({ signal }) => read(activeCand!, signal),
  });

  const base = baseQuery.data;
  const cand = candQuery.data;

  return (
    <>
      <PageHead
        title="实验比较"
        back={{ id: "J04", label: "评估报告" }}
      />
      <EvaluationNavigation id="J05" />
      {baseQuery.isError && <ErrorPanel error={baseQuery.error} onRead={baseQuery.refetch} />}
      {candQuery.isError && <ErrorPanel error={candQuery.error} onRead={candQuery.refetch} />}

      <Panel title="基线与候选实验对比选择">
        <div className="form-grid">
          <label className="field">
            <span>基线评估 (Baseline)</span>
            <select value={activeBase ?? ""} onChange={(e) => change("baseline",e.target.value)}>
              {evalRefs.map((ref) => (
                <option key={ref.evalId} value={ref.evalId}>
                  {ref.appName} · {ref.evalId.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>候选评估 (Candidate)</span>
            <select value={activeCand ?? ""} onChange={(e) => change("candidate",e.target.value)}>
              {evalRefs.map((ref) => (
                <option key={ref.evalId} value={ref.evalId}>
                  {ref.appName} · {ref.evalId.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </Panel>

      <div className="configuration">
        <Panel title="基线评估结论">
          {base ? (
            <Facts
              fields={{
                评估ID: base.resource_id,
                状态与结论: `${base.state} / ${base.verdict}`,
                原始分母: base.summary.original_denominator,
                通过率:
                  base.summary.passed_ratio === null
                    ? "未计算"
                    : `${(base.summary.passed_ratio * 100).toFixed(1)}%`,
                配置快照: base.configuration_snapshot_ref,
              }}
            />
          ) : (
            <p className="caption">暂无基线评估。</p>
          )}
        </Panel>
        <Panel title="候选评估结论与同口径核对">
          {cand ? (
            <Facts
              fields={{
                评估ID: cand.resource_id,
                状态与结论: `${cand.state} / ${cand.verdict}`,
                原始分母: cand.summary.original_denominator,
                通过率:
                  cand.summary.passed_ratio === null
                    ? "未计算"
                    : `${(cand.summary.passed_ratio * 100).toFixed(1)}%`,
                同分母比较状态:
                  base && cand.summary.original_denominator === base.summary.original_denominator
                    ? "分母一致（可比较）"
                    : "分母或配置不同（需固定样本集重测）",
              }}
            />
          ) : (
            <p className="caption">暂无候选评估。</p>
          )}
        </Panel>
      </div>
    </>
  );
}

export function ScoringRulesPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scopedHref = useSectionHref();
  const project = params.get("project") ?? "";
  const revParam = params.get("revision");
  const evalsQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluators", revParam && project ? [project,revParam] : project),
    staleTime: 15_000,
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATOR", signal, project, revParam),
  });
  const items = evalsQuery.data?.items ?? [];
  const activeRevisionId = revParam && project
    ? items.find(item => item.asset_revision_id === revParam)?.asset_revision_id
    : revParam || items[0]?.asset_revision_id;

  const contentQuery = useQuery({
    queryKey: resourceKey(context, "quality-scoring-content", activeRevisionId),
    enabled: Boolean(activeRevisionId),
    queryFn: ({ signal }) => getQualityRevisionContent(api, activeRevisionId!, signal),
  });

  return (
    <>
      <PageHead
        title="评分规则"
        back={{ id: "J01", label: "测试与评估" }}
      />
      <EvaluationNavigation id="J06" />
      {project && revParam && evalsQuery.isSuccess && !activeRevisionId && <StatusPanel state="selection">请选择当前项目的评分器修订。</StatusPanel>}

      {evalsQuery.error ? <ErrorPanel error={evalsQuery.error} /> : null}

      <div className="configuration">
        <Panel title="已登记评估器资产">
          {items.length > 0 ? (
            <RecordTable
              columns={[
                { header: "修订ID" },
                { header: "版本" },
                { header: "状态", pill: true },
                { header: "审核状态", pill: true },
              ]}
              rows={items.map((item) => ({
                cells: [
                  item.asset_revision_id.slice(0, 8),
                  item.revision,
                  item.status,
                  item.review_state,
                ],
                target: `/J06?revision=${encodeURIComponent(item.asset_revision_id)}`,
              }))}
              target="J06"
              onOpen={(row) => {
                if (row.target) navigate(scopedHref("#"+row.target).slice(1));
              }}
            />
          ) : (
            <p className="caption">暂无 EVALUATOR 资产。</p>
          )}
        </Panel>

        <Panel title="评分规则定义详情">
          {contentQuery.data ? (
            <Facts
              fields={{
                修订版本: contentQuery.data.revision.revision,
                校验和: contentQuery.data.content.checksum,
                规则载荷: JSON.stringify(contentQuery.data.content.content),
              }}
            />
          ) : (
            <p className="caption">选择左侧评分器以查看规则、代码或 LLM Judge 配置。</p>
          )}
        </Panel>
      </div>
    </>
  );
}

export function ManualReviewPage({ context, api, params }: ScreenProps) {
  const { evalRefs, evalQuery, resolvedEvalId } = useSelectedEvaluation(
    context,
    api,
    params.get("evaluation"),
  );
  const samplesQuery = useQuery({
    queryKey: resourceKey(context, "quality-manual-samples", resolvedEvalId),
    enabled: Boolean(resolvedEvalId) && (!params.has("project") || evalQuery.isSuccess),
    queryFn: ({ signal }) => listEvaluationSamples(api, resolvedEvalId!, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "quality-manual-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 15, project_id:params.get("project"), application_id:params.get("application") }),
  });

  const [selectedSampleId, setSelectedSampleId] = useState("");
  const [decisionNote, setDecisionNote] = useState("已核对模型答案与知识原文依据一致");
  const samples = samplesQuery.data?.items ?? [];
  const activeSample =
    samples.find((s) => s.sample.sample_id === selectedSampleId) ?? samples[0] ?? null;

  return (
    <>
      <PageHead
        title="人工复核"
        back={{ id: "J01", label: "测试与评估" }}
        actions={
          <ActionLink href="#B13" label="前往独立验收复核" kind="button" />
        }
      />
      <EvaluationNavigation id="J07" />

      {evalQuery.error ? <ErrorPanel error={evalQuery.error} /> : null}
      {samplesQuery.error ? <ErrorPanel error={samplesQuery.error} /> : null}

      <div className="configuration">
        <Panel title="待复核评估样本列表">
          {samples.length > 0 ? (
            <RecordTable
              columns={[
                { header: "样本ID" },
                { header: "业务规则预期" },
                { header: "回答类型" },
                { header: "当前状态", pill: true },
              ]}
              rows={samples.map((s) => ({
                cells: [
                  s.sample.sample_id.slice(0, 8),
                  s.sample.expected_business_rule,
                  s.response_kind,
                  s.state,
                ],
                record: s,
              }))}
              target="J07"
              onOpen={(row) => {
                const rec = row.record as { sample?: { sample_id?: string } } | undefined;
                if (rec?.sample?.sample_id) setSelectedSampleId(rec.sample.sample_id);
              }}
            />
          ) : (
            <p className="caption">
              暂无评估样本待标注。可选关联评估数：{evalRefs.length}，近期运行：{runsQuery.data?.items.length ?? 0}。
            </p>
          )}
        </Panel>

        <Panel title="证据依据与标注复核说明">
          {activeSample ? (
            <Facts
              fields={{
                样本编号: activeSample.sample.sample_id,
                来源版本: activeSample.sample.source_version,
                预期证据: activeSample.sample.expected_evidence_ids.join(", ") || "无",
                实际证据: activeSample.evidence_refs.join(", ") || "待补充",
                复核说明备注: decisionNote,
              }}
            />
          ) : (
            <p className="caption">选中样本后在此核验预期证据引用并衔接独立验收复核流程。</p>
          )}
          <label className="field">
            <span>人工核验笔记</span>
            <textarea
              rows={3}
              value={decisionNote}
              onChange={(e) => setDecisionNote(e.target.value)}
            />
          </label>
        </Panel>
      </div>
    </>
  );
}

export function OnlineFeedbackPage({ context, api, params }: ScreenProps) {
  const feedbackRulesQuery = useQuery({
    queryKey: resourceKey(context, "quality-feedback-rules"),
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATION_FEEDBACK_RULE", signal, params.get("project") ?? ""),
  });

  const rules = feedbackRulesQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="线上反馈"
        back={{ id: "J01", label: "测试与评估" }}
      />
      <EvaluationNavigation id="J08" />

      {feedbackRulesQuery.error ? <ErrorPanel error={feedbackRulesQuery.error} /> : null}

      <Panel
        title="线上评估回流规则"
        action={
          <ActionButton
            action="refresh-feedback-rules"
            label="刷新规则"
            onClick={() => feedbackRulesQuery.refetch()}
          />
        }
      >
        {rules.length > 0 ? (
          <RecordTable
            columns={[
              { header: "规则修订ID" },
              { header: "版本" },
              { header: "状态", pill: true },
              { header: "更新时间" },
            ]}
            rows={rules.map((r) => ({
              cells: [r.asset_revision_id.slice(0, 8), r.revision, r.status, r.updated_at],
            }))}
            target="J08"
          />
        ) : (
          <p className="caption">暂无 EVALUATION_FEEDBACK_RULE 资产修订。</p>
        )}
      </Panel>
    </>
  );
}
