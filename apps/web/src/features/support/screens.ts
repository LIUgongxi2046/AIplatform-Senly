import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  C01: () =>
    import("./TicketListPage").then((module) => ({
      default: module.TicketListPage,
    })),
  C02: () =>
    import("./TicketDetailPage").then((module) => ({
      default: module.TicketDetailPage,
    })),
  C03: () =>
    import("./ReplyEditPage").then((module) => ({
      default: module.ReplyEditPage,
    })),
  C04: () =>
    import("./ReplyConfirmPage").then((module) => ({
      default: module.ReplyConfirmPage,
    })),
  C05: () =>
    import("./SendResultPage").then((module) => ({
      default: module.SendResultPage,
    })),
};
