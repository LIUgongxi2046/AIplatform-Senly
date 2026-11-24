import { useEffect, useRef, useState } from "react";
import { listNotifications } from "./api";
import { useNotificationRevision } from "../../app/useNotificationDelivery";
import type { NotificationFilters, NotificationView } from "./api";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ALL_FILTER,
  EmptyState,
  PageHead,
  Pagination,
  RecordTable,
  StatusPanel,
  Toolbar,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { useLoad } from "./common";
import {
  notificationCells,
  notificationColumns,
  useNotificationExport,
} from "./useNotificationExport";
import {
  notificationSourceHref,
  useNotificationAction,
} from "./useNotificationAction";

export default function NotificationsPage({
  api,
  context,
  navigation,
}: ScreenProps) {
  const [active, setActive] = useState(ALL_FILTER);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [jumpPending, setJumpPending] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const [readAttempt, setReadAttempt] = useState(0);
  const notificationRevision = useNotificationRevision(context);
  const jumpController = useRef<AbortController | null>(null);
  const action = useNotificationAction(api, context);
  const exporting = useNotificationExport(api, context);
  useEffect(() => () => jumpController.current?.abort(), []);
  const filters: NotificationFilters = {
    limit: pageSize,
    ...(active === "未读" ? { read_state: "UNREAD" as const } : {}),
    ...(active === "已读" ? { read_state: "READ" as const } : {}),
    ...(query.trim() ? { search: query.trim() } : {}),
  };
  const readPage = async (cursor: string | null, signal: AbortSignal) => {
    const result = await listNotifications(api, context, signal, {
      ...filters,
      cursor,
    });
    signal.throwIfAborted();
    return result;
  };
  const cursor = cursors[page - 1] ?? null;
  const data = useLoad(
    (signal) => readPage(cursor, signal),
    [
      api,
      context.request_epoch,
      active,
      query,
      pageSize,
      cursor,
      readAttempt,
      notificationRevision,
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
    if (jumpPending || data.status !== "ready") return;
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
            ? data.data
            : await readPage(positions[index] ?? null, controller.signal);
        controller.signal.throwIfAborted();
        if (!current.next_cursor) {
          if (target === null) break;
          throw new Error("目标页码超出当前通知范围");
        }
        if (positions.includes(current.next_cursor))
          throw new Error("通知cursor重复，无法继续分页");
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
        setJumpPending(false);
        setActionError(failure);
      },
    );
  };
  const items = data.status === "ready" ? data.data.items : [];
  const first = items[0];
  const open = (item: NotificationView) => action.open(item);
  const delivery = {
    Pending: "待发送",
    Deferred: "等待静默结束",
    Sent: "已发送",
    Delivered: "已送达",
    Failed: "发送失败",
    Unknown: "送达待核查",
    Suppressed: "已停止提醒",
  };
  return (
    <>
      <PageHead
        title="通知中心"
        breadcrumb={navigation?.breadcrumb}
        backHref="#H01"
        actions={
          first && !action.pending && !jumpPending ? (
            <a
              className="button primary"
              href={notificationSourceHref(first)}
              onClick={(event) => {
                event.preventDefault();
                open(first);
              }}
            >
              打开关联任务
            </a>
          ) : (
            <button type="button" className="button primary" disabled>
              打开关联任务
            </button>
          )
        }
      />
      {navigation?.secondary}
      <Toolbar
        statuses={["未读", "已读"]}
        activeStatus={active}
        onStatusChange={(value) => {
          reset();
          setActive(value);
        }}
        query={query}
        onQueryChange={(value) => {
          reset();
          setQuery(value);
        }}
        onExport={() => {
          if (data.status !== "ready") return;
          const { read_state, search } = filters;
          exporting.start(
            { ...(read_state && { read_state }), ...(search && { search }) },
            items.map((item) => item.resource_id),
          );
        }}
      />
      {exporting.message && <p role="status">{exporting.message}</p>}
      {exporting.error !== null && <ErrorPanel error={exporting.error} />}
      {actionError !== null && <ErrorPanel error={actionError} />}
      {action.error !== null && <ErrorPanel error={action.error} />}
      {(action.error !== null || data.status === "error") && (
        <button
          type="button"
          className="button"
          onClick={() => {
            action.prepareReread();
            reset();
            setReadAttempt((value) => value + 1);
          }}
        >
          重新读取通知
        </button>
      )}
      <div id="record-results" aria-busy={action.pending || jumpPending}>
        {data.status === "loading" && <StatusPanel state="loading" />}
        {data.status === "error" && <ErrorPanel error={data.error} />}
        {data.status === "ready" &&
          (items.length === 0 ? (
            <EmptyState
              title="没有找到相关记录"
              onClear={() => {
                reset();
                setQuery("");
                setActive(ALL_FILTER);
              }}
            />
          ) : (
            <div className="panel">
              <RecordTable
                columns={notificationColumns.map((header) => ({ header }))}
                rows={items.map((item) => ({
                  cells: notificationCells(item),
                  cellTitles: [
                    undefined,
                    undefined,
                    undefined,
                    undefined,
                    delivery[item.delivery_status],
                  ],
                  record: item,
                  target: item.source_kind === "CASE" ? "C11" : "R02",
                }))}
                target="R02"
                onOpen={(row) => open(row.record as NotificationView)}
              />
              <Pagination
                total={data.data.total_count ?? null}
                page={page}
                pageSize={pageSize}
                hasNextPage={data.data.next_cursor !== null}
                onPageChange={(value) => goTo(value)}
                onLastPage={() => goTo(null)}
                onPageSizeChange={(size) => {
                  reset();
                  setPageSize(size);
                }}
              />
            </div>
          ))}
      </div>
    </>
  );
}
