import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
  Pagination,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import {
  createFollowupTask,
  getFollowupTask,
  idempotencyKey,
  listFollowupTasks,
  organizeFollowupFacts,
  recordFollowupResult,
  reviewFollowupTask,
  revokeFollowupConsent,
  submitFollowupOutreach,
} from "./api";
import type { FollowupSummaryView } from "./api";

const FOLLOWUP_SECTIONS = [
  { id: "P07", label: "随访任务" },
  { id: "P08", label: "随访事实整理" },
  { id: "P09", label: "随访专业复核" },
  { id: "P10", label: "随访服务结果" },
];

const STATUS_FILTERS: Record<string, string | undefined> = {
  [ALL_FILTER]: undefined,
  待整理: "PendingFacts",
  待复核: "PendingReview",
  已批准: "Approved",
  外呼中: "OutreachSubmitted",
  已完成: "Completed",
  已终止: "Stopped",
};

function followupTarget(item: FollowupSummaryView): string {
  if (item.status === "OutreachSubmitted" || item.status === "Completed" || item.status === "Stopped") {
    return `/P10?followup=${encodeURIComponent(item.followup_id)}`;
  }
  if (item.status === "PendingReview" || item.status === "Approved") {
    return `/P09?followup=${encodeURIComponent(item.followup_id)}`;
  }
  return `/P08?followup=${encodeURIComponent(item.followup_id)}`;
}

function useSelectedFollowup(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  followupParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "followup-tasks-selector"),
    queryFn: ({ signal }) => listFollowupTasks(api, { limit: 20 }, signal),
  });
  const resolvedId = followupParam || listQuery.data?.items[0]?.followup_id || null;
  const detailQuery = useQuery({
    queryKey: resourceKey(context, "followup-task", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getFollowupTask(api, resolvedId!, signal),
  });
  return { listQuery, detailQuery, resolvedId };
}

