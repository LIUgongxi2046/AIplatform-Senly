import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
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
  listPublishedAssets,
  loadProjectDirectory,
  startEvaluation,
} from "../catalog/api";
import { listNotifications, listRuns } from "../runtime/api";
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

function useQualityDirectory(context: ScreenProps["context"], api: ScreenProps["api"]) {
  const dirQuery = useQuery({
    queryKey: resourceKey(context, "quality-directory"),
    queryFn: ({ signal }) => loadProjectDirectory(api, context, signal),
  });
  const datasetsQuery = useQuery({
    queryKey: resourceKey(context, "quality-datasets"),
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATION_DATASET", signal),
  });
  const evaluatorsQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluators"),
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATOR", signal),
  });
  return { dirQuery, datasetsQuery, evaluatorsQuery };
}

function useSelectedEvaluation(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  evalParam: string | null,
) {
  const { dirQuery } = useQualityDirectory(context, api);
  const apps = dirQuery.data?.applications ?? [];
  const evalRefs = apps.flatMap((app) =>
    app.evaluation_ref ? [{ appName: app.name, evalId: app.evaluation_ref }] : [],
  );
  const resolvedEvalId = evalParam || evalRefs[0]?.evalId || null;
  const evalQuery = useQuery({
    queryKey: resourceKey(context, "quality-evaluation", resolvedEvalId),
    enabled: Boolean(resolvedEvalId),
    queryFn: ({ signal }) => getEvaluation(api, resolvedEvalId!, signal),
  });
  return { dirQuery, evalRefs, evalQuery, resolvedEvalId };
}

export function EvaluationHubPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const { dirQuery, datasetsQuery, evaluatorsQuery } = useQualityDirectory(context, api);
  const apps = dirQuery.data?.applications ?? [];
  const evaluatedApps = apps.filter((a) => Boolean(a.evaluation_ref));

  return (
    <>
      <PageHead
        title="测试与评估"
        actions={<ActionLink href="#J03" label="启动运行评估" kind="button primary" />}
      />
      <SectionNav items={QUALITY_SECTIONS} currentId="J01" />

      {dirQuery.error ? <ErrorPanel error={dirQuery.error} /> : null}
      {datasetsQuery.error ? <ErrorPanel error={datasetsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "评估数据集版本", value: String(datasetsQuery.data?.items.length ?? 0) },
          { label: "评分规则/评估器", value: String(evaluatorsQuery.data?.items.length ?? 0) },
          { label: "已关联评估应用", value: String(evaluatedApps.length) },
          { label: "候选应用总数", value: String(apps.length) },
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
              target: app.evaluation_ref
                ? `/J04?evaluation=${encodeURIComponent(app.evaluation_ref)}`
                : `/J03`,
            }))}
            target="J04"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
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
  const revParam = params.get("revision");
  const datasetsQuery = useQuery({
    queryKey: resourceKey(context, "quality-datasets-all"),
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATION_DATASET", signal),
  });
  const items = datasetsQuery.data?.items ?? [];
  const activeRevisionId = revParam || items[0]?.asset_revision_id || null;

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
        actions={<ActionLink href="#J03" label="使用样本集运行评估" kind="button primary" />}
      />
      <SectionNav items={QUALITY_SECTIONS} currentId="J02" />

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
                if (row.target) navigate(row.target);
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

