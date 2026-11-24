import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  H01: () => import("./WorkbenchPage"),
  F03: () => import("./NodeConfigPage"),
  R01: () => import("./RunListPage"),
  R02: () => import("./RunDetailPage"),
  R03: () => import("./HumanTaskPage"),
  R04: () => import("./CancelResumePage"),
  R05: () => import("./ExecutionChainPage"),
  R06: () => import("./StepEvidencePage"),
  L04: () => import("./NotificationsPage"),
  F05: () => import("./NodeRunRecordsPage"),
  D11: () => import("./ArtifactsPage"),
  F08: () => import("./TriggerPageRoute"),
  F10: () => import("./FlowRunRecordsPage"),
  F13: () => import("./HumanInputTasksPage"),
  R07: () => import("./RunAuditPage"),
  R08: () => import("./StatusCheckPage"),
  L07: () => import("./ConnectionPage"),
  L17: () => import("./PendingItemsPage"),
  R09: () => import("./TechnicalRunPage"),
};
