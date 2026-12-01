import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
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
  createSupportItem,
  idempotencyKey as adoptionKey,
  listSupportItems,
} from "../adoption/api";
import { listContextGrants } from "../context/api";
import { listRuns } from "../runtime/api";
import { getDesktopSession, listDesktopSessions } from "./api";
import { HEYSENLY_SECTIONS } from "./terminal-shared";

export function HeySenlyRecordsPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [stateFilter, setStateFilter] = useState("全部");
  const [searchText, setSearchText] = useState("");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const grantsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-grants"),
    queryFn: ({ signal }) => listContextGrants(api, { limit: 100 }, signal),
  });

  const sessions = sessionsQuery.data?.items ?? [];
  const grantCountBySession = new Map<string, number>();
  for (const g of grantsQuery.data?.items ?? []) {
    grantCountBySession.set(
      g.device_session_id,
      (grantCountBySession.get(g.device_session_id) ?? 0) + 1,
    );
  }

  const savedDraftCount = sessions.filter(
    (s) => s.draft_state === "SAVED" || s.outcome === "DraftSaved",
  ).length;
  const abortedCount = sessions.filter(
    (s) => s.outcome === "Interrupted" || s.state === "Revoked",
  ).length;
  const pendingReviewCount = sessions.filter(
    (s) => s.review_state !== "CHECKED",
  ).length;

  const filtered = sessions.filter((s) => {
    if (stateFilter === "已保存草稿" && s.draft_state !== "SAVED") return false;
    if (stateFilter === "已中止" && s.outcome !== "Interrupted" && s.state !== "Revoked")
      return false;
    if (stateFilter === "待复核" && s.review_state === "CHECKED") return false;
    const q = searchText.trim().toLowerCase();
    if (!q) return true;
    return [
      s.desktop_session_id,
      s.os_session_id,
      s.question_ref ?? "",
      s.outcome ?? "",
      s.review_state ?? "",
    ]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });

  return (
    <>
      <PageHead
        title="HeySenly 记录"
        back={{ id: "H01", label: "工作台" }}
      />
      <SectionNav items={HEYSENLY_SECTIONS} currentId="Y22" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "全部会话", value: String(sessions.length) },
          { label: "已保存草稿", value: String(savedDraftCount) },
          { label: "中止 / 撤销记录", value: String(abortedCount) },
          { label: "待复核", value: String(pendingReviewCount) },
        ]}
      />

      <Toolbar
        statuses={["全部", "已保存草稿", "已中止", "待复核"]}
        activeStatus={stateFilter}
        onStatusChange={setStateFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => void sessionsQuery.refetch()}
        exportLabel="刷新当前范围"
        searchPlaceholder="搜索会话编号、问题引用或状态"
      />

      <Panel title="会话与指导记录明细">
        {filtered.length > 0 ? (
          <RecordTable
            columns={[
              { header: "会话 / 员工" },
              { header: "问题引用 / 目标应用" },
              { header: "结果状态", pill: true },
              { header: "开始时间" },
              { header: "复核状态", pill: true },
            ]}
            rows={filtered.map((s) => ({
              cells: [
                `${s.desktop_session_id.slice(0, 8)} · ${s.principal_id.slice(0, 8)}`,
                s.question_ref ?? s.target_application_ref ?? s.os_session_id,
                s.outcome ?? s.state_label,
                s.started_at,
                s.review_state ?? "UNREVIEWED",
              ],
              target: `/Y23?session=${encodeURIComponent(s.desktop_session_id)}`,
            }))}
            target="Y23"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无符合条件的 HeySenly 会话记录"
            description="请重置筛选条件或等待桌面端产生新会话。"
            onClear={() => {
              setStateFilter("全部");
              setSearchText("");
            }}
          />
        )}
      </Panel>
    </>
  );
}

