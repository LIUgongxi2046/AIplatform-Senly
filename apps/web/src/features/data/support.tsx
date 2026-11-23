import type { ReactNode } from "react";
import { ApiError } from "../../lib/api";
import { ErrorPanel, StatusPanel } from "../../components/States";

export const ALL = "全部";

export const SOURCE_STATUS_OPTIONS = [
  { label: "正常", value: "NORMAL" },
  { label: "部分失败", value: "PARTIAL_FAILED" },
  { label: "质量隔离", value: "QUALITY_QUARANTINED" },
  { label: "Schema 变更", value: "SCHEMA_CHANGED" },
  { label: "延迟告警", value: "DELAY_ALERT" },
  { label: "凭证待轮换", value: "CREDENTIAL_ROTATION" },
  { label: "待补映射", value: "MAPPING_PENDING" },
];

export const BATCH_STATUS_OPTIONS = [
  { label: "完成", value: "SUCCEEDED" },
  { label: "部分失败", value: "PARTIAL" },
  { label: "质量隔离", value: "QUALITY_QUARANTINED" },
  { label: "Schema 阻断", value: "SCHEMA_BLOCKED" },
  { label: "延迟恢复", value: "DELAY_RECOVERED" },
  { label: "运行中", value: "RUNNING" },
  { label: "失败", value: "FAILED" },
];

export const KIND_OPTIONS = [
  { label: "REST API", value: "REST_API" },
  { label: "数据库 API", value: "DATABASE_API" },
  { label: "文件", value: "FILE" },
  { label: "事件流", value: "EVENT" },
];

export const FREQUENCY_OPTIONS = [
  { label: "每 5 分钟", value: "每 5 分钟" },
  { label: "每小时", value: "每小时" },
  { label: "每天", value: "每天" },
  { label: "事件触发", value: "事件触发" },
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

export function statusLabel(
  options: { label: string; value: string }[],
  value: string,
): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

export function statusCode<T extends string>(
  options: { label: string; value: T }[],
  label: string,
): T | undefined {
  return options.find((option) => option.label === label)?.value;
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
