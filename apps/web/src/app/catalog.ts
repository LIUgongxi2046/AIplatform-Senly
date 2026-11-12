import Papa from "papaparse";
import source from "../../../../design/prd-prototype-map.csv?raw";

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
export const screens = parsed.data;
export const screenById = new Map(
  screens.map((screen) => [screen.screen_id, screen]),
);