export function HeySenlyRecordDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sessionParam = params.get("session");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-list"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const sessions = sessionsQuery.data?.items ?? [];
  const activeId = sessionParam || sessions[0]?.desktop_session_id || null;

  const detailQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-detail", activeId),
    enabled: Boolean(activeId),
    queryFn: ({ signal }) => getDesktopSession(api, activeId!, signal),
  });
  const grantsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-detail-grants", activeId),
    enabled: Boolean(activeId),
    queryFn: ({ signal }) =>
      listContextGrants(api, { device_session_id: activeId!, limit: 50 }, signal),
  });
  const detail = detailQuery.data ?? sessions.find((s) => s.desktop_session_id === activeId) ?? null;

  const supportQuery = useQuery({
    queryKey: resourceKey(
      context,
      "gov-heysenly-detail-support",
      detail?.device_id ?? null,
    ),
    enabled: Boolean(detail?.device_id),
    queryFn: ({ signal }) =>
      listSupportItems(api, { device_id: detail!.device_id, limit: 50 }, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-detail-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 20 }),
  });

  const [reviewConclusion, setReviewConclusion] = useState("已核查");
  const [opinion, setOpinion] = useState("已核验桌面指导时间线、草稿快照与停止边界");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    if (detail?.review_state === "FOLLOW_UP") setReviewConclusion("需跟进");
    else if (detail?.review_state === "CHECKED") setReviewConclusion("已核查");
    else setReviewConclusion("未复核");
  }, [detail?.desktop_session_id]);

  const saveReviewMutation = useMutation({
    mutationFn: () => {
      if (!detail) return Promise.reject(new Error("当前无选中的桌面会话记录"));
      return createSupportItem(
        api,
        {
          category: "USAGE",
          description: `[HeySenly复核:${reviewConclusion}] 会话=${detail.desktop_session_id} | 意见=${opinion.trim()}`,
          scope_ref: detail.scope_ref,
          run_id: detail.run_ids[0] ?? null,
          device_id: detail.device_id,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("heysenly-review"),
        new AbortController().signal,
      );
    },
    onSuccess: (created) => {
      setSavedMsg(`已保存 HeySenly 记录复核 (${created.resource_id.slice(0, 8)})`);
      void supportQuery.refetch();
    },
  });

  const linkedRuns = (runsQuery.data?.items ?? []).filter((r) =>
    detail?.run_ids.includes(r.run_id),
  );

  return (
    <>
      <PageHead
        title="HeySenly 记录详情"
        back={{ id: "Y22", label: "HeySenly 记录" }}
      />
      <SectionNav items={HEYSENLY_SECTIONS} currentId="Y23" />

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}
      {saveReviewMutation.error ? <ErrorPanel error={saveReviewMutation.error} /> : null}

      {sessions.length > 0 ? (
        <Panel title="选择会话记录">
          <label className="field">
            <span>桌面会话ID</span>
            <select
              value={activeId ?? ""}
              onChange={(e) =>
                navigate(`/Y23?session=${encodeURIComponent(e.target.value)}`)
              }
            >
              {sessions.map((s) => (
                <option key={s.desktop_session_id} value={s.desktop_session_id}>
                  {s.desktop_session_id} · {s.state_label}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detail ? (
        <>
          <Panel title="用户问题与指导草稿快照">
            <Facts
              fields={{
                会话编号: detail.desktop_session_id,
                终端设备: detail.device_id,
                员工主体: detail.principal_id,
                当前状态: detail.state_label,
                执行结果: detail.outcome ?? "未知",
                复核状态: detail.review_state ?? "UNREVIEWED",
                草稿状态: detail.draft_state ?? "NONE",
                问题引用: detail.question_ref ?? "未记录",
                指导时间线引用: detail.guidance_timeline_ref ?? "未记录",
                草稿快照引用: detail.draft_snapshot_ref ?? "未记录",
              }}
            />
          </Panel>

          <Panel title="指导与操作上下文授权">
            {(grantsQuery.data?.items ?? []).length > 0 ? (
              <RecordTable
                columns={[
                  { header: "授权ID" },
                  { header: "采集类型" },
                  { header: "用途" },
                  { header: "状态", pill: true },
                  { header: "到期时间" },
                ]}
                rows={(grantsQuery.data?.items ?? []).map((g) => ({
                  cells: [
                    g.context_grant_id.slice(0, 8),
                    g.types.join(", "),
                    g.purpose,
                    g.state_label,
                    g.expires_at,
                  ],
                }))}
                target="Y23"
              />
            ) : (
              <p className="caption">该会话暂无关联的上下文采集授权记录。</p>
            )}
            {linkedRuns.length > 0 ? (
              <div className="actions">
                {linkedRuns.map((r) => (
                  <Link
                    key={r.run_id}
                    className="text-button"
                    to={`/R02?run=${encodeURIComponent(r.run_id)}`}
                  >
                    查看关联运行 {r.run_id.slice(0, 8)} ({r.execution_state})
                  </Link>
                ))}
              </div>
            ) : null}
          </Panel>

          <Panel title="记录复核">
            {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
            <form
              className="form-grid"
              onSubmit={(e) => {
                e.preventDefault();
                setSavedMsg(null);
                saveReviewMutation.mutate();
              }}
            >
              <label className="field">
                <span>复核结论</span>
                <select
                  value={reviewConclusion}
                  onChange={(e) => setReviewConclusion(e.target.value)}
                >
                  <option value="未复核">未复核</option>
                  <option value="需跟进">需跟进</option>
                  <option value="已核查">已核查</option>
                </select>
              </label>
              <label className="field">
                <span>处理意见</span>
                <textarea
                  rows={2}
                  value={opinion}
                  onChange={(e) => setOpinion(e.target.value)}
                  required
                />
              </label>
              <div className="actions">
                <button
                  className="button primary"
                  type="submit"
                  disabled={saveReviewMutation.isPending}
                >
                  {saveReviewMutation.isPending ? "保存中..." : "保存复核记录"}
                </button>
              </div>
            </form>
            {(supportQuery.data?.items ?? []).length > 0 ? (
              <RecordTable
                columns={[
                  { header: "复核记录ID" },
                  { header: "说明" },
                  { header: "状态", pill: true },
                  { header: "时间" },
                ]}
                rows={(supportQuery.data?.items ?? []).map((item) => ({
                  cells: [
                    item.resource_id.slice(0, 8),
                    item.definition.description,
                    item.state,
                    item.created_at,
                  ],
                }))}
                target="Y23"
              />
            ) : null}
          </Panel>
        </>
      ) : (
        <EmptyState
          title="暂无 HeySenly 会话详情"
          description="请先从 Y22 列表选择会话记录。"
          clearLabel="返回记录列表"
          onClear={() => navigate("/Y22")}
        />
      )}
    </>
  );
}
