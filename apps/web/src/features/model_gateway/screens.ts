import type { ScreenModules } from "../../app/SenlyApplication";
import "./model-gateway.css";

export const screens: ScreenModules = {
  M01: () => import("./ModelDirectoryPage"),
  M02: () =>
    import("./ManagementPages").then((module) => ({
      default: module.ModelRegistrationPage,
    })),
  M03: () =>
    import("./ManagementPages").then((module) => ({
      default: module.ModelVerificationPage,
    })),
  M04: () => import("./ModelDetailPage"),
  M05: () =>
    import("./ManagementPages").then((module) => ({
      default: module.ModelEnablePage,
    })),
  M06: () =>
    import("./ManagementPages").then((module) => ({
      default: module.ModelExitPage,
    })),
  M07: () =>
    import("./ManagementPages").then((module) => ({
      default: module.ModelDisablePage,
    })),
  M08: () =>
    import("./ManagementPages").then((module) => ({
      default: module.CredentialRotationPage,
    })),
  U01: () =>
    import("./UsagePages").then((module) => ({
      default: module.TokenCostPage,
    })),
  U04: () =>
    import("./UsagePages").then((module) => ({
      default: module.UsageDetailPage,
    })),
  U05: () =>
    import("./UsagePages").then((module) => ({
      default: module.BudgetConfigPage,
    })),
  L13: () =>
    import("./UsagePages").then((module) => ({
      default: module.BudgetDecisionPage,
    })),
  M12: () =>
    import("./UsagePages").then((module) => ({
      default: module.ModelAccessPage,
    })),
};
