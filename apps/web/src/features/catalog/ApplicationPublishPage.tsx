import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { ApplicationView, ProjectView } from "@senly/contracts/catalog";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageHead, icon } from "../../shell/ShellChrome";
import {
  getEvaluation,
  listPublishedAssets,
  loadProjectConfiguration,
  publishApplication,
  reviewApplication,
  scopeAllows,
  startEvaluation,
  submitApplication,
} from "./api";
import { projectRoute, projectStage, projectTypes } from "./project-directory";

function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel panel-pad" aria-label={title}>
      <div className="panel-head">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

const statusText: Record<ApplicationView["status"], string> = {
  Draft: "草稿编辑中",
  Validating: "评估验证中",
  ReviewPending: "待独立员工签核",
  Published: "已正式发布",
  Disabled: "已停用",
};

const reviewText: Record<ApplicationView["review_state"], string> = {
  Draft: "未提交",
  PendingReview: "待签核",
  Approved: "已签核通过",
  Rejected: "已退回",
};

function PublishWorkbench({
  api,
  context,
  params,
  project,
  application,
  onApplicationChange,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  params: URLSearchParams;
  project: ProjectView;
  application: ApplicationView;
  onApplicationChange: (next: ApplicationView) => void;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [submitReason, setSubmitReason] = useState("提交工作流审核并生成候选清单");
  const [reviewReason, setReviewReason] = useState("独立复核评估结果通过");
  const [publishReason, setPublishReason] = useState("确认依赖与签核结果，正式发布生效");
  const [datasetId, setDatasetId] = useState("");
  const [evaluatorId, setEvaluatorId] = useState("");
  const [evaluationId, setEvaluationId] = useState(
    params.get("evaluation") ?? application.evaluation_ref ?? "",
  );
  const [manualSnapshotRef, setManualSnapshotRef] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const requestedEvalId = params.get("evaluation") ?? application.evaluation_ref ?? "";
  useEffect(() => {
    if (requestedEvalId) {
      setEvaluationId(requestedEvalId);
    }
  }, [requestedEvalId]);

  const evaluationQuery = useQuery({
    queryKey: resourceKey(context, "evaluation-view", evaluationId),
    enabled: evaluationId.length > 0,
    placeholderData: keepPreviousData,
    queryFn: ({ signal }) => getEvaluation(api, evaluationId, signal),
    refetchInterval: (query) => {
      if (query.state.error) return false;
      const state = query.state.data?.state;
      if (!state) return 800;
      return state === "Completed" || state === "Failed" || state === "Cancelled"
        ? false
        : 800;
    },
  });

  const needsAssets =
    evaluationId.length === 0 ||
    evaluationQuery.data?.state === "Failed" ||
    evaluationQuery.data?.verdict === "Failed";

  const assetsQuery = useQuery({
    queryKey: resourceKey(
      context,
      "publish-quality-assets",
      project.project_id,
    ),
    enabled: needsAssets,
    placeholderData: keepPreviousData,
    queryFn: async ({ signal }) => {
      const session = await api.session(signal);
      if (
        !scopeAllows(
          session,
          context,
          context.organization_id,
          "asset_revision.read",
        )
      ) {
        return { datasets: [], evaluators: [] };
      }
      const [datasets, evaluators] = await Promise.all([
        listPublishedAssets(api, "EVALUATION_DATASET", signal),
        listPublishedAssets(api, "EVALUATOR", signal),
      ]);
      return { datasets, evaluators };
    },
  });

  const effectiveDataset =
    datasetId || assetsQuery.data?.datasets[0]?.asset_revision_id || "";
  const effectiveEvaluator =
    evaluatorId || assetsQuery.data?.evaluators[0]?.asset_revision_id || "";

  const evaluation = evaluationQuery.data;
  const snapshotRef = evaluation?.result_snapshot_ref ?? manualSnapshotRef;

  async function refreshProject() {
    await queryClient.invalidateQueries({
      queryKey: resourceKey(context, "project-configuration", project.project_id),
    });
  }

  const submitMutation = useMutation({
    mutationFn: () =>
      submitApplication(
        api,
        application,
        {
          revision: application.revision,
          reason: submitReason.trim() || "提交工作流审核",
          evaluation_ref: null,
          dependency_versions: application.definition.dependency_versions,
        },
        crypto.randomUUID(),
        new AbortController().signal,
      ),
    onSuccess: (next) => {
      onApplicationChange(next);
      setNotice("已提交应用审核，生成候选 manifest，可继续发起评估。");
      void refreshProject();
    },
  });

  const evalMutation = useMutation({
    mutationFn: () => {
      if (!application.evaluation_manifest_id) {
        throw new Error("当前应用尚未生成候选 evaluation_manifest_id，请先提交审核。");
      }
      if (!effectiveDataset || !effectiveEvaluator) {
        throw new Error("缺少已发布的评估数据集或评估器资产版本。");
      }
      return startEvaluation(
        api,
        {
          manifest_id: application.evaluation_manifest_id,
          dataset_version: effectiveDataset,
          evaluator_version: effectiveEvaluator,
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: (result) => {
      setEvaluationId(result.evaluation_id);
      const next = new URLSearchParams(params);
      next.set("evaluation", result.evaluation_id);
      void navigate(`/${context.screen_id}?${next}`, { replace: true });
      setNotice(`已启动自动评估：${result.evaluation_id}，正在等待结果完成。`);
    },
  });

  const reviewMutation = useMutation({
    mutationFn: () => {
      const evalRef = evaluationId.trim() || application.evaluation_ref || "";
      if (!evalRef) throw new Error("请先完成评估并取得 evaluation_id。");
      if (!snapshotRef.trim()) {
        throw new Error("请等待评估完成并生成 result_snapshot_ref 证据引用。");
      }
      return reviewApplication(
        api,
        application,
        {
          revision: application.revision,
          decision: "APPROVE",
          reason: reviewReason.trim() || "独立复核通过",
          evaluation_ref: evalRef,
          evidence_refs: [snapshotRef.trim()],
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: (next) => {
      onApplicationChange(next);
      setNotice("独立员工签核已通过，可执行最终发布。");
      void refreshProject();
    },
  });

  const publishMutation = useMutation({
    mutationFn: () => {
      const evalRef = evaluationId.trim() || application.evaluation_ref || "";
      const reviewRef = application.review_ref ?? "";
      const deps = application.definition.dependency_versions;
      if (!evalRef) throw new Error("缺少已完成的 evaluation_id。");
      if (!reviewRef) throw new Error("请先由独立员工完成签核并生成 review_ref。");
      if (deps.length === 0) {
        throw new Error("应用至少需要绑定一项固定依赖后才能发布。");
      }
      return publishApplication(
        api,
        application,
        {
          application_id: application.application_id,
          revision: application.revision,
          evaluation_id: evalRef,
          review_ref: reviewRef,
          dependency_versions: [deps[0], ...deps.slice(1)],
          reason: publishReason.trim() || "正式发布生效",
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: (next) => {
      onApplicationChange(next);
      setNotice("应用已正式发布并激活在线入口。");
      void refreshProject();
    },
  });

  const activeError =
    submitMutation.error ??
    evalMutation.error ??
    reviewMutation.error ??
    publishMutation.error ??
    assetsQuery.error ??
    evaluationQuery.error;

  const canSubmit = application.status === "Draft" && !submitMutation.isPending;
  const canEvaluate =
    Boolean(application.evaluation_manifest_id) &&
    Boolean(effectiveDataset) &&
    Boolean(effectiveEvaluator) &&
    !evalMutation.isPending;
  const evalPassed =
    evaluation?.state === "Completed" && evaluation.verdict === "Passed";
  const canReview =
    application.review_state !== "Approved" &&
    Boolean(evaluationId || application.evaluation_ref) &&
    Boolean(snapshotRef) &&
    !reviewMutation.isPending;
  const canPublish =
    application.review_state === "Approved" &&
    application.status !== "Published" &&
    !publishMutation.isPending;

  return (
    <div className="dev4-two">
      <div>
        {notice && (
          <div className="saved-status" role="status">
            <strong>{notice}</strong>
          </div>
        )}
        {activeError && <ErrorPanel error={activeError} />}

        <Panel title="步骤 1：提交审核并固定候选版本">
          <dl className="dev4-facts">
            <div>
              <dt>应用状态</dt>
              <dd>{statusText[application.status]}</dd>
            </div>
            <div>
              <dt>当前版本</dt>
              <dd>
                r{application.revision} (v{application.version})
              </dd>
            </div>
            <div>
              <dt>候选 Manifest</dt>
              <dd>{application.evaluation_manifest_id ?? "未生成"}</dd>
            </div>
          </dl>
          <div className="section-space">
            <label className="field">
              <span>提交说明</span>
              <input
                value={submitReason}
                onChange={(event) => setSubmitReason(event.target.value)}
              />
            </label>
          </div>
          <div className="form-actions">
            <button
              type="button"
              className="button primary"
              disabled={!canSubmit}
              onClick={() => {
                setNotice(null);
                submitMutation.mutate();
              }}
            >
              {submitMutation.isPending
                ? "正在提交审核..."
                : application.evaluation_manifest_id
                  ? "当前版本已提交"
                  : "提交审核"}
            </button>
          </div>
        </Panel>

        <Panel title="步骤 2：发起评估并等待通过">
          <div className="form-grid">
            <label className="field">
              <span>已发布评估数据集（EVALUATION_DATASET）</span>
              <select
                value={effectiveDataset}
                onChange={(event) => setDatasetId(event.target.value)}
              >
                {!assetsQuery.data?.datasets.length && (
                  <option value="">
                    {assetsQuery.isPending ? "正在读取已发布数据集..." : "暂无已发布数据集"}
                  </option>
                )}
                {assetsQuery.data?.datasets.map((item) => (
                  <option
                    key={item.asset_revision_id}
                    value={item.asset_revision_id}
                  >
                    {item.asset_revision_id} (r{item.revision})
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>已发布评估器（EVALUATOR）</span>
              <select
                value={effectiveEvaluator}
                onChange={(event) => setEvaluatorId(event.target.value)}
              >
                {!assetsQuery.data?.evaluators.length && (
                  <option value="">
                    {assetsQuery.isPending ? "正在读取已发布评估器..." : "暂无已发布评估器"}
                  </option>
                )}
                {assetsQuery.data?.evaluators.map((item) => (
                  <option
                    key={item.asset_revision_id}
                    value={item.asset_revision_id}
                  >
                    {item.asset_revision_id} (r{item.revision})
                  </option>
                ))}
              </select>
            </label>
            <label className="field full">
              <span>评估编号（可查询已有评估）</span>
              <input
                value={evaluationId}
                placeholder="输入 evaluation_id 以加载结果"
                onChange={(event) => setEvaluationId(event.target.value.trim())}
              />
            </label>
          </div>
          <div className="form-actions">
            <button
              type="button"
              className="button primary"
              disabled={!canEvaluate}
              onClick={() => {
                setNotice(null);
                evalMutation.mutate();
              }}
            >
              {evalMutation.isPending ? "正在启动评估..." : "发起自动评估"}
            </button>
          </div>
          {evaluation && (
            <dl className="dev4-facts section-space">
              <div>
                <dt>评估状态</dt>
                <dd>{evaluation.state}</dd>
              </div>
              <div>
                <dt>评估结论</dt>
                <dd>{evaluation.verdict}</dd>
              </div>
              <div>
                <dt>证据快照</dt>
                <dd>{evaluation.result_snapshot_ref ?? "等待生成"}</dd>
              </div>
            </dl>
          )}
        </Panel>

        <Panel title="步骤 3：独立员工签核与正式发布">
          <p className="caption">
            系统要求由非创建者、非提交者的独立员工账号执行签核批准。若当前登录账号为提交人，请切换审核员账号后刷新本页继续签核。
          </p>
          <dl className="dev4-facts section-space">
            <div>
              <dt>签核状态</dt>
              <dd>{reviewText[application.review_state]}</dd>
            </div>
            <div>
              <dt>签核回执</dt>
              <dd>{application.review_ref ?? "未签核"}</dd>
            </div>
            <div>
              <dt>发布版本</dt>
              <dd>{application.release_pointer?.manifest_id ?? "未发布"}</dd>
            </div>
          </dl>
          <div className="form-grid section-space">
            <label className="field">
              <span>签核意见</span>
              <input
                value={reviewReason}
                onChange={(event) => setReviewReason(event.target.value)}
              />
            </label>
            {!evaluation?.result_snapshot_ref && (
              <label className="field">
                <span>评估快照引用（result_snapshot_ref）</span>
                <input
                  value={manualSnapshotRef}
                  onChange={(event) => setManualSnapshotRef(event.target.value)}
                />
              </label>
            )}
          </div>
          <div className="form-actions">
            <button
              type="button"
              className="button"
              disabled={!canReview}
              onClick={() => {
                setNotice(null);
                reviewMutation.mutate();
              }}
            >
              {reviewMutation.isPending
                ? "正在提交签核..."
                : application.review_state === "Approved"
                  ? "已签核通过"
                  : evalPassed
                    ? "独立复核批准（APPROVE）"
                    : "复核批准（需评估通过）"}
            </button>
          </div>
          <div className="section-space">
            <label className="field">
              <span>发布说明</span>
              <input
                value={publishReason}
                onChange={(event) => setPublishReason(event.target.value)}
              />
            </label>
          </div>
          <div className="form-actions">
            <button
              type="button"
              className="button primary"
              disabled={!canPublish}
              onClick={() => {
                setNotice(null);
                publishMutation.mutate();
              }}
            >
              {publishMutation.isPending
                ? "正在正式发布..."
                : application.status === "Published"
                  ? "已正式发布"
                  : "正式发布生效"}
            </button>
          </div>
        </Panel>
      </div>

      <aside>
        <Panel title="发布状态与运行入口">
          <dl className="dev4-facts">
            <div>
              <dt>当前应用</dt>
              <dd>{application.name}</dd>
            </div>
            <div>
              <dt>应用编号</dt>
              <dd>{application.application_id}</dd>
            </div>
            <div>
              <dt>固定依赖数量</dt>
              <dd>{application.definition.dependency_versions.length}</dd>
            </div>
            <div>
              <dt>生效 Manifest</dt>
              <dd>{application.release_pointer?.manifest_id ?? "未发布"}</dd>
            </div>
          </dl>
          <div className="form-actions section-space">
            {application.release_pointer && (
              <Link
                className="button primary"
                to={`/W02?${new URLSearchParams({
                  agent: application.application_id,
                })}`}
              >
                前往业务运行入口（W02）
              </Link>
            )}
            <Link
              className="button"
              to={`/A02?${new URLSearchParams({
                agent: application.application_id,
              })}`}
            >
              智能体详情（A02）
            </Link>
            <Link
              className="button"
              to={`/R01?${new URLSearchParams({
                project: project.project_id,
              })}`}
            >
              查看运行记录（R01）
            </Link>
          </div>
        </Panel>
      </aside>
    </div>
  );
}

export default function ApplicationPublishPage({
  api,
  context,
  params,
  navigation,
}: ScreenProps) {
  const navigate = useNavigate();
  const projectId = params.get("project") ?? "";
  const selectedApp = params.get("application");
  const [overrideApp, setOverrideApp] = useState<ApplicationView | null>(null);

  const query = useQuery({
    queryKey: resourceKey(context, "project-configuration", projectId),
    enabled: projectId.length > 0,
    placeholderData: keepPreviousData,
    queryFn: ({ signal }) =>
      loadProjectConfiguration(api, context, projectId, signal, false),
  });

  const queriedApp = selectedApp
    ? query.data?.applications.find(
        (item) => item.application_id === selectedApp,
      )
    : query.data?.applications[0];

  const application =
    overrideApp &&
    queriedApp &&
    overrideApp.application_id === queriedApp.application_id &&
    Number(overrideApp.version) >= Number(queriedApp.version)
      ? overrideApp
      : queriedApp;
  const project = query.data?.project;
  const source = "#F07?" + params;

  return (
    <div className="dev4">
      <PageHead
        title="应用发布与接入"
        breadcrumb={navigation?.breadcrumb ?? []}
        actions={
          <Link
            className="button"
            to={
              project && application
                ? projectRoute(
                    project,
                    "D02",
                    source,
                    application.application_id,
                  )
                : "/D01"
            }
          >
            返回配置
          </Link>
        }
      />
      {projectId && query.isPending && <StatusPanel state="loading" />}
      {query.isError && <ErrorPanel error={query.error} />}
      {!projectId && (
        <StatusPanel state="empty">
          <p>请从开发项目选择应用后再进入发布流程。</p>
          <div className="actions">
            <Link className="button" to="/D01">
              前往开发项目
            </Link>
          </div>
        </StatusPanel>
      )}
      {projectId && query.data && !application && (
        <StatusPanel state="empty">当前开发项目暂无可发布应用。</StatusPanel>
      )}
      {project && application && (
        <>
          <div className="dev4-context">
            <div className="dev4-context-title">
              <span className="icon-tile">{icon("workflow")}</span>
              <div>
                <strong>{project.name}</strong>
                <small>
                  {projectTypes[application.definition.kind]} · {application.name}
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
                      "/F07?" +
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
                返回编排
              </Link>
              <Link
                className="button"
                to={projectRoute(
                  project,
                  "D03",
                  source,
                  application.application_id,
                )}
              >
                运行调试
              </Link>
            </div>
          </div>
          <nav
            className="section-nav persistent-secondary nav7-secondary"
            aria-label="当前项目功能"
          >
            <Link
              className="section-link"
              to={projectRoute(
                project,
                "D02",
                source,
                application.application_id,
              )}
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
              className="section-link"
              to={projectRoute(
                project,
                "D03",
                source,
                application.application_id,
              )}
            >
              调试
            </Link>
            <Link
              className="section-link selected"
              aria-current="page"
              to={"/F07?" + params}
            >
              发布与接入
            </Link>
          </nav>
          <PublishWorkbench
            key={application.application_id}
            api={api}
            context={context}
            params={params}
            project={project}
            application={application}
            onApplicationChange={setOverrideApp}
          />
        </>
      )}
    </div>
  );
}
