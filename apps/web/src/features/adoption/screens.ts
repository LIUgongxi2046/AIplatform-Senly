import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  B15: () =>
    import("./BusinessValuePage").then((module) => ({
      default: module.BusinessValuePage,
    })),
  B16: () =>
    import("./AdoptionRecordsPage").then((module) => ({
      default: module.AdoptionRecordsPage,
    })),
  B17: () =>
    import("./ValueVerificationPage").then((module) => ({
      default: module.ValueVerificationPage,
    })),
  B18: () =>
    import("./ExpansionReviewPage").then((module) => ({
      default: module.ExpansionReviewPage,
    })),
  H03: () =>
    import("./BusinessEffectPage").then((module) => ({
      default: module.BusinessEffectPage,
    })),
};