export function FollowupListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [showCreate, setShowCreate] = useState(false);

  const [patientName, setPatientName] = useState("张桂芳");
  const [subject, setSubject] = useState("降压药7日依从性复查随访");
  const [purpose, setPurpose] = useState("高血压慢病规范用药跟踪与不良反应排查");
  const [consentScope, setConsentScope] = useState("患者已签署慢病电话与企微随访知情同意");
  const [sourceDocRef, setSourceDocRef] = useState("RX-2026-0812");
  const [factsSummary, setFactsSummary] = useState("购药7天，现用氨氯地平片，需确认晨起血压波动情况");
  const [pendingChecksText, setPendingChecksText] = useState("确认近3日血压记录\n核查是否有下肢水肿");

  const cursor = cursors[page - 1] ?? undefined;
  const tasks = useQuery({
    queryKey: resourceKey(context, "followup-tasks", {
      activeStatus,
      searchText,
      cursor,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listFollowupTasks(
        api,
        {
          status: STATUS_FILTERS[activeStatus],
          query: searchText.trim() || undefined,
          cursor,
          limit: pageSize,
        },
        signal,
      ),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      createFollowupTask(
        api,
        {
          patient_name: patientName.trim(),
          subject: subject.trim(),
          purpose: purpose.trim(),
          consent_scope: consentScope.trim(),
          source_doc_ref: sourceDocRef.trim(),
          facts_summary: factsSummary.trim(),
          pending_checks: pendingChecksText
            .split(/\n+/)
            .map((line) => line.trim())
            .filter(Boolean),
        },
        idempotencyKey("followup-create"),
        new AbortController().signal,
      ),
    onSuccess: (created) => {
      setShowCreate(false);
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "followup-tasks") });
      navigate(`/P08?followup=${encodeURIComponent(created.followup_id)}`);
    },
  });

  const items = tasks.data?.items ?? [];
  const total = tasks.data?.total ?? 0;

  return (
    <>
      <PageHead
        title="随访任务"
        actions={
          <ActionButton
            action="toggle-create"
            label={showCreate ? "收起新建" : "新建随访任务"}
            primary
            onClick={() => setShowCreate((prev) => !prev)}
          />
        }
      />
      <SectionNav items={FOLLOWUP_SECTIONS} currentId="P07" />

      {showCreate ? (
        <Panel title="登记患者随访任务">
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              createMutation.mutate();
            }}
          >
            <label className="field">
              <span>患者姓名</span>
              <input value={patientName} onChange={(e) => setPatientName(e.target.value)} required />
            </label>
            <label className="field">
              <span>随访主题</span>
              <input value={subject} onChange={(e) => setSubject(e.target.value)} required />
            </label>
            <label className="field">
              <span>随访目的</span>
              <input value={purpose} onChange={(e) => setPurpose(e.target.value)} required />
            </label>
            <label className="field">
              <span>同意授权范围</span>
              <input value={consentScope} onChange={(e) => setConsentScope(e.target.value)} required />
            </label>
            <label className="field">
              <span>依据文档/处方单号</span>
              <input value={sourceDocRef} onChange={(e) => setSourceDocRef(e.target.value)} required />
            </label>
            <label className="field field-full">
              <span>初始随访事实摘要</span>
              <textarea
                rows={3}
                value={factsSummary}
                onChange={(e) => setFactsSummary(e.target.value)}
                required
              />
            </label>
            <label className="field field-full">
              <span>待核查要点（每行一项）</span>
              <textarea
                rows={3}
                value={pendingChecksText}
                onChange={(e) => setPendingChecksText(e.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <ActionButton action="cancel-create" label="取消" onClick={() => setShowCreate(false)} />
              <button
                type="submit"
                className="button primary"
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? "创建中..." : "创建并整理随访事实"}
              </button>
            </div>
          </form>
          {createMutation.error ? <ErrorPanel error={createMutation.error} /> : null}
        </Panel>
      ) : null}

      <Metrics
        items={[
          { label: "随访任务总数", value: String(total) },
          {
            label: "授权有效任务",
            value: String(items.filter((item) => item.consent_active).length),
          },
          {
            label: "已撤回授权",
            value: String(items.filter((item) => !item.consent_active).length),
          },
          { label: "当前页条数", value: String(items.length) },
        ]}
      />

      <Toolbar
        statuses={Object.keys(STATUS_FILTERS)}
        activeStatus={activeStatus}
        onStatusChange={(next) => {
          setActiveStatus(next);
          setCursors([null]);
          setPage(1);
        }}
        query={searchText}
        onQueryChange={(next) => {
          setSearchText(next);
          setCursors([null]);
          setPage(1);
        }}
        onExport={() => tasks.refetch()}
        exportLabel="刷新"
        searchPlaceholder="搜索患者姓名、随访编号或主题"
      />

      {tasks.isPending ? <p className="caption">正在加载随访任务...</p> : null}
      {tasks.error ? <ErrorPanel error={tasks.error} /> : null}

      {tasks.data && items.length === 0 ? (
        <EmptyState
          title="暂无患者随访任务"
          description="请清除筛选或新建患者随访任务。"
          onClear={() => {
            setActiveStatus(ALL_FILTER);
            setSearchText("");
            setCursors([null]);
            setPage(1);
          }}
        />
      ) : null}

      {items.length > 0 ? (
        <>
          <RecordTable
            columns={[
              { header: "随访编号" },
              { header: "患者" },
              { header: "随访主题" },
              { header: "随访授权" },
              { header: "负责药师/客服" },
              { header: "状态", pill: true },
            ]}
            rows={items.map((item) => ({
              cells: [
                item.followup_number,
                item.patient_name,
                item.subject,
                item.consent_active ? "有效" : "已撤回",
                item.assignee_name,
                item.status_label,
              ],
              record: item,
              target: followupTarget(item),
            }))}
            target="P08"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
          <Pagination
            total={total}
            page={page}
            pageSize={pageSize}
            hasNextPage={Boolean(tasks.data?.next_cursor)}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && tasks.data?.next_cursor) {
                setCursors([...cursors, tasks.data.next_cursor]);
              }
              setPage(nextPage);
            }}
            onPageSizeChange={(size) => {
              setPageSize(size);
              setCursors([null]);
              setPage(1);
            }}
          />
        </>
      ) : null}
    </>
  );
}

