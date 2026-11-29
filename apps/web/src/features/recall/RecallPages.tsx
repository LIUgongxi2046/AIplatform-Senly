import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, SelectedRecordStatus, StatusPanel } from "../../components/States";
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
  analyzeNotice,
  assignNoticeTasks,
  confirmNoticeScope,
  createNotice,
  getNotice,
  idempotencyKey,
  listNotices,
  recordTaskDisposal,
  resolveNoticeGap,
} from "./api";
import type { NoticeView, StoreTaskView } from "./api";

function taskProgress(task: StoreTaskView) {
  if (task.disposal_status === "Disposed") return "已处置";
  if (task.disposal_status === "Pending" && task.acceptance_status === "Accepted") return "已接收，待处置";
  if (task.disposal_status === "Pending" && task.acceptance_status === "Pending") return "待接收";
  return `${task.acceptance_status} / ${task.disposal_status}`;
}

const RECALL_SECTIONS = [
  { id: "Q01", label: "质量召回" },
  { id: "Q02", label: "召回范围核查" },
  { id: "Q03", label: "召回分配" },
  { id: "Q04", label: "召回处置结果" },
];

function recallSections(id: string | null) {
  return RECALL_SECTIONS.map(item => id && item.id !== "Q01"
    ? { ...item, href: `#/${item.id}?recall=${encodeURIComponent(id)}` }
    : item);
}

const STATUS_FILTERS: Record<string, string | undefined> = {
  [ALL_FILTER]: undefined,
  待核查: "PendingScope",
  待分配: "ScopeConfirmed",
  执行中: "Assigned",
  已完成: "Completed",
};

function recallTarget(item: NoticeView): string {
  if (item.status === "Completed") {
    return `/Q04?recall=${encodeURIComponent(item.recall_id)}`;
  }
  if (item.status === "Assigned" || item.status === "PartiallyDisposed") {
    return `/Q04?recall=${encodeURIComponent(item.recall_id)}`;
  }
  if (item.scope_confirmed) {
    return `/Q03?recall=${encodeURIComponent(item.recall_id)}`;
  }
  return `/Q02?recall=${encodeURIComponent(item.recall_id)}`;
}

function useSelectedRecall(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  recallParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "recall-notices-selector"),
    queryFn: ({ signal }) => listNotices(api, { limit: 20 }, signal),
  });
  const resolvedId = recallParam || listQuery.data?.items[0]?.recall_id || null;
  const detailQuery = useQuery({
    queryKey: resourceKey(context, "recall-notice", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getNotice(api, resolvedId!, signal),
  });
  return { listQuery, detailQuery, resolvedId };
}

