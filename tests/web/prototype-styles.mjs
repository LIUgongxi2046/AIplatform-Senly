export const PROTOTYPE_STYLE_SHEETS = [
  "business.css",
  "assets/vendor/editors.css",
  "features.css",
  "studio.css",
  "workspace-refinement.css",
  "business-contracts.css",
  "experience-v3.css",
  "product-assets-v3.css",
  "conversation-scenarios-v6.css",
  "agent-observability-v3.css",
  "heysenly-v3.css",
  "business-scenarios-v4.css",
  "developer-workspace-v4.css",
  "capability-scenarios-v4.css",
  "employee-usage-v4.css",
  "experience-v4.css",
  "developer-experience-v7.css",
  "knowledge-workspace-v7.css",
  "workspace-v7.css",
  "navigation-v7.css",
  "workspace-shell-v9.css",
  "layout-v9.css",
];

export function prototypeStyleLinks() {
  return PROTOTYPE_STYLE_SHEETS.map(
    (sheet) => `<link rel="stylesheet" href="/prototype/${sheet}">`,
  ).join("");
}
