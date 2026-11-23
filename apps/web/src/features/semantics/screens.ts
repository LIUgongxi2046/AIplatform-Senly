import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  N07: () =>
    import("./SemanticsDirectoryPage").then((module) => ({
      default: module.SemanticsDirectoryPage,
    })),
  N08: () =>
    import("./MetricDefinitionPage").then((module) => ({
      default: module.MetricDefinitionPage,
    })),
};
