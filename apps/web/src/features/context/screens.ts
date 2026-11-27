import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  X02: () =>
    import("./DataProcessingPolicyPage").then((module) => ({
      default: module.DataProcessingPolicyPage,
    })),
  X03: () =>
    import("./HelpSupportPage").then((module) => ({
      default: module.HelpSupportPage,
    })),
  Y03: () =>
    import("./ContextSelectionPage").then((module) => ({
      default: module.ContextSelectionPage,
    })),
  Y04: () =>
    import("./ContextPreviewPage").then((module) => ({
      default: module.ContextPreviewPage,
    })),
  Y06: () =>
    import("./CrossWindowConfirmPage").then((module) => ({
      default: module.CrossWindowConfirmPage,
    })),
  L05: () =>
    import("./TermsPage").then((module) => ({
      default: module.TermsPage,
    })),
  Y20: () =>
    import("./VoiceTargetPage").then((module) => ({
      default: module.VoiceTargetPage,
    })),
};
