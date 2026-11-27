import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  P07: () =>
    import("./FollowupPages").then((module) => ({
      default: module.FollowupListPage,
    })),
  P08: () =>
    import("./FollowupPages").then((module) => ({
      default: module.FollowupFactsPage,
    })),
  P09: () =>
    import("./FollowupPages").then((module) => ({
      default: module.FollowupReviewPage,
    })),
  P10: () =>
    import("./FollowupPages").then((module) => ({
      default: module.FollowupResultPage,
    })),
};