export function RunEvaluationPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const dirQuery = useQuery({
    queryKey: resourceKey(context, "quality-run-dir"),
    queryFn: ({ signal }) => loadProjectDirectory(api, context, signal),
  });
  const datasetsQuery = useQuery({
    queryKey: resourceKey(context, "quality-published-datasets"),
    queryFn: ({ signal }) => listPublishedAssets(api, "EVALUATION_DATASET", signal),
  });
  const evaluatorsQuery = useQuery({
    queryKey: resourceKey(context, "quality-published-evaluators"),
    queryFn: ({ signal }) => listPublishedAssets(api, "EVALUATOR", signal),
  });

  const apps = (dirQuery.data?.applications ?? []).filter(
    (app) => Boolean(app.evaluation_manifest_id || app.release_pointer?.manifest_id),
  );
  const datasets = datasetsQuery.data ?? [];
  const evaluators = evaluatorsQuery.data ?? [];

  const [manifestId, setManifestId] = useState("");
  const [datasetVersion, setDatasetVersion] = useState("");
  const [evaluatorVersion, setEvaluatorVersion] = useState("");

  const activeManifest =
    manifestId ||
    apps[0]?.evaluation_manifest_id ||
    apps[0]?.release_pointer?.manifest_id ||
    "";
  const activeDataset = datasetVersion || datasets[0]?.asset_revision_id || "";
  const activeEvaluator = evaluatorVersion || evaluators[0]?.asset_revision_id || "";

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
      navigate(`/J04?evaluation=${encodeURIComponent(created.evaluation_id)}`);
    },
  });

  return (
    <>
      <PageHead
        title="运行评估"
        back={{ id: "J02", label: "评估样本集" }}
      />
      <SectionNav items={QUALITY_SECTIONS} currentId="J03" />

      {dirQuery.error ? <ErrorPanel error={dirQuery.error} /> : null}
      {datasetsQuery.error ? <ErrorPanel error={datasetsQuery.error} /> : null}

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
              onChange={(e) => setManifestId(e.target.value)}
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
  const [stateFilter, setStateFilter] = useState(ALL_FILTER);
  const { evalRefs, evalQuery, resolvedEvalId } = useSelectedEvaluation(
    context,
    api,
    params.get("evaluation"),
  );
  const snapshotQuery = useQuery({
    queryKey: resourceKey(context, "quality-eval-snapshot", resolvedEvalId),
    enabled: Boolean(resolvedEvalId),
    queryFn: ({ signal }) => getEvaluationSnapshot(api, resolvedEvalId!, signal),
  });
  const samplesQuery = useQuery({
    queryKey: resourceKey(context, "quality-eval-samples", { resolvedEvalId, stateFilter }),
    enabled: Boolean(resolvedEvalId),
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
          <ActionLink href="#J05" label="实验比较" kind="button primary" />
        }
      />
      <SectionNav items={QUALITY_SECTIONS} currentId="J04" />

      {evalRefs.length > 0 ? (
        <Panel title="切换评估任务">
          <label className="field">
            <span>评估记录</span>
            <select
              value={resolvedEvalId ?? ""}
              onChange={(e) => navigate(`/J04?evaluation=${encodeURIComponent(e.target.value)}`)}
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
          onClear={() => navigate("/J03")}
        />
      )}
    </>
  );
}

export function ExperimentComparePage({ context, api }: ScreenProps) {
  const { evalRefs } = useSelectedEvaluation(context, api, null);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");

  const activeBase = baselineId || evalRefs[0]?.evalId || null;
  const activeCand = candidateId || evalRefs[1]?.evalId || evalRefs[0]?.evalId || null;

  const baseQuery = useQuery({
    queryKey: resourceKey(context, "quality-compare-base", activeBase),
    enabled: Boolean(activeBase),
    queryFn: ({ signal }) => getEvaluation(api, activeBase!, signal),
  });
  const candQuery = useQuery({
    queryKey: resourceKey(context, "quality-compare-cand", activeCand),
    enabled: Boolean(activeCand),
    queryFn: ({ signal }) => getEvaluation(api, activeCand!, signal),
  });

  const base = baseQuery.data;
  const cand = candQuery.data;

  return (
    <>
      <PageHead
        title="实验比较"
        back={{ id: "J04", label: "评估报告" }}
      />
      <SectionNav items={QUALITY_SECTIONS} currentId="J05" />

      <Panel title="基线与候选实验对比选择">
        <div className="form-grid">
          <label className="field">
            <span>基线评估 (Baseline)</span>
            <select value={activeBase ?? ""} onChange={(e) => setBaselineId(e.target.value)}>
              {evalRefs.map((ref) => (
                <option key={ref.evalId} value={ref.evalId}>
                  {ref.appName} · {ref.evalId.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>候选评估 (Candidate)</span>
            <select value={activeCand ?? ""} onChange={(e) => setCandidateId(e.target.value)}>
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
  const revParam = params.get("revision");
  const evalsQuery = useQuery({
    queryKey: resourceKey(context, "quality-scoring-evaluators"),
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATOR", signal),
  });
  const items = evalsQuery.data?.items ?? [];
  const activeRevisionId = revParam || items[0]?.asset_revision_id || null;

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
      <SectionNav items={QUALITY_SECTIONS} currentId="J06" />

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
                if (row.target) navigate(row.target);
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
    enabled: Boolean(resolvedEvalId),
    queryFn: ({ signal }) => listEvaluationSamples(api, resolvedEvalId!, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "quality-manual-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 15 }),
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
      <SectionNav items={QUALITY_SECTIONS} currentId="J07" />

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

export function OnlineFeedbackPage({ context, api }: ScreenProps) {
  const feedbackRulesQuery = useQuery({
    queryKey: resourceKey(context, "quality-feedback-rules"),
    queryFn: ({ signal }) => listQualityRevisions(api, "EVALUATION_FEEDBACK_RULE", signal),
  });
  const notificationsQuery = useQuery({
    queryKey: resourceKey(context, "quality-feedback-notifications"),
    queryFn: ({ signal }) => listNotifications(api, context, signal, { limit: 15 }),
  });

  const rules = feedbackRulesQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="线上反馈"
        back={{ id: "J01", label: "测试与评估" }}
      />
      <SectionNav items={QUALITY_SECTIONS} currentId="J08" />

      {feedbackRulesQuery.error ? <ErrorPanel error={feedbackRulesQuery.error} /> : null}
      {notificationsQuery.error ? <ErrorPanel error={notificationsQuery.error} /> : null}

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
