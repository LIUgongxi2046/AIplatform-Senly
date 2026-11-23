import type { AcceptanceState, ItemState } from "./api";

export const ACCEPTANCE_STATE_LABELS: Record<AcceptanceState, string> = {
  Draft: "草稿",
  Running: "执行中",
  ReviewPending: "待复核",
  Passed: "已通过",
  Conditional: "有条件通过",
  Rejected: "已退回",
  Blocked: "已阻断",
};

export const ITEM_STATE_LABELS: Record<ItemState, string> = {
  Passed: "通过",
  Failed: "失败",
  NOT_RUN: "待执行",
  PendingReview: "待复核",
  Blocked: "阻塞",
  NOT_APPLICABLE: "不适用",
};

export const REVIEW_DECISIONS = [
  "通过复核",
  "补充执行证据",
  "暂缓确认",
  "有条件通过",
  "退回",
] as const;

export const TARGET_ENVIRONMENTS = [
  "验收环境",
  "测试环境",
  "生产环境",
] as const;

export const SCENES = [
  { id: "SCENE-REPORT", title: "门店经营日报" },
  { id: "SCENE-INVENTORY", title: "库存异常助手" },
  { id: "SCENE-PHARMACY", title: "药师资料助手" },
  { id: "SCENE-MEMBER", title: "会员服务助手" },
  { id: "SCENE-SUPPLIER", title: "供应商资质核查" },
] as const;

export function sceneTitle(scene_id: string): string {
  return SCENES.find((item) => item.id === scene_id)?.title ?? scene_id;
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

export function splitRefs(value: string): string[] {
  return value
    .split(/[,\n，；;]/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}
