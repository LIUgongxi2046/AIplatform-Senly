import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import test from "node:test";
import { chromium } from "playwright";

const origin = process.env.SENLY_FR41_WEB_ORIGIN;
const output = process.env.SENLY_FR41_RUNTIME_OUTPUT;
const sizes = [1440, 1280, 1100, 960, 760, 600, 420];

async function login(browser, account, password, workbench) {
  const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  page.setDefaultTimeout(30_000);
  await page.goto(`${origin}/api/v1/auth/login`);
  await page.getByLabel("账号", { exact: true }).fill(account);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.waitForURL((url) => url.origin === origin && url.pathname === "/");
  await page.goto(`${origin}/#/L02`);
  for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const field = page.getByLabel(label);
    const option = field.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await field.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  const switcher = page.getByLabel("工作台", { exact: true });
  if (await switcher.count()) await switcher.selectOption(workbench);
  return page;
}

async function verifySizes(page, selector) {
  for (const width of sizes) {
    await page.setViewportSize({ width, height: 1000 });
    const result = await page.locator(selector).evaluate((node) => ({
      width: window.innerWidth,
      columns: getComputedStyle(node).gridTemplateColumns.split(" ").length,
    }));
    assert.equal(result.width, width);
    assert.equal(result.columns, width <= 960 ? 1 : 2);
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
}

test("BDD-FR41-UI01，N17 导入阻断和草稿回读，N18 只读试算", async (t) => {
  assert.ok(origin && output);
  const passwords = JSON.parse(await readFile(resolve(output, "private/test-accounts.json"), "utf8"));
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const account = "senly.developer";
  const page = await login(browser, account, passwords[account], "developer");
  await page.goto(`${origin}/#/N17`);
  await page.getByRole("heading", { name: "强类型本体对象与兼容目录" }).waitFor();
  await verifySizes(page, ".gov-split");
  await page.getByRole("button", { name: "导入行业本体包" }).click();
  const dialog = page.getByRole("dialog", { name: "导入行业本体包" });
  await dialog.getByRole("button", { name: "载入库存异常处置 Starter Pack" }).click();
  await dialog.getByLabel("inventory 的目标数据源").waitFor();
  const [blocked] = await Promise.all([
    page.waitForResponse((response) => response.url().endsWith("/ontology/packs/import")),
    dialog.getByRole("button", { name: "校验并导入本体包" }).click(),
  ]);
  assert.equal(blocked.status(), 422);
  assert.equal((await blocked.json()).code, "SOURCE_MAPPING_MISSING");
  await dialog.getByText("导入需要完整的目标环境数据源映射").waitFor();
  await dialog.getByRole("button", { name: "关闭" }).click();

  const code = `StockBatch-${randomUUID().slice(0, 8)}`;
  await page.getByRole("button", { name: "创建对象" }).click();
  const editor = page.getByRole("dialog", { name: "创建强类型对象" });
  await editor.getByLabel("对象标识").fill(code);
  await editor.getByLabel("名称").fill(code);
  await editor.getByLabel("修订").fill("v1");
  await editor.getByLabel("字段名").fill("batch_id");
  await editor.getByLabel("单位").fill("-");
  await editor.getByLabel("来源列").fill("inventory.batch_id");
  const [created] = await Promise.all([
    page.waitForResponse((response) => response.url().endsWith("/ontology/types") && response.request().method() === "POST"),
    editor.getByRole("button", { name: "保存草稿" }).click(),
  ]);
  assert.equal(created.status(), 201);
  const model = await created.json();
  await page.reload();
  await page.getByRole("button", { name: code, exact: true }).click();
  await page.getByRole("heading", { name: `${code} 属性规范` }).waitFor();
  const [invalid] = await Promise.all([
    page.waitForResponse((response) => response.url().endsWith(`/ontology/types/${model.object_type_id}/publish`)),
    page.getByRole("button", { name: "校验结构与单位并发布" }).click(),
  ]);
  assert.equal(invalid.status(), 422);
  assert.equal((await invalid.json()).code, "ONTOLOGY_PRIMARY_KEY_REQUIRED");
  await page.getByText("需要定义主键", { exact: true }).waitFor();

  await page.goto(`${origin}/#/N18`);
  await page.getByRole("heading", { name: "SecurityMarking 规则矩阵" }).waitFor();
  await verifySizes(page, ".gov-split");
  await page.getByLabel("目标对象").selectOption(model.object_type_id);
  await page.getByLabel("模拟访问身份").selectOption("CLERK");
  await page.getByText("batch_id (uuid)", { exact: true }).waitFor();
});

test("N19 五列血缘与阻断刷新，N20 从工作台读取持久目录", async (t) => {
  assert.ok(origin && output);
  const passwords = JSON.parse(await readFile(resolve(output, "private/test-accounts.json"), "utf8"));
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const developers = await login(browser, "senly.developer", passwords["senly.developer"], "developer");
  const api = developers.context().request;
  const session = await (await api.get(`${origin}/api/v1/session`)).json();
  const { environment_id, organization_id } = session.current_scope;
  const csrf = (await developers.context().cookies(origin)).find((cookie) => cookie.name === "senly_csrf");
  assert.ok(csrf);
  const ancestry = ["SOURCE", "PRODUCT", "ONTOLOGY", "PLUGIN", "APPLICATION"];
  const ids = ancestry.map(() => randomUUID());
  function createEdge(upstream, downstream) {
    return api.post(`${origin}/api/v1/ontology/lineage`, {
      headers: { Origin: origin, "X-CSRF-Token": csrf.value },
      data: {
        edge_id: randomUUID(), environment_id, organization_id, upstream_kind: ancestry[upstream],
        upstream_id: ids[upstream], upstream_revision: "v1", downstream_kind: ancestry[downstream],
        downstream_id: ids[downstream], downstream_revision: "v1", revalidation_state: "VALID",
      },
    });
  }
  for (let index = 0; index < ancestry.length - 1; index += 1) {
    const response = await createEdge(index, index + 1);
    assert.equal(response.status(), 201, await response.text());
  }
  const cycle = await createEdge(3, 1);
  assert.equal(cycle.status(), 409);
  assert.equal((await cycle.json()).code, "ONTOLOGY_LINEAGE_CYCLE");
  await developers.goto(`${origin}/#/N19`);
  await developers.getByRole("heading", { name: /全链路血缘与变更阻断画布/ }).waitFor();
  const canvas = developers.getByRole("region", { name: "血缘依赖画布" });
  await canvas.waitFor();
  assert.equal(await canvas.locator(".gov-lineage-col-title").count(), 5);
  await canvas.locator(".lf-graph").waitFor();
  await developers.getByLabel("血缘节点").selectOption(`PRODUCT:${ids[1]}`);
  await developers.getByRole("button", { name: "登记上游破坏性变更" }).click();
  const impact = developers.getByRole("dialog", { name: "登记上游破坏性变更" });
  await impact.getByLabel("变更修订").fill("v2");
  await impact.getByRole("button", { name: "登记并阻断下游" }).click();
  await impact.waitFor({ state: "hidden" });
  await developers.getByText("REVALIDATION_REQUIRED", { exact: true }).first().waitFor();
  await developers.reload();
  await developers.getByText("REVALIDATION_REQUIRED", { exact: true }).first().waitFor();
  await developers.setViewportSize({ width: 600, height: 1000 });
  assert.ok(await canvas.evaluate((node) => node.scrollWidth > node.clientWidth));
  const employee = await login(browser, "senly.employee", passwords["senly.employee"], "employee");
  const forbidden = await employee.context().request.get(`${origin}/api/v1/ontology/markings`);
  assert.equal(forbidden.status(), 403);
  await employee.goto(`${origin}/#/N20`);
  await employee.getByRole("heading", { name: "ActionProposal 暂存写回队列" }).waitFor();
  await verifySizes(employee, ".gov-split");
  await employee.reload();
  await employee.getByRole("heading", { name: "ActionProposal 暂存写回队列" }).waitFor();
});
