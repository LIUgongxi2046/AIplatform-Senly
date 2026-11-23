import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  W02: () => import("./ChatPage"),
  W03: () => import("./ChatPage"),
  W04: () => import("./ReferencePage"),
  W05: () => import("./HandoffPage"),
  L03: () => import("./SearchPage"),
  K10: () => import("./RetrievalTestPage"),
  K13: () => import("./RetrievalTracePage"),
};
