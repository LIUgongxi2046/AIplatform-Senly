const statusLabels: Record<string, string> = {
  AwaitingAssignment: "待处理",
  AwaitingReceipt: "待接收",
  InProgress: "处理中",
  AwaitingHandoff: "待交接",
  WaitingExternal: "等待外部",
  AwaitingAcceptance: "待验收",
  Completed: "已完成",
  Cancelled: "已撤回",
  Reopened: "待处理",
  Accepted: "已接收",
  Returned: "已退回",
};

export const statusOptions = [
  { value: "", label: "全部" },
  { value: "AwaitingAssignment", label: "待处理" },
  { value: "AwaitingReceipt", label: "待接收" },
  { value: "InProgress", label: "处理中" },
  { value: "AwaitingHandoff", label: "待交接" },
  { value: "WaitingExternal", label: "等待外部" },
  { value: "AwaitingAcceptance", label: "待验收" },
  { value: "Completed", label: "已完成" },
  { value: "Cancelled", label: "已撤回" },
];

export function statusLabel(status: string): string {
  return statusLabels[status] ?? status;
}
