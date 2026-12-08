import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  J09: () => import("./ProfilesPage"),
  J10: () => import("./HooksPage"),
  J11: () => import("./SandboxPage"),
  J12: () => import("./TrajectoryPage"),
  J13: () => import("./EvaluationPage"),
};
