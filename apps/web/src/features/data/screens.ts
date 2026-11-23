import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  N01: () =>
    import("./SourceListPage").then((module) => ({
      default: module.SourceListPage,
    })),
  N02: () =>
    import("./ConnectionConfigPage").then((module) => ({
      default: module.ConnectionConfigPage,
    })),
  N03: () =>
    import("./QualityRulePage").then((module) => ({
      default: module.QualityRulePage,
    })),
  N04: () =>
    import("./SyncBatchListPage").then((module) => ({
      default: module.SyncBatchListPage,
    })),
  N05: () =>
    import("./SyncBatchDetailPage").then((module) => ({
      default: module.SyncBatchDetailPage,
    })),
  N06: () =>
    import("./SourceDependencyPage").then((module) => ({
      default: module.SourceDependencyPage,
    })),
  N12: () =>
    import("./LineagePage").then((module) => ({
      default: module.LineagePage,
    })),
  N15: () =>
    import("./AppDatabasePage").then((module) => ({
      default: module.AppDatabasePage,
    })),
  N16: () =>
    import("./DataTablePage").then((module) => ({
      default: module.DataTablePage,
    })),
  L15: () =>
    import("./RecoveryPage").then((module) => ({
      default: module.RecoveryPage,
    })),
};
