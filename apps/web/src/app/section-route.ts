import {createContext, useContext} from "react";
import {objectParameter} from "./object-context";
import {evaluationPage, projectPage} from "./routes";

export const SectionRoute = createContext<{screen_id: string; params: URLSearchParams} | null>(null);

export function sectionHref(from: string, params: URLSearchParams, href: string) {
  const match = /^#\/?([A-Z]\d{2})(?:\?([^#]*))?$/.exec(href);
  if (!match) return href;
  const target = match[1]!;
  const next = new URLSearchParams(match[2]);
  const keys: string[] = [];
  if (params.has("project") && projectPage(from) && projectPage(target)) {
    keys.push("project", "application", "environment", "return");
    if (evaluationPage(target)) keys.push("evalFrom");
    if (evaluationPage(from) && ["J04","J07"].includes(target)) keys.push("evaluation");
  }
  const object = objectParameter(target);
  if (object && objectParameter(from) === object) keys.push(object, "version", "environment");
  for (const [pattern, key] of [
    [/^C0[6-9]$/, "campaign"], [/^Q0[2-4]$/, "recall"], [/^I0[2-5]$/, "case"],
    [/^B(1[1-4]|25)$/, "acceptance"],
  ] as const) {
    if (pattern.test(from) && pattern.test(target)) keys.push(key);
  }
  if (["project","application",object].some(key => key && next.has(key) && params.has(key) && next.get(key) !== params.get(key)))
    return href;
  let changed = false;
  for (const key of keys) {
    const value = params.get(key);
    if (value && !next.has(key)) { next.set(key, value); changed = true; }
  }
  return changed ? `#/${target}?${next}` : href;
}

export function useSectionHref() {
  const route = useContext(SectionRoute);
  return (href: string) => route ? sectionHref(route.screen_id, route.params, href) : href;
}
