import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  I07: () =>
    import("./SubmissionPage").then((module) => ({
      default: module.SubmissionPage,
    })),
  I08: () =>
    import("./ExecutionPage").then((module) => ({
      default: module.ExecutionPage,
    })),
  I09: () =>
    import("./EvidencePage").then((module) => ({
      default: module.EvidencePage,
    })),
  L10: () =>
    import("./BusinessAcceptancePage").then((module) => ({
      default: module.BusinessAcceptancePage,
    })),
  L18: () =>
    import("./DuplicateCheckPage").then((module) => ({
      default: module.DuplicateCheckPage,
    })),
  I10: () =>
    import("./FulfillmentListPage").then((module) => ({
      default: module.FulfillmentListPage,
    })),
  I11: () =>
    import("./FulfillmentDetailPage").then((module) => ({
      default: module.FulfillmentDetailPage,
    })),
  I12: () =>
    import("./FulfillmentReceiptPage").then((module) => ({
      default: module.FulfillmentReceiptPage,
    })),
  L12: () =>
    import("./PartialCompletionPage").then((module) => ({
      default: module.PartialCompletionPage,
    })),
};
