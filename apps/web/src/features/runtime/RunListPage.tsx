import { useEffect, useRef, useState } from "react";
import { listRuns } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  ALL_FILTER,
  ListScreen,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { formatMoment, openScreen, statusClass, useLoad } from "./common";
import { screenDefinition } from "./screens-data";
import TechnicalRunListPage from "./TechnicalRunListPage";

const statusFilters: Record<string, string | null> = {
  [ALL_FILTER]: null,
  运行中: "Running",
  等待人工: "WaitingHuman",
  已完成: "Succeeded",
  失败: "Failed",
  已取消: "Cancelled",
};

export default function RunListPage(props: ScreenProps) {
  return props.workbench === "developer" || props.workbench === "governance" ? (
    <TechnicalRunListPage {...props} />
  ) : (
    <BusinessRunListPage {...props} />
  );
}

export function BusinessRunListPage({ api, context, navigation }: ScreenProps) {
  const flow = context.screen_id === "F10";
  const target = flow ? "R09" : "R02";
  const screen = screenDefinition(flow ? "F10" : "R01");
  const [query, setQuery] = useState("");
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [readAttempt, setReadAttempt] = useState(0);
  const [jumpPending, setJumpPending] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const jumpController = useRef<AbortController | null>(null);
  useEffect(() => () => jumpController.current?.abort(), []);
  const readPage = async (cursor: string | null, signal: AbortSignal) => {
    const result = await listRuns(api, signal, {
      search: query.trim() || null,
      execution_state: statusFilters[activeStatus] ?? null,
      limit: pageSize,
      cursor,
    });
    signal.throwIfAborted();
    if (
      result.items.some(
        (run) =>
          run.environment_id !== context.environment_id ||
          run.organization_id !== context.organization_id,
      )
    )
      throw new Error("运行记录与当前范围不一致");
    return result;
  };
  const cursor = cursors[page - 1] ?? null;
  const runs = useLoad(
    (signal) => readPage(cursor, signal),
    [
      api,
      context.request_epoch,
      query,
      activeStatus,
      pageSize,
      cursor,
      readAttempt,
    ],
  );
  const reset = () => {
    jumpController.current?.abort();
    setJumpPending(false);
    setActionError(null);
    setCursors([null]);
    setPage(1);
  };
  const goTo = (target: number | null) => {
    if (jumpPending || runs.status !== "ready") return;
    setActionError(null);
    if (target !== null && target <= cursors.length) {
      setPage(target);
      return;
    }
    const controller = new AbortController();
    jumpController.current = controller;
    setJumpPending(true);
    const advance = async () => {
      const positions = [...cursors];
      while (target === null || positions.length < target) {
        const index = positions.length - 1;
        const current =
          index === page - 1
            ? runs.data
            : await readPage(positions[index] ?? null, controller.signal);
        controller.signal.throwIfAborted();
        if (!current.next_cursor) {
          if (target === null) break;
          throw new Error("目标页码超出当前运行记录范围");
        }
        if (positions.includes(current.next_cursor))
          throw new Error("运行记录cursor重复，无法继续分页");
        positions.push(current.next_cursor);
      }
      return positions;
    };
    void advance().then(
      (positions) => {
        if (controller.signal.aborted) return;
        setCursors(positions);
        setPage(target === null ? positions.length : target);
        setJumpPending(false);
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        setActionError(failure);
        setJumpPending(false);
      },
    );
  };
  const rows = (runs.status === "ready" ? runs.data.items : []).map((run) => ({
    cells: flow ? [
      run.run_id, formatMoment(run.created_at), statusClass(run.execution_state), "—", "查看运行",
    ] : [
      run.run_id,
      run.business_state.state ?? run.business_state.authority,
      run.manifest_id.slice(0, 8),
      formatMoment(run.created_at),
      "—",
      statusClass(run.execution_state),
    ],
    record: { run_id: run.run_id },
    target,
  }));

  return (
    <ListScreen
      screen={screen}
      breadcrumb={navigation?.breadcrumb}
      secondaryNavigation={navigation?.secondary}
      resultsContent={
        runs.status === "loading" ? (
          <StatusPanel state="loading" />
        ) : runs.status === "error" ? (
          <ErrorPanel error={runs.error} onRead={runs.reload} />
        ) : undefined
      }
      actions={
        <>
          {flow ? <>
            <ActionLink href="#F02" label="返回编排" kind="button" />
            <ActionLink href="#F05" label="节点运行记录" kind="button" />
          </> : <ActionLink href="#V02" label="服务执行链路" kind="button" />}
          <button
            className="button"
            type="button"
            onClick={() => {
              reset();
              setReadAttempt((value) => value + 1);
            }}
          >
            刷新运行记录
          </button>
          {jumpPending && <StatusPanel state="loading" />}
          {actionError !== null && <ErrorPanel error={actionError} />}
        </>
      }
      toolbar={{
        statuses: Object.keys(statusFilters).filter(
          (item) => item !== ALL_FILTER,
        ),
        activeStatus,
        onStatusChange: (status) => {
          setActiveStatus(status);
          reset();
        },
        query,
        onQueryChange: (value) => {
          setQuery(value);
          reset();
        },
        exportLabel: "受控导出尚未开放",
        statusLabel: "执行状态",
        searchLabel: "搜索运行",
        searchPlaceholder: "搜索 Run 编号或任务用途",
      }}
      table={{
        columns: flow ? [
          { header: "Run" }, { header: "开始时间" }, { header: "执行状态" }, { header: "节点" }, { header: "操作" },
        ] : [
          { header: "Run / 任务" },
          { header: "项目与来源" },
          { header: "环境 / 版本" },
          { header: "发起时间" },
          { header: "耗时" },
          { header: "执行状态" },
        ],
        rows,
        target,
        onOpen: (row) => {
          const record = row.record as { run_id?: string } | undefined;
          if (record?.run_id) openScreen(target, { run: record.run_id });
        },
      }}
      pagination={{
        total: null,
        page,
        pageSize,
        hasNextPage: runs.status === "ready" && runs.data.next_cursor !== null,
        onPageChange: (value) => goTo(value),
        onLastPage: () => goTo(null),
        onPageSizeChange: (size) => {
          setPageSize(size);
          reset();
        },
      }}
      empty={{
        title: "运行记录为空",
        description: "当前筛选范围没有可见任务，调整筛选项后重新查询。",
        onClear: () => {
          setQuery("");
          setActiveStatus(ALL_FILTER);
          reset();
        },
      }}
    />
  );
}
