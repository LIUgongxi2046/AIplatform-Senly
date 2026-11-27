import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  C06: () =>
    import("./MembershipPages").then((module) => ({
      default: module.CampaignListPage,
    })),
  C07: () =>
    import("./MembershipPages").then((module) => ({
      default: module.SegmentConfigPage,
    })),
  C08: () =>
    import("./MembershipPages").then((module) => ({
      default: module.ContentReviewPage,
    })),
  C09: () =>
    import("./MembershipPages").then((module) => ({
      default: module.OutreachResultPage,
    })),
};
