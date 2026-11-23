import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  E01: () =>
    import("./AnalysisReportPage").then((module) => ({
      default: module.AnalysisReportPage,
    })),
  E02: () =>
    import("./MetricDetailPage").then((module) => ({
      default: module.MetricDetailPage,
    })),
  E03: () =>
    import("./AnalysisIssuePage").then((module) => ({
      default: module.AnalysisIssuePage,
    })),
  I01: () =>
    import("./InventoryListPage").then((module) => ({
      default: module.InventoryPage,
    })),
  I02: () =>
    import("./InventoryListPage").then((module) => ({
      default: module.InventoryExceptionsPage,
    })),
  I03: () =>
    import("./InventoryCasePage").then((module) => ({
      default: module.InventoryCasePage,
    })),
  I04: () =>
    import("./RecommendationPage").then((module) => ({
      default: module.RecommendationPage,
    })),
  I05: () =>
    import("./ApprovalFormPage").then((module) => ({
      default: module.ApprovalFormPage,
    })),
  I06: () =>
    import("./ApprovalDetailPage").then((module) => ({
      default: module.ApprovalDetailPage,
    })),
  L11: () =>
    import("./ApprovalTimelinessPage").then((module) => ({
      default: module.ApprovalTimelinessPage,
    })),
};
