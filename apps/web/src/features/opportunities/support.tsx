import type { ChangeEvent, ReactNode } from "react";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { StatusPanel } from "../../components/screen";
import type { RequestStatus, SceneView, ServiceRequestView } from "./api";

export const SYSTEMS = [
  "ERP 库存工作区",
  "BI 经营看板",
  "CRM 工单侧栏",
  "员工门户",
  "学习中心",
  "财务结算工作台",
  "门店视频工作区",
  "其他业务系统",
] as const;

export const REQUEST_STATUS_LABELS: Record<RequestStatus, string> = {
  Draft: "草稿",
  PendingMaterial: "待补充",
  Evaluating: "评估中",
  Developing: "开发中",
  AwaitingAcceptance: "待我验收",
  Delivered: "已交付",
  OnHold: "暂缓",
  Cancelled: "已取消",
};

export const STATUS_FILTERS = [
  { label: "全部", value: null },
  { label: "待补充", value: "PendingMaterial" },
  { label: "开发中", value: "Developing" },
  { label: "待我验收", value: "AwaitingAcceptance" },
] as const;

export function scopeOf(workbench: ScreenProps["workbench"]): "mine" | "organization" {
  return workbench === "governance" ? "organization" : "mine";
}

export function statusLabel(request: ServiceRequestView): string {
  return request.status_label;
}

export function formatDateTime(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
    .format(parsed)
    .replaceAll("/", "-");
}

export function formatDate(value: string): string {
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return value;
  return value;
}

export function splitRefs(value: string): string[] {
  return value
    .split(/[,\n，；;]/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

export function recordLink(request: ServiceRequestView, workbench: ScreenProps["workbench"]) {
  const mine = workbench !== "governance";
  const editable = mine && request.status === "Draft";
  const supplement = mine && request.status === "PendingMaterial";
  const accept = mine && request.status === "AwaitingAcceptance";
  if (accept)
    return {
      to: `/B26?request=${encodeURIComponent(request.request_id)}`,
      label: "开始验收",
    };
  if (editable || supplement)
    return {
      to: `/B02?request=${encodeURIComponent(request.request_id)}`,
      label: editable ? "继续填写" : "补充资料",
    };
  return {
    to: `/B27?request=${encodeURIComponent(request.request_id)}`,
    label:
      request.status === "AwaitingAcceptance"
        ? "查看验收进度"
        : "查看进展",
  };
}

export function Loading({ children }: { children?: ReactNode }) {
  return <StatusPanel state="loading">{children}</StatusPanel>;
}

export function Choice({
  label,
  value,
  options,
  onChange,
  placeholder,
}: {
  label: string;
  value: string;
  options: readonly string[];
  onChange: (value: string) => void;
  placeholder?: string | undefined;
}) {
  return (
    <label className="field">
      {label}
      <select
        value={value}
        onChange={(event: ChangeEvent<HTMLSelectElement>) =>
          onChange(event.target.value)
        }
      >
        {placeholder !== undefined ? (
          <option value="">{placeholder}</option>
        ) : null}
        {options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    </label>
  );
}

export function SceneSelect({
  scenes,
  current,
  onChange,
  label = "切换场景",
}: {
  scenes: SceneView[];
  current: string | null;
  onChange: (scene_id: string) => void;
  label?: string;
}) {
  const active = scenes.find((scene) => scene.scene_id === current);
  return (
    <section className="panel panel-pad work7-scope">
      <div>
        <span className="eyebrow">
          {active?.scene_id ?? "场景建设"} · 场景建设
        </span>
        <strong>{active?.title ?? "全部建设场景"}</strong>
        <p>
          {active
            ? `${active.system} · ${active.scope} · ${active.owner_name} · ${active.published_version}`
            : "场景、证据、评分与退出决定分别保留原记录。"}
        </p>
      </div>
      <label className="field">
        {label}
        <select
          value={current ?? ""}
          onChange={(event) => onChange(event.target.value)}
        >
          <option value="">全部建设场景</option>
          {scenes.map((scene) => (
            <option key={scene.scene_id} value={scene.scene_id}>
              {scene.title}
            </option>
          ))}
        </select>
      </label>
    </section>
  );
}

export function SourceLink({
  to,
  children,
  kind = "text-button",
}: {
  to: string;
  children: ReactNode;
  kind?: "button" | "button primary" | "text-button" | "citation";
}) {
  return (
    <Link className={kind} to={to}>
      {children}
    </Link>
  );
}
