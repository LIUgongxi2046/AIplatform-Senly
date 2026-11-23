import type { SectionItem } from "../../components/screen";

export const statusLabels: Record<string, string> = {
  Draft: "草稿",
  Validating: "校验中",
  ReviewPending: "待审核",
  Published: "已发布",
  Disabled: "已停用",
  Pending: "待处理",
  Ready: "已就绪",
  Failed: "失败",
  Unknown: "结果未知",
  Delivered: "已交付",
  Received: "已接收",
  Rejected: "已退回",
  Passed: "已通过",
  NotChecked: "未校验",
  Missing: "缺依赖",
  Unchecked: "待核查",
};

export function label(value: string | null | undefined): string {
  if (value === null || value === undefined) return "尚未提供";
  return statusLabels[value] ?? value;
}

export function shortId(value: string | null | undefined): string {
  if (value === null || value === undefined) return "尚未提供";
  return value.length > 13 ? value.slice(0, 8) + "…" : value;
}

export function skillSections(current: string): SectionItem[] {
  return [
    { id: "S02", label: "技能说明", href: "#/S02" },
    { id: "S03", label: "上下文与依赖", href: "#/S03" },
    { id: "S04", label: "依赖校验", href: "#/S04" },
    { id: "S05", label: "输出模板", href: "#/S05" },
    { id: "S06", label: "版本与导出", href: "#/S06" },
  ].map((item) => (item.id === current ? { ...item } : item));
}

export function assetSections(current: string): SectionItem[] {
  return [
    { id: "W12", label: "成果文件", href: "#/W12" },
    { id: "W13", label: "成果复核与交付", href: "#/W13" },
  ].map((item) => (item.id === current ? { ...item } : item));
}
