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
  Y12: () =>
    import("./LockShiftPage").then((module) => ({
      default: module.LockShiftPage,
    })),
};
