import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  Q01: () =>
    import("./RecallPages").then((module) => ({
      default: module.RecallListPage,
    })),
  Q02: () =>
    import("./RecallPages").then((module) => ({
      default: module.RecallScopePage,
    })),
  Q03: () =>
    import("./RecallPages").then((module) => ({
      default: module.RecallAssignPage,
    })),
  Q04: () =>
    import("./RecallPages").then((module) => ({
      default: module.RecallDisposalPage,
    })),
};
