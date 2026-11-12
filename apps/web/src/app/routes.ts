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
