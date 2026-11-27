import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  I16: () =>
    import("./ReplenishmentPages").then((module) => ({
      default: module.ReplenishmentListPage,
    })),
  I17: () =>
    import("./ReplenishmentPages").then((module) => ({
      default: module.ReplenishmentDetailPage,
    })),
  I18: () =>
    import("./ReplenishmentPages").then((module) => ({
      default: module.ReplenishmentOutcomePage,
    })),
};
