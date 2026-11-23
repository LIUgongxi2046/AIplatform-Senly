import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("F02 配置和 D03 结果回读", { timeout: 90_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const { project_id, application_id, aggregation } = JSON.parse(
    process.env.SENLY_D03_STRUCTURED_SCOPE,
  );
  const frontend = spawn(process.execPath, ["tests/web/runtime-server.mjs"], {
    stdio: ["ignore", "pipe", "inherit"],
  });
  t.after(async () => {
    if (frontend.exitCode !== null || frontend.signalCode !== null) return;
    const stopped = once(frontend, "exit");
    frontend.kill();
    await stopped;
  });
  await Promise.race([
    once(frontend.stdout, "data"),
    once(frontend, "exit").then(() => {
      throw new Error("网页联调服务未启动");
    }),
  ]);
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(cookies);
  const page = await context.newPage();
  page.setDefaultTimeout(35_000);
  const path = `/api/v1/applications/${application_id}`;
  await page.goto(
    `${origin}/#/F02?project=${project_id}&application=${application_id}`,
  );
  await page
    .getByRole("group", { name: "画布缩略图" })
    .getByRole("button", {
      name: aggregation ? "经营结果" : "问题分类",
      exact: true,
    })
    .click();
  const inspector = page.getByRole("complementary", { name: "节点配置" });
  assert.equal(
    await inspector
      .getByLabel(aggregation ? "变量分组" : "分类", { exact: true })
      .inputValue(),
    aggregation ? "经营结果" : "库存查询, 知识查询",
  );
  await page.getByRole("link", { name: "运行调试", exact: true }).click();
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page.getByLabel("输入 JSON", { exact: true }).fill(
    JSON.stringify(
      aggregation
        ? { store_code: "门店乙", total: 0, on_hand: 12 }
        : {
            store_code: "SIMULATED-BROWSER",
            total: 7,
            query: "库存查询 门店乙 12",
          },
    ),
  );
  const running = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `${path}/debug-runs` &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const executed = await running;
  assert.equal(executed.status(), 201, await executed.text());
  const original = await executed.json();
  assert.equal(original.execution_state, "Succeeded");
  const workflow = original.report.workflow;
  const routes = Object.fromEntries(
    workflow.edges.map((edge) => [edge.edge_id, edge.state]),
  );
  assert.equal(routes[aggregation ? "c" : "inventory"], "Selected");
  assert.equal(routes[aggregation ? "b" : "knowledge"], "Skipped");
  if (aggregation) {
    assert.deepEqual(workflow.output.summary, ["库存 12", "门店乙"]);
  }
  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
      original.run_id,
  );
  const nodes = page.getByRole("region", { name: "节点执行与变量" });
  await nodes
    .getByRole("button", {
      name: aggregation ? "经营结果" : "提取库存参数",
      exact: true,
    })
    .click();
  const result = nodes.locator(".dev4-node-detail pre").filter({
    hasText: aggregation ? /"state": "Skipped"/ : /"quantity": 12/,
  });
  await result.waitFor();
  await page.reload();
  await result.waitFor();
});
