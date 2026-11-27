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
  Pagination,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import { ApiError } from "../../lib/api";
import { getRecovery } from "../data/api";
import {
  cancelRun,
  checkStatus,
  getRun,
  getStepEvidence,
  getSummary,
  getTechnical,
  listNotifications,
  listRunAudit,
  listRuns,
  listStepSpans,
  listRunWaits,
  listTechnicalRuns,
  listWaits,
} from "./api";

const OBSERVABILITY_SECTIONS = [
  { id: "V01", label: "运行观测" },
  { id: "V02", label: "链路查询" },
  { id: "V03", label: "告警中心" },
  { id: "V04", label: "告警处置" },
  { id: "V05", label: "完整性核对" },
  { id: "V06", label: "恢复验证" },
];

function keyId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function ObservabilityOverviewPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const summaryQuery = useQuery({
    queryKey: resourceKey(context, "obs-summary"),
    queryFn: ({ signal }) => getSummary(api, signal),
  });
  const techRunsQuery = useQuery({
    queryKey: resourceKey(context, "obs-tech-runs"),
    queryFn: ({ signal }) =>
      listTechnicalRuns(api, signal, {
        project_id: null,
        kind: null,
        execution_state: null,
        search: null,
        search_ref: [],
        cursor: null,
      }),
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "obs-waits"),
    queryFn: ({ signal }) => listWaits(api, signal, { status: "Pending", limit: 20 }),
  });

  const summary = summaryQuery.data;
  const items = techRunsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="运行观测"
        actions={
          <ActionLink href="#V02" label="链路与 Span 查询" kind="button primary" />
        }
      />
      <SectionNav items={OBSERVABILITY_SECTIONS} currentId="V01" />

      {summaryQuery.error ? <ErrorPanel error={summaryQuery.error} /> : null}
      {techRunsQuery.error ? <ErrorPanel error={techRunsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "累计运行数", value: String(summary?.total ?? 0) },
          { label: "运行中/排队", value: String((summary?.states.Running ?? 0) + (summary?.states.Queued ?? 0)) },
          { label: "待处理阻塞", value: String(summary?.pending_waits ?? waitsQuery.data?.items.length ?? 0) },
          { label: "失败/未知终态", value: String((summary?.states.Failed ?? 0) + (summary?.states.Unknown ?? 0)) },
        ]}
      />

      <Panel title="技术调试与生产运行观测台账">
        {items.length > 0 ? (
          <RecordTable
            columns={[
              { header: "运行ID" },
              { header: "运行分类" },
              { header: "应用标识" },
              { header: "执行状态", pill: true },
              { header: "发生时间" },
            ]}
            rows={items.map((item) => ({
              cells: [
                item.run_id,
                item.kind,
                item.application_id.slice(0, 8),
                item.execution_state,
                item.created_at,
              ],
              target: `/V02?run=${encodeURIComponent(item.run_id)}`,
            }))}
            target="V02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">当前范围暂无技术运行实例。</p>
        )}
      </Panel>
    </>
  );
}

