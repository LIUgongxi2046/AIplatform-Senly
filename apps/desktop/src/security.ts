import type { WebPreferences } from "electron";

// preload与固定IPC由C07维护，安全选项在创建窗口时直接使用。
export const rendererPreferences = {
  nodeIntegration: false,
  contextIsolation: true,
  sandbox: true,
  webSecurity: true,
} as const satisfies WebPreferences;
