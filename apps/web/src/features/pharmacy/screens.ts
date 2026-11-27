import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  P01: () =>
    import("./PharmacyServicePage").then((module) => ({
      default: module.PharmacyServicePage,
    })),
  P02: () =>
    import("./PharmacyQueryPage").then((module) => ({
      default: module.PharmacyQueryPage,
    })),
  P03: () =>
    import("./PharmacyReviewPage").then((module) => ({
      default: module.PharmacyReviewPage,
    })),
  P04: () =>
    import("./PrescriptionMaterialsPage").then((module) => ({
      default: module.PrescriptionMaterialsPage,
    })),
  P05: () =>
    import("./PrescriptionReviewPage").then((module) => ({
      default: module.PrescriptionReviewPage,
    })),
  P06: () =>
    import("./PrescriptionResultPage").then((module) => ({
      default: module.PrescriptionResultPage,
    })),
};
