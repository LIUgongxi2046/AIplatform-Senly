import type { DesktopSessionView } from "./api";

export const TERMINAL_SECTIONS = [
  { id: "Z01", label: "终端管理" },
  { id: "Z08", label: "终端兼容矩阵" },
  { id: "Z02", label: "兼容认证" },
  { id: "Z03", label: "安装与更新" },
  { id: "Z04", label: "终端详情" },
  { id: "Z05", label: "权限撤销" },
  { id: "Z06", label: "诊断与支持" },
  { id: "Z07", label: "卸载与清理" },
];

export const HEYSENLY_SECTIONS = [
  { id: "Y22", label: "HeySenly 记录" },
  { id: "Y23", label: "HeySenly 记录详情" },
];

export function selectSession(
  sessions: DesktopSessionView[],
  sessionParam: string | null,
  deviceParam: string | null,
): DesktopSessionView | null {
  if (sessionParam) {
    const direct = sessions.find((s) => s.desktop_session_id === sessionParam);
    if (direct) return direct;
  }
  if (deviceParam) {
    const byDevice = sessions.find((s) => s.device_id === deviceParam);
    if (byDevice) return byDevice;
  }
  return sessions[0] ?? null;
}
