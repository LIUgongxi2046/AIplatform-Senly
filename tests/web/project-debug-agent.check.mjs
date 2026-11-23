import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("F02 到 D03 的 Agent 查询", { timeout: 90_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const { project_id, application_id, action_id } = JSON.parse(
    process.env.SENLY_D03_AGENT_SCOPE,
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
  page.setDefaultTimeout(30_000);
  const path = `/api/v1/applications/${application_id}`;
  await page.goto(
    `${origin}/#/F02?project=${project_id}&application=${application_id}`,
  );
  await page
    .getByRole("group", { name: "画布缩略图" })
    .getByRole("button", { name: "原单据核对", exact: true })
    .click();
  const inspector = page.getByRole("complementary", { name: "节点配置" });
  assert.equal(
    await inspector.getByLabel("工具", { exact: true }).inputValue(),
    "query_action",
  );
  await inspector.getByLabel("最大迭代", { exact: true }).fill("4");
  await inspector.getByRole("button", { name: "应用配置" }).click();
  const saving = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `${path}/workflow` &&
      response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const saved = await saving;
  assert.equal(
    saved.status(),
    200,
    saved.ok() ? undefined : await saved.text(),
  );
  const latest = await saved.json();
  assert.equal(
    latest.workflow.nodes.find((node) => node.id === "agent").configuration
      .最大迭代,
    "4",
  );
  await page.getByRole("link", { name: "运行调试", exact: true }).click();
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page.getByLabel("输入 JSON", { exact: true }).fill(
    JSON.stringify({
      store_code: "SIMULATED-D03",
      total: 42,
      action_id,
    }),
  );
  const running = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `${path}/debug-runs` &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const executed = await running;
  assert.equal(
    executed.status(),
    201,
    executed.ok() ? undefined : await executed.text(),
  );
  const original = await executed.json();
  assert.equal(original.execution_state, "Succeeded");
  assert.equal(
    original.report.application_revision,
    latest.application_revision,
  );
  assert.deepEqual(original.report.workflow.output, {
    total: 42,
    accepted: true,
  });
  const agent = original.report.workflow.steps.find(
    (step) => step.node_id === "agent",
  );
  assert.equal(agent.output.call_ids.length, 2);
  const [tool] = agent.output.tools;
  assert.equal(tool.tool_id, "query_action");
  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
      original.run_id,
  );
  const node = page.getByRole("region", { name: "节点执行与变量" });
  await node.getByRole("button", { name: "原单据核对", exact: true }).click();
  const evidence = node.locator(".dev4-node-detail pre").filter({
    hasText: tool.result_ref,
  });
  await evidence.waitFor();
  await page.reload();
  await evidence.waitFor();
});
