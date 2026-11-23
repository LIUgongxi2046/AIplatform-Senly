import type { ReactNode } from "react";
import { ApiError } from "../../lib/api";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type { DirectoryItemView } from "./api";

export const ALL = "全部";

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

export function directoryKindLabel(item: DirectoryItemView): string {
  return item.kind_label;
}

export function directoryStatusLabel(item: DirectoryItemView): string {
  return item.status_label;
}
