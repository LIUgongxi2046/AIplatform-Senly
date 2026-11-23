import type { ScreenModules } from "./SenlyApplication";

const featureModules = import.meta.glob<{ screens?: ScreenModules }>(
  "../features/*/screens.ts",
  { eager: true },
);

export const featureScreens: ScreenModules = {};

for (const [path, module] of Object.entries(featureModules)) {
  if (!module.screens) {
    throw new Error(`功能目录 ${path} 未导出 screens`);
  }
  for (const [screen_id, loader] of Object.entries(module.screens)) {
    if (!loader) {
      throw new Error(`功能目录 ${path} 的 ${screen_id} 缺少加载器`);
    }
    if (featureScreens[screen_id]) {
      throw new Error(`页面 ${screen_id} 在多个功能目录重复登记`);
    }
    featureScreens[screen_id] = loader;
  }
}