export function TraceQueryPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");
  const [searchText, setSearchText] = useState("");
  const [stateFilter, setStateFilter] = useState(ALL_FILTER);

  const listQuery = useQuery({
    queryKey: resourceKey(context, "obs-trace-runs", { searchText, stateFilter }),
    queryFn: ({ signal }) =>
      listTechnicalRuns(api, signal, {
        project_id: null,
        kind: null,
        execution_state: stateFilter === ALL_FILTER ? null : (stateFilter as "Running" | "Failed" | "Succeeded" | "Unknown"),
        search: searchText.trim() || null,
        search_ref: [],
        cursor: null,
      }),
  });
  const selectedRunId = runParam || listQuery.data?.items[0]?.run_id || null;

  const techQuery = useQuery({
    queryKey: resourceKey(context, "obs-trace-tech", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => getTechnical(api, selectedRunId!, signal),
  });
  const spansQuery = useQuery({
    queryKey: resourceKey(context, "obs-trace-spans", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => listStepSpans(api, selectedRunId!, signal),
  });

  const [selectedSpan, setSelectedSpan] = useState<{ stepId: string | null; spanId: string | null } | null>(null);
  const evidenceQuery = useQuery({
    queryKey: resourceKey(context, "obs-step-evidence", { selectedRunId, selectedSpan }),
    enabled: Boolean(selectedRunId && selectedSpan),
    queryFn: ({ signal }) =>
      getStepEvidence(
        api,
        selectedRunId!,
        selectedSpan!.stepId,
        selectedSpan!.spanId,
        signal,
      ),
  });

  const spans = spansQuery.data?.items ?? [];
  const tech = techQuery.data;

  return (
    <>
      <PageHead
        title="链路查询"
        back={{ id: "V01", label: "运行观测" }}
      />
      <SectionNav items={OBSERVABILITY_SECTIONS} currentId="V02" />

      <Toolbar
        statuses={[ALL_FILTER, "Running", "Succeeded", "Failed", "Unknown"]}
        activeStatus={stateFilter}
        onStatusChange={setStateFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => listQuery.refetch()}
        exportLabel="刷新链路"
        searchPlaceholder="搜索运行ID、trace_id 或步骤"
      />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择跟踪运行">
          <label className="field">
            <span>Run 实例</span>
            <select
              value={selectedRunId ?? ""}
              onChange={(e) => navigate(`/V02?run=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.run_id} value={item.run_id}>
                  {item.run_id} · {item.execution_state} · {item.kind}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {techQuery.error ? <ErrorPanel error={techQuery.error} /> : null}

      {tech ? (
        <div className="configuration">
          <Panel title="步骤执行与 Span 链表">
            <Facts
              fields={{
                运行ID: tech.run.run_id,
                执行状态: tech.run.execution_state,
                步骤总数: String(tech.steps.length),
                Span总数: String(spans.length),
                统计时点: tech.as_of,
              }}
            />
            {spans.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "Trace ID" },
                  { header: "Span ID" },
                  { header: "Step ID" },
                  { header: "Call ID" },
                ]}
                rows={spans.map((sp) => ({
                  cells: [sp.trace_id, sp.span_id, sp.step_id, sp.call_id],
                  record: sp,
                }))}
                target="V02"
                onOpen={(row) => {
                  const rec = row.record as { step_id?: string; span_id?: string } | undefined;
                  if (rec) {
                    setSelectedSpan({
                      stepId: rec.step_id ?? null,
                      spanId: rec.span_id ?? null,
                    });
                  }
                }}
              />
            ) : (
              <p className="caption">该运行暂无记录的模型或工具 Span。</p>
            )}
          </Panel>

          <Panel title="节点执行与证据检查">
            {evidenceQuery.data ? (
              <Facts
                fields={{
                  Step状态: evidenceQuery.data.step.status,
                  Span关联: evidenceQuery.data.span?.span_id ?? "无",
                  尝试次数: String(evidenceQuery.data.attempts.length),
                  关联等待数: String(evidenceQuery.data.waits.length),
                }}
              />
            ) : (
              <p className="caption">点击左侧任意 Span 行即可加载关联调用与审计证据。</p>
            )}
            {tech.steps.length > 0 ? (
              <RecordTable
                columns={[
                  { header: "节点标识" },
                  { header: "序号" },
                  { header: "队列" },
                  { header: "状态", pill: true },
                ]}
                rows={tech.steps.map((st) => ({
                  cells: [st.node_key, st.activation_no, st.queue, st.status],
                }))}
                target="R06"
              />
            ) : null}
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function AlertCenterPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const failedRunsQuery = useQuery({
    queryKey: resourceKey(context, "obs-failed-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { execution_state: "Failed", limit: 15 }),
  });
  const unknownRunsQuery = useQuery({
    queryKey: resourceKey(context, "obs-unknown-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { execution_state: "Unknown", limit: 15 }),
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "obs-pending-waits"),
    queryFn: ({ signal }) => listWaits(api, signal, { status: "Pending", limit: 15 }),
  });
  const notificationsQuery = useQuery({
    queryKey: resourceKey(context, "obs-notifications"),
    queryFn: ({ signal }) => listNotifications(api, context, signal, { limit: 15 }),
  });

  const alerts = [
    ...(failedRunsQuery.data?.items ?? []),
    ...(unknownRunsQuery.data?.items ?? []),
  ];

  return (
    <>
      <PageHead
        title="告警中心"
        back={{ id: "V01", label: "运行观测" }}
        actions={
          <ActionLink href="#V04" label="前往告警处置" kind="button primary" />
        }
      />
      <SectionNav items={OBSERVABILITY_SECTIONS} currentId="V03" />

      <Metrics
        items={[
          { label: "失败/未知运行告警", value: String(alerts.length) },
          { label: "待人工确认阻塞", value: String(waitsQuery.data?.items.length ?? 0) },
          { label: "系统通知提醒", value: String(notificationsQuery.data?.items.length ?? 0) },
          { label: "告警统计", value: "实时持久化" },
        ]}
      />

      {failedRunsQuery.error ? <ErrorPanel error={failedRunsQuery.error} /> : null}
      {unknownRunsQuery.error ? <ErrorPanel error={unknownRunsQuery.error} /> : null}

      <Panel title="异常与结果未知运行队列">
        {alerts.length > 0 ? (
          <RecordTable
            columns={[
              { header: "运行ID" },
              { header: "执行状态", pill: true },
              { header: "业务状态" },
              { header: "审计状态", pill: true },
              { header: "创建时间" },
            ]}
            rows={alerts.map((run) => ({
              cells: [
                run.run_id,
                run.execution_state,
                run.business_state.state ?? "-",
                run.audit_state,
                run.created_at,
              ],
              target: `/V04?run=${encodeURIComponent(run.run_id)}`,
            }))}
            target="V04"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="当前暂无失败或结果未知运行告警"
            description="所有已监控运行均处于正常或已终结状态。"
            onClear={() => {
              failedRunsQuery.refetch();
              unknownRunsQuery.refetch();
            }}
          />
        )}
      </Panel>
    </>
  );
}

export function AlertHandlingPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");

  const runsQuery = useQuery({
    queryKey: resourceKey(context, "obs-handling-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 20 }),
  });
  const selectedRunId = runParam || runsQuery.data?.items[0]?.run_id || null;

  const runQuery = useQuery({
    queryKey: resourceKey(context, "obs-handling-run", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => getRun(api, selectedRunId!, signal),
  });
  const statusCheckQuery = useQuery({
    queryKey: resourceKey(context, "obs-handling-check", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => checkStatus(api, selectedRunId!, signal),
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "obs-handling-waits", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => listRunWaits(api, selectedRunId!, signal),
  });

  const cancelMutation = useMutation({
    mutationFn: () =>
      cancelRun(
        api,
        runQuery.data!.run_id,
        runQuery.data!.version,
        "开发值守人员从告警处置页面终止异常运行",
        keyId("v04-cancel"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      runQuery.refetch();
      statusCheckQuery.refetch();
    },
  });

  const run = runQuery.data;

  return (
    <>
      <PageHead
        title="告警处置"
        back={{ id: "V03", label: "告警中心" }}
        actions={
          selectedRunId ? (
            <ActionLink
              href={`#R02?run=${encodeURIComponent(selectedRunId)}`}
              label="查看运行详情"
              kind="button"
            />
          ) : null
        }
      />
      <SectionNav items={OBSERVABILITY_SECTIONS} currentId="V04" />

      {runsQuery.data && runsQuery.data.items.length > 0 ? (
        <Panel title="选择待处置运行">
          <label className="field">
            <span>Run ID</span>
            <select
              value={selectedRunId ?? ""}
              onChange={(e) => navigate(`/V04?run=${encodeURIComponent(e.target.value)}`)}
            >
              {runsQuery.data.items.map((item) => (
                <option key={item.run_id} value={item.run_id}>
                  {item.run_id} · {item.execution_state} · 审计:{item.audit_state}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {run ? (
        <Panel
          title="运行状态核查与止损操作"
          action={
            !["Succeeded", "Failed", "Cancelled"].includes(run.execution_state) ? (
              <ActionButton
                action="stop-alert-run"
                label={cancelMutation.isPending ? "终止中..." : "立即取消运行"}
                primary
                onClick={() => cancelMutation.mutate()}
              />
            ) : undefined
          }
        >
          <Facts
            fields={{
              运行ID: run.run_id,
              执行状态: run.execution_state,
              业务状态: run.business_state.state ?? "无",
              计量状态: run.metering_state,
              审计状态: run.audit_state,
              关联等待数: String(waitsQuery.data?.items.length ?? 0),
            }}
          />
          {cancelMutation.error ? <ErrorPanel error={cancelMutation.error} /> : null}
          {statusCheckQuery.data ? (
            <RecordTable
              columns={[
                { header: "核查项" },
                { header: "核查结果", pill: true },
                { header: "证据引用" },
                { header: "明细" },
              ]}
              rows={statusCheckQuery.data.checks.map((chk) => ({
                cells: [chk.name, chk.state, chk.evidence_ref ?? "-", chk.detail],
              }))}
              target="V05"
            />
          ) : null}
        </Panel>
      ) : null}
    </>
  );
}

export function IntegrityCheckPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "obs-integrity-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 20 }),
  });
  const selectedRunId = runParam || runsQuery.data?.items[0]?.run_id || null;

  const statusCheckQuery = useQuery({
    queryKey: resourceKey(context, "obs-integrity-check", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => checkStatus(api, selectedRunId!, signal),
  });
  const auditQuery = useQuery({
    queryKey: resourceKey(context, "obs-integrity-audit", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => listRunAudit(api, selectedRunId!, undefined, signal),
  });

  const checks = statusCheckQuery.data?.checks ?? [];

  return (
    <>
      <PageHead
        title="完整性核对"
        back={{ id: "V01", label: "运行观测" }}
        actions={
          <ActionLink href="#V06" label="恢复验证" kind="button primary" />
        }
      />
      <SectionNav items={OBSERVABILITY_SECTIONS} currentId="V05" />

      {runsQuery.data && runsQuery.data.items.length > 0 ? (
        <Panel title="选择核对运行">
          <label className="field">
            <span>运行记录</span>
            <select
              value={selectedRunId ?? ""}
              onChange={(e) => navigate(`/V05?run=${encodeURIComponent(e.target.value)}`)}
            >
              {runsQuery.data.items.map((item) => (
                <option key={item.run_id} value={item.run_id}>
                  {item.run_id} · 执行:{item.execution_state} · 计量:{item.metering_state} · 审计:{item.audit_state}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {statusCheckQuery.error ? <ErrorPanel error={statusCheckQuery.error} /> : null}
      {statusCheckQuery.data ? (
        <Panel title="四类状态与证据完整度检查">
          <Facts
            fields={{
              运行ID: statusCheckQuery.data.run.run_id,
              执行状态: statusCheckQuery.data.run.execution_state,
              计量状态: statusCheckQuery.data.run.metering_state,
              审计状态: statusCheckQuery.data.run.audit_state,
              核查时间: statusCheckQuery.data.checked_at,
              审计事件总数: String(auditQuery.data?.items.length ?? 0),
            }}
          />
          <RecordTable
            columns={[
              { header: "检查维度" },
              { header: "状态", pill: true },
              { header: "证据引用" },
              { header: "说明" },
            ]}
            rows={checks.map((c) => ({
              cells: [c.name, c.state, c.evidence_ref ?? "-", c.detail],
            }))}
            target="V05"
          />
        </Panel>
      ) : null}
    </>
  );
}

export function RecoveryVerificationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "obs-recovery-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 20 }),
  });
  const selectedRunId = runParam || runsQuery.data?.items[0]?.run_id || null;

  const recoveryQuery = useQuery({
    queryKey: resourceKey(context, "obs-data-recovery", selectedRunId),
    queryFn: async ({ signal }) => {
      try {
        return await getRecovery(api, selectedRunId, signal);
      } catch (err) {
        if (err instanceof ApiError && err.status === 403) return null;
        throw err;
      }
    },
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "obs-recovery-waits", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => listRunWaits(api, selectedRunId!, signal),
  });

  const records = recoveryQuery.data?.records ?? [];

  return (
    <>
      <PageHead
        title="恢复验证"
        back={{ id: "V05", label: "完整性核对" }}
      />
      <SectionNav items={OBSERVABILITY_SECTIONS} currentId="V06" />

      {runsQuery.data && runsQuery.data.items.length > 0 ? (
        <Panel title="选择恢复核验运行">
          <label className="field">
            <span>Run ID</span>
            <select
              value={selectedRunId ?? ""}
              onChange={(e) => navigate(`/V06?run=${encodeURIComponent(e.target.value)}`)}
            >
              {runsQuery.data.items.map((item) => (
                <option key={item.run_id} value={item.run_id}>
                  {item.run_id} · {item.execution_state}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <Panel title="数据与运行恢复演练记录">
        {recoveryQuery.error ? <ErrorPanel error={recoveryQuery.error} /> : null}
        <Facts
          fields={{
            选中运行: selectedRunId ?? "全部",
            关联人工等待: String(waitsQuery.data?.items.length ?? 0),
            已记录恢复验证数: String(records.length),
          }}
        />
        {records.length > 0 ? (
          <RecordTable
            columns={[
              { header: "恢复编号" },
              { header: "任务标题" },
              { header: "决策结果", pill: true },
              { header: "操作人" },
              { header: "核验时间" },
            ]}
            rows={records.map((rec) => ({
              cells: [
                rec.recovery_id.slice(0, 8),
                rec.task_title,
                rec.decision_label,
                rec.created_by,
                rec.created_at,
              ],
            }))}
            target="V06"
          />
        ) : (
          <p className="caption">当前范围尚无数据恢复验证记录。</p>
        )}
      </Panel>
    </>
  );
}

export function AuditIntegrityPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");
  const [page, setPage] = useState(1);
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined]);

  const runsQuery = useQuery({
    queryKey: resourceKey(context, "l14-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 20 }),
  });
  const selectedRunId = runParam || runsQuery.data?.items[0]?.run_id || null;
  const cursor = cursors[page - 1];

  const auditQuery = useQuery({
    queryKey: resourceKey(context, "l14-audit", { selectedRunId, cursor }),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => listRunAudit(api, selectedRunId!, cursor, signal),
  });

  const events = auditQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="审计完整性核查"
        back={{ id: "R01", label: "我的任务" }}
      />
      <SectionNav
        items={[
          { id: "R01", label: "运行记录" },
          { id: "R07", label: "运行审计" },
          { id: "L14", label: "审计完整性核查" },
        ]}
        currentId="L14"
      />

      {runsQuery.data && runsQuery.data.items.length > 0 ? (
        <Panel title="选择审计运行">
          <label className="field">
            <span>Run ID</span>
            <select
              value={selectedRunId ?? ""}
              onChange={(e) => {
                setCursors([undefined]);
                setPage(1);
                navigate(`/L14?run=${encodeURIComponent(e.target.value)}`);
              }}
            >
              {runsQuery.data.items.map((item) => (
                <option key={item.run_id} value={item.run_id}>
                  {item.run_id} · 审计:{item.audit_state}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {auditQuery.error ? <ErrorPanel error={auditQuery.error} /> : null}

      {events.length > 0 ? (
        <section className="panel section-space">
          <RecordTable
            columns={[
              { header: "事件类型" },
              { header: "结果", pill: true },
              { header: "完整性状态", pill: true },
              { header: "对象引用" },
              { header: "发生时间" },
            ]}
            rows={events.map((ev) => ({
              cells: [
                ev.event_type,
                ev.outcome,
                ev.integrity_state,
                ev.object_ref,
                ev.occurred_at,
              ],
            }))}
            target="L14"
          />
          <Pagination
            total={null}
            hasNextPage={Boolean(auditQuery.data?.next_cursor)}
            onLastPage={() => {}}
            page={page}
            pageSize={20}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && auditQuery.data?.next_cursor) {
                setCursors([...cursors, auditQuery.data.next_cursor]);
              }
              setPage(nextPage);
            }}
            onPageSizeChange={() => {}}
          />
        </section>
      ) : (
        <EmptyState
          title="当前运行暂无审计事件"
          description="请切换其他 Run ID 或重新刷新审计流。"
          onClear={() => auditQuery.refetch()}
        />
      )}
    </>
  );
}
