import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  N09: () =>
    import("./ObjectDefinitionPage").then((module) => ({
      default: module.ObjectDefinitionPage,
    })),
  N10: () =>
    import("./RulePage").then((module) => ({ default: module.RulePage })),
  N11: () =>
    import("./ImpactCheckPage").then((module) => ({
      default: module.ImpactCheckPage,
    })),
  N13: () =>
    import("./ObjectRelationPage").then((module) => ({
      default: module.ObjectRelationPage,
    })),
  N14: () =>
    import("./DependencyImpactPage").then((module) => ({
      default: module.DependencyImpactPage,
    })),
};