export function RecallListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [showCreate, setShowCreate] = useState(false);

  const [recallNumber, setRecallNumber] = useState(`RC-2026-${Math.floor(100 + Math.random() * 899)}`);
  const [noticeVersion, setNoticeVersion] = useState("v1.0");
  const [productName, setProductName] = useState("阿莫西林胶囊");
  const [sku, setSku] = useState("SKU-AMX-025");
  const [batchNumber, setBatchNumber] = useState("BATCH-202608A");
  const [hasTraceGap, setHasTraceGap] = useState(true);
  const [traceGapDetail, setTraceGapDetail] = useState("华东二仓跨店调拨批次流向记录待核验");
  const [storeId, setStoreId] = useState("STORE-001");
  const [storeName, setStoreName] = useState("中心人民路大药房");
  const [assigneeName, setAssigneeName] = useState("");
  const [targetQty, setTargetQty] = useState(24);

  const cursor = cursors[page - 1] ?? undefined;
  const notices = useQuery({
    queryKey: resourceKey(context, "recall-notices", {
      activeStatus,
      searchText,
      cursor,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listNotices(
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
      createNotice(
        api,
        {
          recall_number: recallNumber.trim(),
          notice_version: noticeVersion.trim(),
          product_name: productName.trim(),
          sku: sku.trim(),
          batch_number: batchNumber.trim(),
          has_trace_gap: hasTraceGap,
          ...(hasTraceGap ? { trace_gap_detail: traceGapDetail.trim() } : {}),
          stores: [
            {
              store_id: storeId.trim(),
              store_name: storeName.trim(),
              assignee_name: assigneeName.trim(),
              target_qty: Number(targetQty),
            },
          ],
        },
        idempotencyKey("recall-create"),
        new AbortController().signal,
      ),
    onSuccess: (created) => {
      setShowCreate(false);
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "recall-notices") });
      navigate(`/Q02?recall=${encodeURIComponent(created.recall_id)}`);
    },
  });

  const items = notices.data?.items ?? [];
  const total = notices.data?.total ?? 0;

  return (
    <>
      <PageHead
        title="质量召回"
        actions={
          <ActionButton
            action="toggle-create"
            label={showCreate ? "收起登记" : "登记召回通知"}
            primary
            onClick={() => setShowCreate((prev) => !prev)}
          />
        }
      />
      <SectionNav items={RECALL_SECTIONS} currentId="Q01" />

      {showCreate ? (
        <Panel title="登记药品批次召回通知">
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              createMutation.mutate();
            }}
          >
            <label className="field">
              <span>召回通知编号</span>
              <input value={recallNumber} onChange={(e) => setRecallNumber(e.target.value)} required />
            </label>
            <label className="field">
              <span>通知版本</span>
              <input value={noticeVersion} onChange={(e) => setNoticeVersion(e.target.value)} required />
            </label>
            <label className="field">
              <span>药品名称</span>
              <input value={productName} onChange={(e) => setProductName(e.target.value)} required />
            </label>
            <label className="field">
              <span>SKU</span>
              <input value={sku} onChange={(e) => setSku(e.target.value)} required />
            </label>
            <label className="field">
              <span>涉事批号</span>
              <input value={batchNumber} onChange={(e) => setBatchNumber(e.target.value)} required />
            </label>
            <label className="field">
              <span>门店编号</span>
              <input value={storeId} onChange={(e) => setStoreId(e.target.value)} required />
            </label>
            <label className="field">
              <span>门店名称</span>
              <input value={storeName} onChange={(e) => setStoreName(e.target.value)} required />
            </label>
            <label className="field">
              <span>门店负责人</span>
              <input value={assigneeName} onChange={(e) => setAssigneeName(e.target.value)} required />
            </label>
            <label className="field">
              <span>涉事数量</span>
              <input
                type="number"
                min={1}
                value={targetQty}
                onChange={(e) => setTargetQty(Number(e.target.value))}
                required
              />
            </label>
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={hasTraceGap}
                onChange={(e) => setHasTraceGap(e.target.checked)}
              />
              <span>存在流向追溯缺口需人工复核</span>
            </label>
            {hasTraceGap ? (
              <label className="field field-full">
                <span>追溯缺口说明</span>
                <input
                  value={traceGapDetail}
                  onChange={(e) => setTraceGapDetail(e.target.value)}
                  required
                />
              </label>
            ) : null}
            <div className="form-actions">
              <ActionButton action="cancel-create" label="取消" onClick={() => setShowCreate(false)} />
              <button
                type="submit"
                className="button primary"
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? "登记中..." : "创建并核查范围"}
              </button>
            </div>
          </form>
          {createMutation.error ? <ErrorPanel error={createMutation.error} operation="write" /> : null}
        </Panel>
      ) : null}

      <Metrics
        items={[
          { label: "召回通知总数", value: String(total) },
          {
            label: "受影响门店合计",
            value: String(items.reduce((sum, item) => sum + item.affected_store_count, 0)),
          },
          {
            label: "待处置门店任务",
            value: String(items.reduce((sum, item) => sum + item.pending_task_count, 0)),
          },
          {
            label: "已完成门店任务",
            value: String(items.reduce((sum, item) => sum + item.completed_task_count, 0)),
          },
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
        onExport={() => notices.refetch()}
        exportLabel="刷新"
        searchPlaceholder="搜索召回单号、药品或批号"
      />

      {notices.isLoading && <StatusPanel state="loading">正在读取召回记录</StatusPanel>}
      {notices.error && <ErrorPanel error={notices.error} onRead={notices.refetch} />}

      {notices.data && items.length === 0 ? (
        <EmptyState
          title="暂无药品召回通知"
          description="请清除筛选或登记新的批次召回通知。"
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
              { header: "召回编号" },
              { header: "药品与批号" },
              { header: "影响门店" },
              { header: "待办/完成" },
              { header: "追溯缺口" },
              { header: "状态", pill: true },
            ]}
            rows={items.map((item) => ({
              cells: [
                item.recall_number,
                `${item.product_name} (${item.batch_number})`,
                item.affected_store_count,
                `${item.pending_task_count}/${item.completed_task_count}`,
                item.has_trace_gap ? "存在缺口" : "已核清",
                item.status_label,
              ],
              record: item,
              target: recallTarget(item),
            }))}
            target="Q02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
          <Pagination
            total={total}
            page={page}
            pageSize={pageSize}
            hasNextPage={Boolean(notices.data?.next_cursor)}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && notices.data?.next_cursor) {
                setCursors([...cursors, notices.data.next_cursor]);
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

export function RecallScopePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedRecall(
    context,
    api,
    params.get("recall"),
  );
  const notice = detailQuery.data;
  const [verificationBasis, setVerificationBasis] = useState("已核对WMS批号出入库流水，确认实际流向清单");
  const [scopeBasis, setScopeBasis] = useState("流向门店及库存台账已全部交叉复核");

  const analyzeMutation = useMutation({
    mutationFn: () =>
      analyzeNotice(api, resolvedId!, idempotencyKey("recall-analyze"), new AbortController().signal),
  });

  const resolveGapMutation = useMutation({
    mutationFn: () =>
      resolveNoticeGap(
        api,
        resolvedId!,
        verificationBasis.trim(),
        idempotencyKey("recall-resolve"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "recall-notice", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const confirmMutation = useMutation({
    mutationFn: () =>
      confirmNoticeScope(
        api,
        resolvedId!,
        scopeBasis.trim(),
        idempotencyKey("recall-confirm"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "recall-notice", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="召回范围核查"
        back={{ id: "Q01", label: "质量召回" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#Q03?recall=${encodeURIComponent(resolvedId)}`}
              label="进入任务分配"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={recallSections(resolvedId)} currentId="Q02" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换召回通知">
          <label className="field">
            <span>通知编号</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/Q02?recall=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.recall_id} value={item.recall_id}>
                  {item.recall_number} · {item.product_name} ({item.batch_number})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <SelectedRecordStatus list={listQuery} detail={detailQuery} selected={resolvedId} emptyText="当前范围没有召回记录。" />

      {notice ? (
        <div className="configuration">
          <Panel
            title="追溯缺口与范围判定"
            action={
              <ActionButton
                action="analyze-recall"
                label={analyzeMutation.isPending ? "模型分析中..." : "调用模型梳理流向风险"}
                onClick={() => analyzeMutation.mutate()}
              />
            }
          >
            <Facts
              fields={{
                召回编号: notice.recall_number,
                通知版本: notice.notice_version,
                药品SKU: `${notice.product_name} (${notice.sku})`,
                涉事批号: notice.batch_number,
                追溯缺口状态: notice.has_trace_gap ? "存在缺口（需先核销后才可确认范围）" : "无缺口",
                缺口详情: notice.trace_gap_detail ?? "无",
                范围确认状态: notice.scope_confirmed ? "已确认" : "未确认",
                状态: notice.status_label,
              }}
            />

            {analyzeMutation.data ? (
              <Facts
                fields={{
                  模型摘要: analyzeMutation.data.summary,
                  未决风险点: analyzeMutation.data.unresolved_gaps.join("；") || "无",
                  模型运行ID: analyzeMutation.data.model_run_id ?? "未提供",
                  调用ID: analyzeMutation.data.model_call_id ?? "未提供",
                  模型版本: analyzeMutation.data.model_version ?? "未提供",
                }}
              />
            ) : null}
            {analyzeMutation.error ? <ErrorPanel error={analyzeMutation.error} /> : null}

            {notice.has_trace_gap ? (
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  resolveGapMutation.mutate();
                }}
              >
                <label className="field field-full">
                  <span>缺口核查凭证依据</span>
                  <input
                    value={verificationBasis}
                    onChange={(e) => setVerificationBasis(e.target.value)}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button primary"
                    disabled={resolveGapMutation.isPending}
                  >
                    {resolveGapMutation.isPending ? "核销中..." : "标记追溯缺口已核清"}
                  </button>
                </div>
              </form>
            ) : null}
            {resolveGapMutation.error ? <ErrorPanel error={resolveGapMutation.error} /> : null}

            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                confirmMutation.mutate();
              }}
            >
              <label className="field field-full">
                <span>范围确认依据</span>
                <input
                  value={scopeBasis}
                  onChange={(e) => setScopeBasis(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={confirmMutation.isPending || notice.scope_confirmed}
                >
                  {notice.scope_confirmed
                    ? "召回范围已确认"
                    : confirmMutation.isPending
                      ? "确认中..."
                      : "确认最终召回范围"}
                </button>
              </div>
            </form>
            {confirmMutation.error ? <ErrorPanel error={confirmMutation.error} /> : null}
          </Panel>

          <Panel title="受影响门店明细">
            <RecordTable
              columns={[
                { header: "门店编号" },
                { header: "门店名称" },
                { header: "涉事数量" },
                { header: "当前状态", pill: true },
              ]}
              rows={notice.tasks.map((task) => ({
                cells: [task.store_id, task.store_name, task.target_qty, taskProgress(task)],
              }))}
              target="Q03"
            />
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function RecallAssignPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedRecall(
    context,
    api,
    params.get("recall"),
  );
  const notice = detailQuery.data;

  const [assigneeName, setAssigneeName] = useState("华东区质控专员-陈明");
  const [deadlineAt, setDeadlineAt] = useState("2026-12-03T18:00:00Z");
  const [requirement, setRequirement] = useState("立即冻结涉事批号上架库存并封存待检");
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);

  const assignMutation = useMutation({
    mutationFn: () =>
      assignNoticeTasks(
        api,
        resolvedId!,
        {
          assignee_name: assigneeName.trim(),
          deadline_at: deadlineAt.trim(),
          requirement: requirement.trim(),
          task_ids: selectedTaskIds.length > 0 ? selectedTaskIds : null,
        },
        idempotencyKey("recall-assign"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "recall-notice", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const toggleTask = (taskId: string) => {
    setSelectedTaskIds((prev) =>
      prev.includes(taskId) ? prev.filter((id) => id !== taskId) : [...prev, taskId],
    );
  };

  return (
    <>
      <PageHead
        title="召回分配"
        back={{ id: "Q02", label: "召回范围核查" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#Q04?recall=${encodeURIComponent(resolvedId)}`}
              label="查看处置结果"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={recallSections(resolvedId)} currentId="Q03" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择召回单">
          <label className="field">
            <span>召回通知</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/Q03?recall=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.recall_id} value={item.recall_id}>
                  {item.recall_number} · {item.product_name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <SelectedRecordStatus list={listQuery} detail={detailQuery} selected={resolvedId} emptyText="当前范围没有召回记录。" />

      {notice ? (
        <div className="configuration">
          <Panel title="下发门店处置任务">
            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                assignMutation.mutate();
              }}
            >
              <label className="field">
                <span>处置负责人</span>
                <input
                  value={assigneeName}
                  onChange={(e) => setAssigneeName(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>截止时间 (ISO8601)</span>
                <input
                  value={deadlineAt}
                  onChange={(e) => setDeadlineAt(e.target.value)}
                  required
                />
              </label>
              <label className="field field-full">
                <span>下发处置要求</span>
                <textarea
                  rows={3}
                  value={requirement}
                  onChange={(e) => setRequirement(e.target.value)}
                  required
                />
              </label>
              <div className="form-grid field-full">
                <span className="caption">
                  勾选需要分配的门店（未勾选则默认全部分配）
                </span>
                {notice.tasks.map((task) => (
                  <label key={task.task_id} className="field checkbox">
                    <input
                      type="checkbox"
                      checked={selectedTaskIds.includes(task.task_id)}
                      onChange={() => toggleTask(task.task_id)}
                    />
                    <span>
                      {task.store_name} ({task.store_id}) · 涉事数量 {task.target_qty} ·{" "}
                      {taskProgress(task)}
                    </span>
                  </label>
                ))}
              </div>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={assignMutation.isPending}
                >
                  {assignMutation.isPending ? "分配中..." : "确认下发门店任务"}
                </button>
              </div>
            </form>
            {assignMutation.error ? <ErrorPanel error={assignMutation.error} /> : null}
          </Panel>

          <Panel title="当前分配进展">
            <RecordTable
              columns={[
                { header: "门店" },
                { header: "负责人" },
                { header: "涉事数量" },
                { header: "状态", pill: true },
              ]}
              rows={notice.tasks.map((task) => ({
                cells: [
                  task.store_name,
                  task.assignee_name ?? "未分配",
                  task.target_qty,
                  taskProgress(task),
                ],
              }))}
              target="Q04"
            />
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function RecallDisposalPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedRecall(
    context,
    api,
    params.get("recall"),
  );
  const notice = detailQuery.data;

  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [quarantinedQty, setQuarantinedQty] = useState(12);
  const [disposedQty, setDisposedQty] = useState(12);
  const [evidenceNote, setEvidenceNote] = useState("已完成批号盘点封存并移交质控退库区");
  const [sourceDisposalRef, setSourceDisposalRef] = useState("WMS-DISP-2026001");

  const activeTaskId = selectedTaskId || notice?.tasks[0]?.task_id || "";

  const disposalMutation = useMutation({
    mutationFn: () =>
      recordTaskDisposal(
        api,
        activeTaskId,
        {
          quarantined_qty: Number(quarantinedQty),
          disposed_qty: Number(disposedQty),
          evidence_note: evidenceNote.trim(),
          source_disposal_ref: sourceDisposalRef.trim() || null,
        },
        idempotencyKey("recall-disposal"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "recall-notice", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="召回处置结果"
        back={{ id: "Q03", label: "召回分配" }}
      />
      <SectionNav items={recallSections(resolvedId)} currentId="Q04" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择召回单">
          <label className="field">
            <span>召回通知</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/Q04?recall=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.recall_id} value={item.recall_id}>
                  {item.recall_number} · {item.product_name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <SelectedRecordStatus list={listQuery} detail={detailQuery} selected={resolvedId} emptyText="当前范围没有召回记录。" />

      {notice ? (
        <>
          <Metrics
            items={[
              { label: "受影响门店", value: String(notice.affected_store_count) },
              { label: "待处置门店", value: String(notice.pending_task_count) },
              { label: "已完成门店", value: String(notice.completed_task_count) },
              { label: "通知总状态", value: notice.status_label },
            ]}
          />

          <div className="configuration">
            <Panel title="登记门店封存与处置凭据">
              <form
                className="form-grid"
                onSubmit={(event) => {
                  event.preventDefault();
                  disposalMutation.mutate();
                }}
              >
                <label className="field field-full">
                  <span>选择处置门店任务</span>
                  <select
                    value={activeTaskId}
                    onChange={(e) => setSelectedTaskId(e.target.value)}
                    required
                  >
                    {notice.tasks.map((task) => (
                      <option key={task.task_id} value={task.task_id}>
                        {task.store_name} ({task.store_id}) · 目标 {task.target_qty} ·{" "}
                        {taskProgress(task)}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>封存数量</span>
                  <input
                    type="number"
                    min={0}
                    value={quarantinedQty}
                    onChange={(e) => setQuarantinedQty(Number(e.target.value))}
                    required
                  />
                </label>
                <label className="field">
                  <span>已处置/退库数量</span>
                  <input
                    type="number"
                    min={0}
                    value={disposedQty}
                    onChange={(e) => setDisposedQty(Number(e.target.value))}
                    required
                  />
                </label>
                <label className="field">
                  <span>原系统处置单号</span>
                  <input
                    value={sourceDisposalRef}
                    onChange={(e) => setSourceDisposalRef(e.target.value)}
                  />
                </label>
                <label className="field field-full">
                  <span>处置与核验证明说明</span>
                  <textarea
                    rows={3}
                    value={evidenceNote}
                    onChange={(e) => setEvidenceNote(e.target.value)}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button primary"
                    disabled={disposalMutation.isPending || !activeTaskId}
                  >
                    {disposalMutation.isPending ? "保存中..." : "提交门店处置结果"}
                  </button>
                </div>
              </form>
              {disposalMutation.error ? <ErrorPanel error={disposalMutation.error} /> : null}
            </Panel>

            <Panel title="各门店处置汇总">
              <RecordTable
                columns={[
                  { header: "门店名称" },
                  { header: "目标数量" },
                  { header: "封存/处置" },
                  { header: "原单号" },
                  { header: "状态", pill: true },
                ]}
                rows={notice.tasks.map((task) => ({
                  cells: [
                    task.store_name,
                    task.target_qty,
                    `${task.quarantined_qty} / ${task.disposed_qty}`,
                    task.source_disposal_ref ?? "-",
                    taskProgress(task),
                  ],
                }))}
                target="Q04"
              />
            </Panel>
          </div>
        </>
      ) : null}
    </>
  );
}
