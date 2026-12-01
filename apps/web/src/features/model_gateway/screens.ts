import type { ScreenModules } from "../../app/SenlyApplication";
import "./model-gateway.css";

export const screens: ScreenModules = {
  M01: () => import("./ModelDirectoryPage"),
  M02: () =>
    import("./ModelRegistrationPage").then((module) => ({
      default: module.ModelRegistrationPage,
    })),
  M03: () =>
    import("./ModelVerificationPage").then((module) => ({
      default: module.ModelVerificationPage,
    })),
  M04: () => import("./ModelDetailPage"),
  M05: () =>
    import("./ModelEnablePage").then((module) => ({
      default: module.ModelEnablePage,
    })),
  M06: () =>
    import("./ModelLifecyclePages").then((module) => ({
      default: module.ModelExitPage,
    })),
  M07: () =>
    import("./ModelLifecyclePages").then((module) => ({
      default: module.ModelDisablePage,
    })),
  M08: () =>
    import("./ModelLifecyclePages").then((module) => ({
      default: module.CredentialRotationPage,
    })),
  U01: () =>
    import("./UsagePages").then((module) => ({
      default: module.TokenCostPage,
    })),
  U02: () =>
    import("./DeveloperUsagePages").then((module) => ({
      default: module.PersonalUsagePage,
    })),
  U03: () =>
    import("./DeveloperUsagePages").then((module) => ({
      default: module.OrganizationUsagePage,
    })),
  U04: () =>
    import("./UsagePages").then((module) => ({
      default: module.UsageDetailPage,
    })),
  U05: () =>
    import("./UsagePages").then((module) => ({
      default: module.BudgetConfigPage,
    })),
  U06: () =>
    import("./DeveloperUsagePages").then((module) => ({
      default: module.BillReconciliationPage,
    })),
  U07: () =>
    import("./DeveloperUsagePages").then((module) => ({
      default: module.MeteringCorrectionPage,
    })),
  U08: () =>
    import("./EmployeeUsagePages").then((module) => ({
      default: module.EmployeeUsageRankingPage,
    })),
  U09: () =>
    import("./EmployeeUsagePages").then((module) => ({
      default: module.EmployeeUsageDetailPage,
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
