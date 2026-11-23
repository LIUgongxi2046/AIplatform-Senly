import type { ObjectKind, ObjectStatus, RuleKind } from "./api";

export const OBJECT_STATUS_LABELS: Record<ObjectStatus, string> = {
  Draft: "草稿",
  Validating: "验证中",
  Ready: "已就绪",
  Published: "已发布",
  Disabled: "已停用",
  Failed: "失败",
};

export const OBJECT_KIND_LABELS: Record<ObjectKind, string> = {
  OBJECT_TYPE: "业务对象",
  RELATION_TYPE: "关系类型",
  METRIC: "指标",
  IDENTITY_MAPPING: "标识映射",
};

export const RULE_KIND_LABELS: Record<RuleKind, string> = {
  COMPUTATION_RULE: "计算规则",
  ACTION: "业务动作",
};

export const STATUS_FILTERS: ReadonlyArray<{
  label: string;
  value: ObjectStatus | null;
}> = [
  { label: "全部", value: null },
  { label: "草稿", value: "Draft" },
  { label: "已就绪", value: "Ready" },
  { label: "已发布", value: "Published" },
  { label: "已停用", value: "Disabled" },
];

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
