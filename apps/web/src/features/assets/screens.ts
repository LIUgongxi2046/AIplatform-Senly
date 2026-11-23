import type { ScreenModules } from "../../app/SenlyApplication";

export const screens: ScreenModules = {
  S01: () => import("./SkillDirectoryPage"),
  S02: () => import("./SkillDetailPage"),
  S03: () => import("./ContextConfigPage"),
  S04: () => import("./DependencyCheckPage"),
  S05: () => import("./DeliveryTemplatePage"),
  S06: () => import("./AssetTransferPage"),
  W12: () => import("./ArtifactDirectoryPage"),
  W13: () => import("./ArtifactReviewPage"),
};
