import type { ReactNode } from "react";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import type { TicketEventView } from "./api";

export const ALL = "全部";

export const TICKET_STATUS_LABELS: Record<string, string> = {
  Processing: "处理中",
  PendingReply: "待回复",
  Completed: "已完成",
  Pending: "待处理",
  CrossDepartment: "跨部门处理中",
  AuthorizationPending: "授权待补充",
  FinancePending: "待财务回执",
};

export const TICKET_STATUS_OPTIONS = Object.entries(TICKET_STATUS_LABELS).map(
  ([value, label]) => ({ label, value }),
);

export const DECISION_OPTIONS = [
  { label: "通过当前版本", value: "approved" },
  { label: "退回修改", value: "returned" },
  { label: "暂缓等待事实", value: "deferred" },
];

export function formatTime(value: string | null): string {
  if (value === null || value === "") return "尚未取得";
  return value.slice(0, 16).replace("T", " ");
}

export function exportCsv(name: string, rows: string[][]): void {
  const cell = (value: string) => `"${value.replaceAll('"', '""')}"`;
  const content =
    "\uFEFF" + rows.map((row) => row.map(cell).join(",")).join("\r\n");
  const url = URL.createObjectURL(
    new Blob([content], { type: "text/csv;charset=utf-8" }),
  );
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${name}-20261107.csv`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function StateView({
  pending,
  error,
  empty,
  children,
}: {
  pending: boolean;
  error: unknown;
  empty?: boolean;
  children: ReactNode;
}) {
  if (pending) return <StatusPanel state="loading" />;
  if (error)
    return error instanceof ApiError &&
      (error.status === 401 || error.status === 403) ? (
      <StatusPanel state="denied">
        <p>{error.envelope.message}</p>
        <p>请求编号 {error.envelope.request_id}</p>
      </StatusPanel>
    ) : (
      <ErrorPanel error={error} />
    );
  if (empty) return <StatusPanel state="empty" />;
  return <>{children}</>;
}

export function EventTimeline({ events }: { events: TicketEventView[] }) {
  if (events.length === 0)
    return (
      <div className="empty">
        <p>当前工单暂无事件记录。</p>
      </div>
    );
  return (
    <ol className="timeline">
      {events
        .slice()
        .reverse()
        .map((event, index) => (
          <li key={event.event_id}>
            <span className="timeline-dot">{events.length - index}</span>
            <div>
              <div className="timeline-title">
                <strong>{event.title}</strong>
                <time>{formatTime(event.occurred_at)}</time>
              </div>
              <p>{event.detail}</p>
              <small className="caption">
                {event.kind} · 第 {event.sequence} 条
              </small>
            </div>
          </li>
        ))}
    </ol>
  );
}
