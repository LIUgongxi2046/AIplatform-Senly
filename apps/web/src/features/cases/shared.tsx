import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ApiError } from "../../lib/api";
import type { ApiClient } from "../../lib/api";
import type { ViewContext } from "../../app/context";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type { PhaseState, TableRow } from "../../components/screen";
import {
  readCaseWorkbench,
  readCases,
  readHandoffs,
  type CaseListQuery,
  type CaseMode,
  type CaseWorkbench,
} from "./api";

export const statusGroups = ["处理中", "待接收", "待处理", "待回执", "已完成"];

export function statusGroup(status: string): string {
  if (status === "Completed") return "已完成";
  if (status === "AwaitingReceipt") return "待接收";
  if (status === "AwaitingAssignment" || status === "Reopened") return "待处理";
  if (status === "AwaitingHandoff" || status === "WaitingExternal") return "待回执";
  if (status === "Cancelled") return "已撤回";
  return "处理中";
}

export function statusText(status: string): string {
  return (
    {
      AwaitingAssignment: "待处理",
      AwaitingReceipt: "待接收",
      InProgress: "处理中",
      AwaitingHandoff: "待交接",
      WaitingExternal: "等待外部",
      AwaitingAcceptance: "待验收",
      Completed: "已完成",
      Cancelled: "已撤回",
      Reopened: "待处理",
      Accepted: "已接收",
      Returned: "已退回",
      Pending: "待送达",
      Delivered: "已送达",
      Received: "已阅读",
      Failed: "失败",
      Unknown: "结果未知",
      Passed: "通过",
      Approved: "同意",
      Rejected: "拒绝",
    }[status] ?? status
  );
}

export function useWorkbench(
  api: ApiClient,
  context: ViewContext,
  caseId: string,
) {
  return useQuery({
    queryKey: resourceKey(context, "case-workbench", { caseId }),
    queryFn: ({ signal }) => readCaseWorkbench(api, caseId, signal),
    enabled: caseId.length > 0,
  });
}

export function useCaseList(
  api: ApiClient,
  context: ViewContext,
  query: CaseListQuery,
) {
  return useQuery({
    queryKey: resourceKey(context, "cases", query),
    queryFn: ({ signal }) => readCases(api, signal, { ...query, limit: 100 }),
  });
}

export function useHandoffList(
  api: ApiClient,
  context: ViewContext,
  query: { case_id?: string; status?: string },
) {
  return useQuery({
    queryKey: resourceKey(context, "handoffs", query),
    queryFn: ({ signal }) => readHandoffs(api, signal, { ...query, limit: 100 }),
  });
}

export function useFirstCase(
  api: ApiClient,
  context: ViewContext,
  mode: CaseMode,
  explicitId: string,
) {
  const list = useCaseList(api, context, {
    case_type: mode,
    limit: 100,
  });
  const first = list.data?.items[0]?.case_id ?? "";
  return {
    caseId: explicitId || first,
    list,
  };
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
      <StatusPanel state="denied" />
    ) : (
      <ErrorPanel error={error} />
    );
  if (empty) return <StatusPanel state="empty" />;
  return <>{children}</>;
}

export function commandError(error: unknown): string | null {
  if (error === null || error === undefined) return null;
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : "当前操作未完成";
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "尚未取得";
  return new Date(value).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timelines(workbench: CaseWorkbench): PhaseState[] {
  return workbench.timeline.map((entry, index) => ({
    id: entry.entry_id + "-" + String(index),
    label: entry.title,
    state: entry.status === "Completed" ? "completed" : "running",
    at: formatTime(entry.at),
    description: entry.detail,
  }));
}

export function exportCsv(filename: string, rows: TableRow[]): void {
  const body = rows
    .map((row) =>
      row.cells
        .map((cell) => '"' + String(cell).replaceAll('"', '""') + '"')
        .join(","),
    )
    .join("\r\n");
  const blob = new Blob(["\ufeff" + body], {
    type: "text/csv;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function allowed(workbench: CaseWorkbench | undefined, action: string) {
  return workbench?.allowed_actions.includes(action) ?? false;
}

export function readReviewForm(form: HTMLFormElement) {
  const data = new FormData(form);
  return {
    decision: String(data.get("决定") ?? ""),
    reason: String(data.get("依据") ?? "").trim(),
    verified: data.get("verified") === "on",
    data,
  };
}
