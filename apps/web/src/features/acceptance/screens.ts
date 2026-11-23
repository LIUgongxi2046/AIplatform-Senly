import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  B11: () =>
    import("./AcceptanceDirectoryPage").then((module) => ({
      default: module.AcceptanceDirectoryPage,
    })),
  B12: () =>
    import("./AcceptanceTaskSetPage").then((module) => ({
      default: module.AcceptanceTaskSetPage,
    })),
  B13: () =>
    import("./AcceptanceRecordPage").then((module) => ({
      default: module.AcceptanceRecordPage,
    })),
  B14: () =>
    import("./HandoverPage").then((module) => ({
      default: module.HandoverPage,
    })),
  B25: () =>
    import("./ItemAcceptancePage").then((module) => ({
      default: module.ItemAcceptancePage,
    })),
  B26: () =>
    import("./AwaitingAcceptancePage").then((module) => ({
      default: module.AwaitingAcceptancePage,
    })),
};
