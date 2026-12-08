import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import test from "node:test";
import { fileURLToPath } from "node:url";
import Papa from "papaparse";
import { governanceNav, governanceRoutes } from "../../apps/web/src/app/governance-routes.ts";
import { parseRoute, routeHref } from "../../apps/web/src/app/routes.ts";

test("AC-C09 14 个治理页面保留 HashRouter 深链接和岗位导航", () => {
  const csv = readFileSync(new URL("../../design/prd-prototype-map-v1.8.0.csv", import.meta.url), "utf8");
  const { data, errors } = Papa.parse(csv, { header: true, skipEmptyLines: true });
  assert.deepEqual(errors, []);
  assert.deepEqual(Object.keys(governanceRoutes), data.map((page) => page.screen_id));
  for (const page of data) {
    const id = page.screen_id;
    const hash = new URL(page.route, "https://senly.invalid").hash;
    assert.equal(parseRoute(hash).screen_id, id);
    const params = new URLSearchParams({ return: hash });
    assert.deepEqual(parseRoute(`#${routeHref(id, params)}`).params, params);
    const route = governanceRoutes[id];
    assert.ok(route.parents[page.checked_role]);
    for (const [role, parent] of Object.entries(route.parents)) {
      assert.ok(governanceNav(parent, role).some((entry) => entry.id === id));
      assert.ok(governanceNav(id, role).some((entry) => entry.id === id));
    }
  }
  assert.deepEqual(governanceNav("J09", "employee"), []);
  assert.deepEqual(governanceNav("N20", "developer"), []);
  assert.deepEqual(governanceNav("W01", "employee").map(({ id }) => id), ["N20"]);
  assert.deepEqual(governanceNav("A01", "employee").map(({ id }) => id), ["T15"]);
});

test("三域治理菜单入口、二级栏目归属与主导航高亮保持一致", async () => {
  const hooks = registerHooks({
    load(url, context, nextLoad) {
      if (url.endsWith(".csv?raw")) {
        return {
          format: "module",
          shortCircuit: true,
          source: `export default ${JSON.stringify(readFileSync(fileURLToPath(new URL(url)), "utf8"))}`,
        };
      }
      return nextLoad(url, context);
    },
  });
  try {
    const { activeNav, groups, secondary } = await import("../../apps/web/src/shell/navigation.ts");
    const govIds = groups("governance").flatMap(([, items]) => items.map(({ id }) => id));
    const devIds = groups("developer").flatMap(([, items]) => items.map(({ id }) => id));
    const empIds = groups("employee").flatMap(([, items]) => items.map(({ id }) => id));
    assert.ok(["J09", "N17", "T15"].every((id) => govIds.includes(id)));
    assert.ok(["J09", "N17", "T15"].every((id) => devIds.includes(id)));
    assert.ok(["T15", "N20"].every((id) => empIds.includes(id)));

    assert.equal(activeNav("J10", "governance"), "J09");
    assert.equal(activeNav("N18", "governance"), "N17");
    assert.equal(activeNav("T18", "governance"), "T15");
    assert.equal(activeNav("M01", "governance"), "M12");
    assert.equal(activeNav("T14", "governance"), "T14");

    const sceneTabs = secondary("B03", "governance").map(({ id }) => id);
    assert.ok(sceneTabs.includes("B28"));
    assert.ok(sceneTabs.includes("B03"));
    assert.ok(sceneTabs.includes("B07"));
  } finally {
    hooks.deregister();
  }
});
