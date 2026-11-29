import type { ReactNode } from "react";
import { ApiError } from "../../lib/api";
import type { ApiClient } from "../../lib/api";
import { ErrorPanel, StatusPanel } from "../../components/States";
import type {
  DifferenceKind,
  DifferenceStatus,
  ExecutionEventView,
  FulfillmentStatus,
  FulfillmentView,
  SubmissionState,
  SubmissionView,
} from "./api";
import { getFulfillment, getSubmission, listBusinessObjects, listFulfillments } from "./api";

export const ALL = "全部";

export const FLOW_STEPS = [
  { id: "I03", label: "1 异常" },
  { id: "I04", label: "2 建议" },
  { id: "I05", label: "3 申请" },
  { id: "I06", label: "4 审批" },
  { id: "I07", label: "5 提交" },
  { id: "I08", label: "6 回执" },
  { id: "I11", label: "7 履约" },
] as const;

export const SUBMISSION_STATUS_OPTIONS: { label: string; value: SubmissionState }[] = [
  { label: "待提交", value: "Prepared" },
  { label: "提交中", value: "Submitting" },
  { label: "已接收", value: "Accepted" },
  { label: "结果未知", value: "Unknown" },
  { label: "已拒绝", value: "Rejected" },
  { label: "提交失败", value: "Failed" },
];

export const FULFILLMENT_STATUS_OPTIONS: { label: string; value: FulfillmentStatus }[] = [
  { label: "待执行", value: "Pending" },
  { label: "运输中", value: "Shipped" },
  { label: "部分签收", value: "PartiallyReceived" },
  { label: "已签收", value: "Received" },
  { label: "已完成", value: "Completed" },
  { label: "已取消", value: "Cancelled" },
  { label: "存在差异", value: "Differenced" },
];

export const DIFFERENCE_KIND_OPTIONS: { label: string; value: DifferenceKind }[] = [
  { label: "数量差异", value: "Quantity" },
  { label: "质量差异", value: "Quality" },
  { label: "撤销申请", value: "Cancel" },
];

export const DIFFERENCE_STATUS_LABELS: Record<DifferenceStatus, string> = {
  Pending: "待处理",
  InReview: "处理中",
  Resolved: "已处理",
  Rejected: "已退回",
};

export function formatTime(value: string | null): string {
  if (value === null || value === "") return "尚未取得";
  return value.slice(0, 16).replace("T", " ");
}

export function formatQuantity(value: string, unit: string): string {
  return `${value} ${unit}`;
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
  if (empty) return <StatusPanel state="empty">{children}</StatusPanel>;
  return <>{children}</>;
}

export function FlowSteps({
  current,
  caseNumber,
  approvalId,
  fulfillmentNumber,
}: {
  current: string;
  caseNumber?: string | null;
  approvalId?: string | null;
  fulfillmentNumber?: string | null;
}) {
  return (
    <nav className="contract-steps" aria-label="业务处理步骤">
      {FLOW_STEPS.map((step) => {
        const params = new URLSearchParams();
        if (step.id === "I06" && approvalId) params.set("approval", approvalId);
        if (caseNumber && /^I0[4-9]$/.test(step.id))
          params.set("case", caseNumber);
        if (fulfillmentNumber && ["I11", "I12"].includes(step.id))
          params.set("fulfillment", fulfillmentNumber);
        const search = params.toString();
        return (
          <a
            key={step.id}
            href={`#${step.id}${search ? `?${search}` : ""}`}
            className={`button${step.id === current ? " selected" : ""}`}
          >
            {step.label}
          </a>
        );
      })}
    </nav>
  );
}

export function EventTimeline({ events }: { events: ExecutionEventView[] }) {
  if (events.length === 0)
    return (
      <div className="empty">
        <p>当前记录暂无处理事件。</p>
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
                {event.kind} · {event.state_label}
              </small>
            </div>
          </li>
        ))}
    </ol>
  );
}

export function CheckList({
  checks,
}: {
  checks: { name: string; detail: string; passed: boolean }[];
}) {
  return (
    <div className="contract-checks">
      {checks.map((check) => (
        <div key={check.name}>
          <strong>{check.name}</strong>
          <span className={`pill ${check.passed ? "green" : "amber"}`}>
            {check.passed ? "通过" : "待处理"}
          </span>
          <p>{check.detail}</p>
        </div>
      ))}
    </div>
  );
}

export function recoveryDescription(duplicate: boolean): string {
  return duplicate
    ? "相同幂等键已关联多笔业务记录，核对原单据与回执后再登记处理结果。"
    : "同一幂等键已定位到原请求，核对参数指纹与提交次数，不生成第二笔业务。";
}

export async function resolveSubmission(
  api: ApiClient,
  requestId: string | null,
  caseNumber: string | null,
  signal: AbortSignal,
): Promise<SubmissionView | null> {
  if (requestId !== null) return getSubmission(api, requestId, signal);
  if (caseNumber === null) return null;
  const page = await listBusinessObjects(
    api,
    { query: caseNumber, limit: 50 },
    signal,
  );
  return page.items.find((item) => item.request_id !== null) ?? null;
}

export async function resolveFulfillment(
  api: ApiClient,
  value: string,
  signal: AbortSignal,
): Promise<FulfillmentView> {
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value))
    return getFulfillment(api, value, signal);
  const page = await listFulfillments(api, { query: value, limit: 50 }, signal);
  const found = page.items.find((item) => item.fulfillment_number === value);
  if (!found) throw new Error("当前履约记录不存在或已超出授权范围");
  return found;
}
