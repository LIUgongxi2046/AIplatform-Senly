import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  A01: () => import("./PublishedAgentsPage"),
  A02: () => import("./PublishedAgentsPage"),
  D01: () => import("./ProjectDirectoryPage"),
  D02: () => import("./ProjectConfigurationPage"),
  D03: () => import("./ProjectDebugPage"),
  F02: () => import("./WorkflowEditorPage"),
  F09: () => import("./WorkflowEditorPage"),
  F11: () => import("./WorkflowEditorPage"),
  F12: () => import("./WorkflowEditorPage"),
};
