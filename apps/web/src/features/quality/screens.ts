import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  J01: () =>
    import("./QualityPages").then((module) => ({
      default: module.EvaluationHubPage,
    })),
  J02: () =>
    import("./QualityPages").then((module) => ({
      default: module.DatasetListPage,
    })),
  J03: () =>
    import("./QualityPages").then((module) => ({
      default: module.RunEvaluationPage,
    })),
  J04: () =>
    import("./QualityPages").then((module) => ({
      default: module.EvaluationReportPage,
    })),
  J05: () =>
    import("./QualityPages").then((module) => ({
      default: module.ExperimentComparePage,
    })),
  J06: () =>
    import("./QualityPages").then((module) => ({
      default: module.ScoringRulesPage,
    })),
  J07: () =>
    import("./QualityPages").then((module) => ({
      default: module.ManualReviewPage,
    })),
  J08: () =>
    import("./QualityPages").then((module) => ({
      default: module.OnlineFeedbackPage,
    })),
};
