import { createElement } from "react";
import { moduleIconName } from "./catalog-constants";

/** 原型图标资源目录，来源 app.js:8 的 `assets/icons/`。 */
export const ICON_BASE_PATH = "/assets/icons";

/** 按图标名生成公开资源地址。 */
export function iconUrl(name: string) {
  return `${ICON_BASE_PATH}/${name}.svg`;
}

export interface ModuleIconProps {
  /** 页面标识，取首字母查 `MODULE_ICONS`。 */
  screenId: string;
}

/** 模块图标，对应原型 `icon(MODULE_ICONS[id[0]])`（app.js:8、app.js:43）。 */
export function ModuleIcon({ screenId }: ModuleIconProps) {
  return createElement("img", {
    src: `/assets/icons/${moduleIconName(screenId)}.svg`,
    alt: "",
    width: 18,
    height: 18,
  });
}
