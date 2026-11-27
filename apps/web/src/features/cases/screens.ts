import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  C10: () =>
    import("./CasesDirectoryPage").then((module) => ({
      default: module.CasesDirectoryPage,
    })),
  C11: () =>
    import("./CaseInvestigationPage").then((module) => ({
      default: module.CaseInvestigationPage,
    })),
  C12: () =>
    import("./HandoffCreationPage").then((module) => ({
      default: module.HandoffCreationPage,
    })),
  C13: () =>
    import("./HandoffReceiptPage").then((module) => ({
      default: module.HandoffReceiptPage,
    })),
  W01: () =>
    import("./MyTasksPage").then((module) => ({
      default: module.MyTasksPage,
    })),
  B19: () =>
    import("./FinanceCheckPage").then((module) => ({
      default: module.FinanceCheckPage,
    })),
  B20: () =>
    import("./FinanceDisposalPage").then((module) => ({
      default: module.FinanceDisposalPage,
    })),
  B21: () =>
    import("./HrApplicationPage").then((module) => ({
      default: module.HrApplicationPage,
    })),
  B22: () =>
    import("./HrProgressPage").then((module) => ({
      default: module.HrProgressPage,
    })),
  B23: () =>
    import("./LegalMaterialPage").then((module) => ({
      default: module.LegalMaterialPage,
    })),
  B24: () =>
    import("./CountersignPage").then((module) => ({
      default: module.CountersignPage,
    })),
};