export function FollowupFactsPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedFollowup(
    context,
    api,
    params.get("followup"),
  );
  const task = detailQuery.data;

  const [factsSummary, setFactsSummary] = useState("");
  const [pendingChecksText, setPendingChecksText] = useState("");
  const [useModel, setUseModel] = useState(true);
  const [revokeReason, setRevokeReason] = useState("患者申请取消后续慢病随访通知");

  useEffect(() => {
    if (!task) return;
    setFactsSummary(task.facts_summary);
    setPendingChecksText(task.pending_checks.join("\n"));
  }, [task]);

  const organizeMutation = useMutation({
    mutationFn: () =>
      organizeFollowupFacts(
        api,
        task!.followup_id,
        {
          facts_summary: factsSummary.trim(),
          pending_checks: pendingChecksText
            .split(/\n+/)
            .map((line) => line.trim())
            .filter(Boolean),
          use_model: useModel,
        },
        idempotencyKey("followup-facts"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "followup-task", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const revokeMutation = useMutation({
    mutationFn: () =>
      revokeFollowupConsent(
        api,
        task!.followup_id,
        revokeReason.trim(),
        idempotencyKey("followup-revoke"),
        new AbortController().signal,
      ),
    onSuccess: () => detailQuery.refetch(),
  });

  return (
    <>
      <PageHead
        title="随访事实整理"
        back={{ id: "P07", label: "随访任务" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#P09?followup=${encodeURIComponent(resolvedId)}`}
              label="进入专业复核"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={FOLLOWUP_SECTIONS} currentId="P08" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换随访任务">
          <label className="field">
            <span>随访任务</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/P08?followup=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.followup_id} value={item.followup_id}>
                  {item.followup_number} · {item.patient_name} ({item.subject})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {task ? (
        <div className="configuration">
          <Panel title="客观事实整理与 CP01 模型提炼">
            <Facts
              fields={{
                随访编号: task.followup_number,
                患者姓名: task.patient_name,
                来源凭证: task.source_doc_ref,
                草稿版本: `v${task.draft_version}`,
                模型运行ID: task.model_run_id ?? "未使用模型",
                调用ID: task.model_call_id ?? "无",
                同意授权状态: task.consent_active ? "有效" : "已撤回（禁止继续触达）",
                当前状态: task.status_label,
              }}
            />

            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                organizeMutation.mutate();
              }}
            >
              <label className="field field-full">
                <span>患者客观事实摘要</span>
                <textarea
                  rows={4}
                  value={factsSummary}
                  onChange={(e) => setFactsSummary(e.target.value)}
                  required
                />
              </label>
              <label className="field field-full">
                <span>待专业人员确认要点（每行一项）</span>
                <textarea
                  rows={3}
                  value={pendingChecksText}
                  onChange={(e) => setPendingChecksText(e.target.value)}
                  required
                />
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={useModel}
                  onChange={(e) => setUseModel(e.target.checked)}
                />
                <span>调用真实模型生成结构化随访事实草稿</span>
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={organizeMutation.isPending || !task.consent_active}
                >
                  {organizeMutation.isPending ? "整理中..." : "整理并生成待复核草稿"}
                </button>
              </div>
            </form>
            {organizeMutation.error ? <ErrorPanel error={organizeMutation.error} /> : null}
          </Panel>

          <Panel title="随访知情授权撤回">
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                revokeMutation.mutate();
              }}
            >
              <label className="field">
                <span>撤回说明</span>
                <input
                  value={revokeReason}
                  onChange={(e) => setRevokeReason(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button"
                  disabled={revokeMutation.isPending || !task.consent_active}
                >
                  {task.consent_active ? "患者撤回随访同意" : "授权已撤回"}
                </button>
              </div>
            </form>
            {revokeMutation.error ? <ErrorPanel error={revokeMutation.error} /> : null}
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function FollowupReviewPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedFollowup(
    context,
    api,
    params.get("followup"),
  );
  const task = detailQuery.data;

  const [channel, setChannel] = useState<"电话" | "企业微信">("电话");
  const [decision, setDecision] = useState<"通过" | "补充材料" | "退回">("通过");
  const [basis, setBasis] = useState("已核对患者处方与过往用药禁忌，同意随访沟通");
  const [verified, setVerified] = useState(false);

  const reviewMutation = useMutation({
    mutationFn: () =>
      reviewFollowupTask(
        api,
        task!.followup_id,
        {
          channel,
          decision,
          basis: basis.trim(),
          verified,
        },
        idempotencyKey("followup-review"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "followup-task", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="随访专业复核"
        back={{ id: "P08", label: "随访事实整理" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#P10?followup=${encodeURIComponent(resolvedId)}`}
              label="进入外呼与结果"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={FOLLOWUP_SECTIONS} currentId="P09" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换任务">
          <label className="field">
            <span>随访任务</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/P09?followup=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.followup_id} value={item.followup_id}>
                  {item.followup_number} · {item.patient_name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {task ? (
        <div className="configuration">
          <Panel title="随访客观事实与待核查清单">
            <Facts
              fields={{
                患者姓名: task.patient_name,
                主题与目的: `${task.subject} / ${task.purpose}`,
                草稿版本: `v${task.draft_version}`,
                已批准草稿版本: task.approved_draft_version
                  ? `v${task.approved_draft_version}`
                  : "待批准",
                随访事实摘要: task.facts_summary,
                待核查要点: task.pending_checks.join("；") || "无",
                历史复核结果: task.review_decision ?? "未复核",
                复核依据: task.review_basis ?? "无",
              }}
            />
          </Panel>

          <Panel title="药师专业复核决定">
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                reviewMutation.mutate();
              }}
            >
              <label className="field">
                <span>外呼通道</span>
                <select
                  value={channel}
                  onChange={(e) => setChannel(e.target.value as "电话" | "企业微信")}
                >
                  <option value="电话">电话</option>
                  <option value="企业微信">企业微信</option>
                </select>
              </label>
              <label className="field">
                <span>复核决定</span>
                <select
                  value={decision}
                  onChange={(e) =>
                    setDecision(e.target.value as "通过" | "补充材料" | "退回")
                  }
                >
                  <option value="通过">通过</option>
                  <option value="补充材料">补充材料</option>
                  <option value="退回">退回</option>
                </select>
              </label>
              <label className="field">
                <span>专业复核依据</span>
                <textarea
                  rows={3}
                  value={basis}
                  onChange={(e) => setBasis(e.target.value)}
                  required
                />
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={verified}
                  onChange={(e) => setVerified(e.target.checked)}
                />
                <span>已核验患者知情授权与处方事实一致</span>
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={reviewMutation.isPending || !task.consent_active}
                >
                  {reviewMutation.isPending ? "提交中..." : "提交药师复核"}
                </button>
              </div>
            </form>
            {reviewMutation.error ? <ErrorPanel error={reviewMutation.error} /> : null}
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function FollowupResultPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedFollowup(
    context,
    api,
    params.get("followup"),
  );
  const task = detailQuery.data;

  const [outreachNote, setOutreachNote] = useState("按药师批准口径发起随访联系");
  const [outcome, setOutcome] = useState<"Connected" | "Unreachable" | "Stopped">("Connected");
  const [detail, setDetail] = useState("患者反馈按医嘱规律服药，晨起血压稳定在128/80mmHg");

  const outreachMutation = useMutation({
    mutationFn: () =>
      submitFollowupOutreach(
        api,
        task!.followup_id,
        outreachNote.trim(),
        idempotencyKey("followup-outreach"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "followup-task", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const resultMutation = useMutation({
    mutationFn: () =>
      recordFollowupResult(
        api,
        task!.followup_id,
        { outcome, detail: detail.trim() },
        idempotencyKey("followup-result"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "followup-task", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="随访服务结果"
        back={{ id: "P09", label: "随访专业复核" }}
      />
      <SectionNav items={FOLLOWUP_SECTIONS} currentId="P10" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换随访任务">
          <label className="field">
            <span>随访任务</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/P10?followup=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.followup_id} value={item.followup_id}>
                  {item.followup_number} · {item.patient_name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {task ? (
        <>
          <Metrics
            items={[
              { label: "当前状态", value: task.status_label },
              { label: "外呼通道", value: task.channel ?? "未指定" },
              { label: "外呼回执", value: task.channel_receipt_state ?? "待发起" },
              { label: "服务结果", value: task.service_outcome ?? "未回写" },
            ]}
          />

          <div className="configuration">
            <Panel title="发起受控随访外呼">
              <form
                className="form-grid one-column"
                onSubmit={(event) => {
                  event.preventDefault();
                  outreachMutation.mutate();
                }}
              >
                <label className="field">
                  <span>外呼申请备注</span>
                  <input
                    value={outreachNote}
                    onChange={(e) => setOutreachNote(e.target.value)}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button primary"
                    disabled={outreachMutation.isPending || !task.consent_active}
                  >
                    {outreachMutation.isPending ? "申请中..." : "发起外呼触达"}
                  </button>
                </div>
              </form>
              {outreachMutation.error ? <ErrorPanel error={outreachMutation.error} /> : null}
            </Panel>

            <Panel title="回写随访服务结果">
              <form
                className="form-grid one-column"
                onSubmit={(event) => {
                  event.preventDefault();
                  resultMutation.mutate();
                }}
              >
                <label className="field">
                  <span>随访结果状态</span>
                  <select
                    value={outcome}
                    onChange={(e) =>
                      setOutcome(e.target.value as "Connected" | "Unreachable" | "Stopped")
                    }
                  >
                    <option value="Connected">已接通并完成随访 (Connected)</option>
                    <option value="Unreachable">暂未接通 (Unreachable)</option>
                    <option value="Stopped">中止随访 (Stopped)</option>
                  </select>
                </label>
                <label className="field">
                  <span>服务结果详情</span>
                  <textarea
                    rows={3}
                    value={detail}
                    onChange={(e) => setDetail(e.target.value)}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button primary"
                    disabled={resultMutation.isPending}
                  >
                    {resultMutation.isPending ? "保存中..." : "记录服务结果"}
                  </button>
                </div>
              </form>
              {resultMutation.error ? <ErrorPanel error={resultMutation.error} /> : null}
            </Panel>
          </div>

          <Panel title="随访处理时间线">
            {task.events.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "序号" },
                  { header: "阶段" },
                  { header: "说明" },
                  { header: "发生时间" },
                ]}
                rows={task.events.map((ev) => ({
                  cells: [ev.sequence, ev.title, ev.detail, ev.occurred_at],
                }))}
                target="P10"
              />
            ) : (
              <p className="caption">暂无事件记录。</p>
            )}
          </Panel>
        </>
      ) : null}
    </>
  );
}
