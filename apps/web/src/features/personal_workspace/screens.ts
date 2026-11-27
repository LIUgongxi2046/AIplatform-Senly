import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  W06: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.PersonalPlanListPage,
    })),
  W07: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.PersonalPlanConfigPage,
    })),
  W08: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.PersonalPlanConfirmPage,
    })),
  W09: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.PersonalPlanRecordsPage,
    })),
  W10: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.PersonalMemoryListPage,
    })),
  W11: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.PersonalMemoryEditPage,
    })),
  W14: () =>
    import("./PersonalWorkspacePages").then((module) => ({
      default: module.ReminderSettingsPage,
    })),
};
