import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  Y01: () =>
    import("./DesktopHomePage").then((module) => ({
      default: module.DesktopHomePage,
    })),
  Y02: () =>
    import("./AssistantSettingsPage").then((module) => ({
      default: module.AssistantSettingsPage,
    })),
  Y05: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.ContinuousGuidancePage,
    })),
  Y07: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.DictationDraftConfirmPage,
    })),
  Y08: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.ActionPlanPage,
    })),
  Y09: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.ExecutionGrantPage,
    })),
  Y10: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.ExecutionTakeoverPage,
    })),
  Y11: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.StoppedOutcomeCheckPage,
    })),
  Y12: () =>
    import("./LockShiftPage").then((module) => ({
      default: module.LockShiftPage,
    })),
  Y13: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.DeviceWaitPage,
    })),
  Y14: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.MobileEntryPage,
    })),
  Y15: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.MobileTaskResultsPage,
    })),
  Y16: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.WpsGuidancePage,
    })),
  Y17: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.ErpGuidancePage,
    })),
  Y18: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.JianyingGuidancePage,
    })),
  Y19: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.TaxGuidancePage,
    })),
  Y21: () =>
    import("./DesktopWorkflowPages").then((module) => ({
      default: module.CrossAppWorkPage,
    })),
  Y22: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.HeySenlyRecordsPage,
    })),
  Y23: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.HeySenlyRecordDetailPage,
    })),
  Z01: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.TerminalDirectoryPage,
    })),
  Z02: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.CompatibilityCertificationPage,
    })),
  Z03: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.InstallUpdatePage,
    })),
  Z04: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.TerminalDetailPage,
    })),
  Z05: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.TerminalRevokePage,
    })),
  Z06: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.TerminalDiagnosticsPage,
    })),
  Z07: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.TerminalUninstallPage,
    })),
  Z08: () =>
    import("./TerminalGovernancePages").then((module) => ({
      default: module.TerminalCompatibilityMatrixPage,
    })),
};
