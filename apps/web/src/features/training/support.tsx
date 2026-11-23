import type { ReactNode } from "react";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import type { EnrollmentState } from "./api";

export const ALL = "全部";

export const ENROLLMENT_STATUS_OPTIONS: { label: string; value: EnrollmentState }[] = [
  { label: "学习中", value: "Learning" },
  { label: "待考核", value: "PendingExam" },
  { label: "已完成", value: "Completed" },
  { label: "需复训", value: "Retraining" },
];

export function formatTime(value: string | null): string {
  if (value === null || value === "") return "尚未取得";
  return value.slice(0, 16).replace("T", " ");
}

export function statusCode<T extends string>(
  options: { label: string; value: T }[],
  label: string,
): T | undefined {
  return options.find((option) => option.label === label)?.value;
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
