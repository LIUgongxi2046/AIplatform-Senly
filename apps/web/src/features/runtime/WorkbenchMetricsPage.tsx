import { useState } from "react";
import { useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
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
import { getSummary, listRuns, listWaits } from "./api";

const WORKBENCH_SECTIONS = [
  { id: "H01", label: "工作台概览" },
  { id: "H02", label: "统计明细" },
];

const RUN_STATE_FILTERS: Record<string, string | undefined> = {
  [ALL_FILTER]: undefined,
  运行中: "Running",
  等待人工: "Waiting",
  已完成: "Succeeded",
  已失败: "Failed",
  已取消: "Cancelled",
};

export default function WorkbenchMetricsPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);

  const cursor = cursors[page - 1] ?? null;

  const summaryQuery = useQuery({
    queryKey: resourceKey(context, "runtime-summary-detail"),
    queryFn: ({ signal }) => getSummary(api, signal),
  });

  const runsQuery = useQuery({
    queryKey: resourceKey(context, "runtime-runs-metrics", {
      activeStatus,
      searchText,
      cursor,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listRuns(api, signal, {
        execution_state: RUN_STATE_FILTERS[activeStatus] ?? null,
        search: searchText.trim() || null,
        cursor,
        limit: pageSize,
      }),
  });

  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "runtime-waits-pending"),
    queryFn: ({ signal }) => listWaits(api, signal, { status: "Pending", limit: 20 }),
  });

  const summary = summaryQuery.data;
  const runs = runsQuery.data?.items ?? [];
  const waits = waitsQuery.data?.items ?? [];

  return (
    <div data-workspace-v7="">
      <PageHead
        title="统计明细"
        back={{ id: "H01", label: "业务工作台" }}
        actions={
          <ActionLink href="#R01" label="查看运行台账" kind="button" />
        }
      />
      <SectionNav items={WORKBENCH_SECTIONS} currentId="H02" />

      {summaryQuery.error ? <ErrorPanel error={summaryQuery.error} /> : null}
      {runsQuery.error ? <ErrorPanel error={runsQuery.error} /> : null}
      {waitsQuery.error ? <ErrorPanel error={waitsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "累计运行总数", value: String(summary?.total ?? 0) },
          { label: "已完成任务", value: String(summary?.states.Succeeded ?? 0) },
          { label: "待人工处理项", value: String(summary?.pending_waits ?? waits.length) },
          {
            label: "失败/取消",
            value: String((summary?.states.Failed ?? 0) + (summary?.states.Cancelled ?? 0)),
          },
        ]}
      />

      {summary ? (
        <div className="section-space">
          <Panel title="执行状态分布快照">
            <Facts
              fields={{
                统计时点: summary.as_of,
                排队中: String(summary.states.Queued ?? 0),
                运行中: String(summary.states.Running ?? 0),
                等待中: String(summary.states.Waiting ?? 0),
                已成功: String(summary.states.Succeeded ?? 0),
                已失败: String(summary.states.Failed ?? 0),
                已取消: String(summary.states.Cancelled ?? 0),
              }}
            />
          </Panel>
        </div>
      ) : null}

      <Toolbar
        statuses={Object.keys(RUN_STATE_FILTERS)}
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
        onExport={() => {
          summaryQuery.refetch();
          runsQuery.refetch();
          waitsQuery.refetch();
        }}
        exportLabel="刷新数据"
        searchPlaceholder="搜索运行ID或用途"
      />

      {runsQuery.data && runs.length === 0 ? (
        <EmptyState
          title="暂无运行统计记录"
          description="当前筛选条件下没有运行实例。"
          onClear={() => {
            setActiveStatus(ALL_FILTER);
            setSearchText("");
            setCursors([null]);
            setPage(1);
          }}
        />
      ) : null}

      {runs.length > 0 ? (
        <section className="panel section-space">
          <RecordTable
            columns={[
              { header: "运行ID" },
              { header: "执行状态", pill: true },
              { header: "应用清单" },
              { header: "业务状态" },
              { header: "创建时间" },
            ]}
            rows={runs.map((item) => ({
              cells: [
                item.run_id,
                item.execution_state,
                item.manifest_id.slice(0, 8),
                item.business_state.state ?? item.metering_state,
                item.created_at,
              ],
              record: item,
              target: `/R02?run=${encodeURIComponent(item.run_id)}`,
            }))}
            target="R02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
          <Pagination
            total={null}
            hasNextPage={Boolean(runsQuery.data?.next_cursor)}
            onLastPage={() => {}}
            page={page}
            pageSize={pageSize}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && runsQuery.data?.next_cursor) {
                setCursors([...cursors, runsQuery.data.next_cursor]);
              }
              setPage(nextPage);
            }}
            onPageSizeChange={(size) => {
              setPageSize(size);
              setCursors([null]);
              setPage(1);
            }}
          />
        </section>
      ) : null}
    </div>
  );
}
