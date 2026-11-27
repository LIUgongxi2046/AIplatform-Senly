import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  B01: () =>
    import("./RequestsPage").then((module) => ({ default: module.RequestsPage })),
  B02: () =>
    import("./RequestFormPage").then((module) => ({
      default: module.RequestFormPage,
    })),
  B03: () =>
    import("./SceneDetailPage").then((module) => ({
      default: module.SceneDetailPage,
    })),
  B04: () =>
    import("./EvidencePage").then((module) => ({ default: module.EvidencePage })),
  B05: () =>
    import("./ScorePage").then((module) => ({ default: module.ScorePage })),
  B06: () =>
    import("./RoadmapPage").then((module) => ({ default: module.RoadmapPage })),
  B07: () =>
    import("./ReadinessPages").then((module) => ({
      default: module.UseCaseDiagnosisPage,
    })),
  B08: () =>
    import("./ReadinessPages").then((module) => ({
      default: module.ResponsibilityResourcesPage,
    })),
  B09: () =>
    import("./ReadinessPages").then((module) => ({
      default: module.ReadinessReviewPage,
    })),
  B10: () =>
    import("./ReviewExitPage").then((module) => ({
      default: module.ReviewExitPage,
    })),
  B27: () =>
    import("./RequestProgressPage").then((module) => ({
      default: module.RequestProgressPage,
    })),
  B28: () =>
    import("./ReadinessPages").then((module) => ({
      default: module.SceneConstructionOverviewPage,
    })),
};
