import type { ComponentType } from "react";
import type { ScreenModules, ScreenProps } from "../../app/SenlyApplication";
import {
  K01Page,
  K02Page,
  K03Page,
  K04Page,
  K05Page,
  K06Page,
  K07Page,
  K08Page,
  K09Page,
  K11Page,
  K12Page,
  K14Page,
  K15Page,
  K16Page,
  K17Page,
  K18Page,
  K19Page,
  K20Page,
  K21Page,
  L09Page,
  L16Page,
} from "./pages";

function registered(component: ComponentType<ScreenProps>) {
  return () => Promise.resolve({ default: component });
}

export const screens: ScreenModules = {
  K01: registered(K01Page),
  K02: registered(K02Page),
  K03: registered(K03Page),
  K04: registered(K04Page),
  K05: registered(K05Page),
  K06: registered(K06Page),
  K07: registered(K07Page),
  K08: registered(K08Page),
  K09: registered(K09Page),
  K11: registered(K11Page),
  K12: registered(K12Page),
  K14: registered(K14Page),
  L09: registered(L09Page),
  L16: registered(L16Page),
  K15: registered(K15Page),
  K16: registered(K16Page),
  K17: registered(K17Page),
  K18: registered(K18Page),
  K19: registered(K19Page),
  K20: registered(K20Page),
  K21: registered(K21Page),
};
