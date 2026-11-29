export function parseRoute(hash: string) {
  const url = new URL(hash.replace(/^#\/?/, ""), "https://senly.invalid/");
  const screen_id = url.pathname.slice(1) || "H01";
  if (!/^[A-Z][0-9]{2}$/.test(screen_id)) throw new Error("页面标识无效");
  return { screen_id, params: url.searchParams };
}

export function routeHref(screen_id: string, params: URLSearchParams) {
  const search = params.toString();
  return `/${screen_id}${search ? `?${search}` : ""}`;
}

export const projectTabs = [
  ["D02", "配置与依赖"], ["F02", "构建"], ["D03", "调试"], ["J01", "评估"],
  ["D08", "发布与接入"], ["D05", "版本"], ["D09", "环境"],
] as const;

export function evaluationPage(id: string) {
  return /^J0[1-8]$/.test(id);
}

export function modelTabs(id: string, params?: URLSearchParams) {
  if (id === "M01" || id === "M02" || (id === "M12" && !params?.has("model"))) {
    return [
      {id: "M01", label: "模型目录", active: id !== "M12", query: ""},
      {id: "M12", label: "调用授权", active: id === "M12", query: ""},
    ];
  }
  const search = params?.toString();
  const query = search ? `?${search}` : "";
  return ([["M04","服务详情"],["M03","接入验证"],["M05","版本与启用"],
    ["M12","调用授权"],["M08","服务凭证"]] as const)
    .map(([key,label]) => ({id: key, label, query, active: id === key}));
}

export function projectPage(id: string) {
  return /^(D(0[2-9]|1[0-5])|F(0[2-9]|1[0-4]))$/.test(id) || evaluationPage(id) ||
    ["K10", "K13", "K19"].includes(id);
}

export function evaluationOrigin(params: URLSearchParams) {
  let current = params;
  const seen = new Set<string>();
  for (let depth = 0; depth < 6; depth++) {
    const origin = current.get("evalFrom");
    if (origin === "J01" || origin === "D01") return origin;
    const back = current.get("return");
    if (!back || !/^#\/?[A-Z]\d{2}(?:\?|$)/.test(back) || seen.has(back)) break;
    seen.add(back);
    const parent = parseRoute(back);
    if (parent.screen_id.startsWith("D")) return "D01";
    if (evaluationPage(parent.screen_id) && !parent.params.has("project")) return "J01";
    current = parent.params;
  }
  return params.has("project") ? "D01" : "J01";
}

export function projectTabHref(id: string, params: URLSearchParams) {
  const query = new URLSearchParams();
  for (const key of ["project", "application", "environment", "return"]) {
    const value = params.get(key);
    if (value) query.set(key, value);
  }
  if (evaluationPage(id) && query.has("project"))
    query.set("evalFrom", evaluationOrigin(params));
  return routeHref(id, query);
}
