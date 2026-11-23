import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  I13: () =>
    import("./SupplierProfilePage").then((module) => ({
      default: module.SupplierProfilePage,
    })),
  I14: () =>
    import("./SupplierReviewPage").then((module) => ({
      default: module.SupplierReviewPage,
    })),
  I15: () =>
    import("./SupplierSubmissionPage").then((module) => ({
      default: module.SupplierSubmissionPage,
    })),
};
