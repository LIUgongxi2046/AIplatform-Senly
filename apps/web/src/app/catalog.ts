import Papa from "papaparse";
import source from "../../../../design/prd-prototype-map.csv?raw";
import upgrade from "../../../../design/prd-prototype-map-v1.8.0.csv?raw";
import { governanceRoutes } from "./governance-routes";

export interface ScreenDefinition {
  screen_id: string;
  page_name: string;
  module: string;
  parent: string;
  route: string;
  primary_fr: string;
  checked_role: string;
  [key: string]: string;
}

const parsed = Papa.parse<ScreenDefinition>(source, {
  header: true,
  skipEmptyLines: true,
});
if (parsed.errors.length) throw new Error("页面映射CSV无效");
if (
  parsed.data.length !== 288 ||
  new Set(parsed.data.map((screen) => screen.screen_id)).size !== 288
)
  throw new Error("页面映射数量无效");
const governance = Papa.parse<ScreenDefinition>(upgrade, { header: true, skipEmptyLines: true });
const governanceIds = new Set(governance.data.map(({ screen_id }) => screen_id));
if (governance.errors.length || governance.data.length !== 14 || governanceIds.size !== 14 ||
    Object.keys(governanceRoutes).length !== 14 ||
    Object.keys(governanceRoutes).some((id) => !governanceIds.has(id)) ||
    parsed.data.some(({ screen_id }) => governanceIds.has(screen_id))) {
  throw new Error("治理升级页面映射无效");
}

export const screens = [...parsed.data, ...governance.data];
export const screenById = new Map(
  screens.map((screen) => [screen.screen_id, screen]),
);
