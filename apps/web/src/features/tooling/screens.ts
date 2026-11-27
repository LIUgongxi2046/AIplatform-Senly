import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  T01: () => import("./ToolDirectoryPage"),
  T02: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ToolDefinitionPage,
    })),
  T03: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ToolPolicyPage,
    })),
  T04: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ToolVerificationPage,
    })),
  T05: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ApiDocToolPage,
    })),
  T06: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ApiDebugPage,
    })),
  T07: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.McpServiceConfigPage,
    })),
  T08: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.McpDiscoveryPage,
    })),
  T09: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.McpConsolePage,
    })),
  T10: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ApiVersionHistoryPage,
    })),
  T11: () => import("./ApiCenterPage"),
  T12: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ApiDetailPage,
    })),
  T13: () =>
    import("./ToolingWorkflowPages").then((module) => ({
      default: module.ApiDocumentPage,
    })),
};
