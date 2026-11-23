import type { ReactNode } from "react";
import { ApiError } from "../../lib/api";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type { FieldValue } from "../../components/screen";
import type { MetricPoint } from "./api";

export const ALL = "全部";

export const INVENTORY_STATUS_OPTIONS = [
  { label: "待处理", value: "Pending" },
  { label: "部分履约", value: "PartiallyFulfilled" },
  { label: "结果未知", value: "Unknown" },
  { label: "已退回", value: "Returned" },
  { label: "待审批", value: "PendingApproval" },
  { label: "已暂缓", value: "Deferred" },
  { label: "原系统已接收", value: "SourceAccepted" },
  { label: "业务已完成", value: "Completed" },
  { label: "已批准", value: "Approved" },
];

export function formatTime(value: string | null): string {
  if (value === null || value === "") return "尚未取得";
  return value.slice(0, 16).replace("T", " ");
}

export function formatDate(value: string): string {
  return value.slice(0, 10);
}

export function formatNumber(value: string): string {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return number.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}

export function formatMoney(value: string): string {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return `¥${number.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function unitValue(value: string, unit: string): string {
  return unit === "%" || unit === "元" || unit === "笔"
    ? `${formatNumber(value)}${unit === "%" ? "%" : unit === "元" ? " 元" : " 笔"}`
    : `${formatNumber(value)} ${unit}`;
}

export function statusLabel(
  options: { label: string; value: string }[],
  value: string,
): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

export function statusCode(label: string): string | undefined {
  return INVENTORY_STATUS_OPTIONS.find((option) => option.label === label)?.value;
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
  if (empty) return <StatusPanel state="empty">{children}</StatusPanel>;
  return <>{children}</>;
}

export function csvCell(value: string): string {
  return `"${value.replaceAll('"', '""')}"`;
}

export function exportCsv(name: string, rows: string[][]): void {
  const content =
    "\uFEFF" + rows.map((row) => row.map(csvCell).join(",")).join("\r\n");
  const url = URL.createObjectURL(
    new Blob([content], { type: "text/csv;charset=utf-8" }),
  );
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${name}-20261107.csv`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function splitMaterials(value: FieldValue): string[] {
  if (Array.isArray(value)) return value;
  return String(value)
    .split(/[、,，\n]/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

export function drawTrend(canvas: HTMLCanvasElement, data: unknown): void {
  const points = data as MetricPoint[];
  const context = canvas.getContext("2d");
  if (!context || points.length === 0) return;
  const values = points.map((point) => Number(point.value));
  const maximum = Math.max(...values);
  const minimum = Math.min(...values, 0);
  const span = maximum - minimum || 1;
  const width = canvas.width || 640;
  const height = canvas.height || 260;
  canvas.width = width;
  canvas.height = height;
  context.clearRect(0, 0, width, height);
  context.strokeStyle = "#edf2ee";
  context.lineWidth = 1;
  for (let index = 0; index <= 4; index += 1) {
    const y = 16 + ((height - 48) * index) / 4;
    context.beginPath();
    context.moveTo(24, y);
    context.lineTo(width - 16, y);
    context.stroke();
  }
  context.strokeStyle = "#13a76c";
  context.lineWidth = 2;
  context.beginPath();
  values.forEach((value, index) => {
    const x = 24 + ((width - 56) * index) / Math.max(1, values.length - 1);
    const y = 16 + (height - 48) * (1 - (value - minimum) / span);
    if (index === 0) context.moveTo(x, y);
    else context.lineTo(x, y);
  });
  context.stroke();
  context.fillStyle = "#08704f";
  values.forEach((value, index) => {
    const x = 24 + ((width - 56) * index) / Math.max(1, values.length - 1);
    const y = 16 + (height - 48) * (1 - (value - minimum) / span);
    context.beginPath();
    context.arc(x, y, 3, 0, Math.PI * 2);
    context.fill();
  });
}
