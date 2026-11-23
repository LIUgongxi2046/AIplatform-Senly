import type {
  ModelStatus,
  VerificationState,
} from "@senly/contracts/capabilities";

export const statusNames: Record<ModelStatus, string> = {
  Draft: "草稿",
  Verified: "已验证",
  Enabled: "已启用",
  Retiring: "退出中",
  Disabled: "已停用",
};

export const verificationNames: Record<VerificationState, string> = {
  NOT_RUN: "未运行验证",
  Pending: "待验证",
  Passed: "验证通过",
  Failed: "验证未通过",
  Unknown: "验证状态未知",
};

export function statusTone(value: string): string {
  if (["Enabled", "Passed", "Authorized", "Active", "Verified", "Recovered"].includes(value))
    return "green";
  if (["Retiring", "Pending", "RotationPending"].includes(value)) return "amber";
  if (["Verified", "Failed"].includes(value)) return "blue";
  return "";
}

export function isoRange(days: number): { since: string; until: string } {
  const until = new Date();
  const since = new Date(until.getTime() - days * 24 * 60 * 60 * 1000);
  return { since: since.toISOString(), until: until.toISOString() };
}

export function formatTime(value: string | null): string {
  if (!value) return "—";
  return value.replace("T", " ").replace("Z", " UTC");
}

export function formatAmount(value: string, currency: string): string {
  return `${currency} ${value}`;
}

export function localDateTime(value: string): string {
  if (!value) return "";
  return value.slice(0, 16);
}

export function todayRange(): { from: string; to: string } {
  const now = new Date();
  return { from: now.toISOString().slice(0, 10), to: now.toISOString().slice(0, 10) };
}
