import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  N17: () => import("./StrongTypesPage").then((module) => ({ default: module.StrongTypesPage })),
  N18: () => import("./SecurityMarkingsPage").then((module) => ({ default: module.SecurityMarkingsPage })),
  N19: () => import("./LineagePage").then((module) => ({ default: module.LineagePage })),
  N20: () => import("./ActionProposalsPage").then((module) => ({ default: module.ActionProposalsPage })),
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
