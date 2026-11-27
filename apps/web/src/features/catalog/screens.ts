import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  A01: () => import("./PublishedAgentsPage"),
  A02: () => import("./PublishedAgentsPage"),
  D01: () => import("./ProjectDirectoryPage"),
  D02: () => import("./ProjectConfigurationPage"),
  D03: () => import("./ProjectDebugPage"),
  D04: () => import("./ApplicationPublishPage"),
  D05: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.AgentVersionPage,
    })),
  D06: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.AgentDisablePage,
    })),
  D07: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.PromptEditorPage,
    })),
  D08: () => import("./ApplicationPublishPage"),
  D09: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.RuntimeEnvironmentPage,
    })),
  D10: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.CodeAgentPage,
    })),
  D12: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.ExternalAgentPage,
    })),
  D13: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.ChannelSessionPage,
    })),
  D14: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.ChatSdkEmbedPage,
    })),
  D15: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.PromptComparePage,
    })),
  F01: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.WorkflowAssetsPage,
    })),
  F02: () => import("./WorkflowEditorPage"),
  F04: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.WorkflowValidatePublishPage,
    })),
  F06: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.WorkflowVersionPage,
    })),
  F07: () => import("./ApplicationPublishPage"),
  F09: () => import("./WorkflowEditorPage"),
  F11: () => import("./WorkflowEditorPage"),
  F12: () => import("./WorkflowEditorPage"),
  F14: () =>
    import("./DeveloperWorkbenchPages").then((module) => ({
      default: module.WorkflowObservabilityConfigPage,
    })),
};
