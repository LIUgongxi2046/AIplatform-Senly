import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  T15: () => import("./PluginPages").then((module) => ({ default: module.MarketPage })),
  T16: () => import("./PluginPages").then((module) => ({ default: module.ScanPage })),
  T17: () => import("./PluginPages").then((module) => ({ default: module.InstallationsPage })),
  T18: () => import("./PluginPages").then((module) => ({ default: module.DriftPage })),
  T19: () => import("./PluginPages").then((module) => ({ default: module.CredentialsPage })),
};
