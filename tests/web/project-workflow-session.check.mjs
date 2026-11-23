import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("D03 复用会话且 F10 回读原运行", { timeout: 120_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const { project_id, application_id } = JSON.parse(
    process.env.SENLY_D03_SESSION_SCOPE,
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
  const path = `/api/v1/applications/${application_id}/debug-runs`;
  await page.goto(
    `${origin}/#/F02?project=${project_id}&application=${application_id}`,
  );
  await page
    .getByRole("group", { name: "画布缩略图" })
    .getByRole("button", { name: "追加记录", exact: true })
    .click();
  const inspector = page.getByRole("complementary", { name: "节点配置" });
  assert.equal(
    await inspector.getByLabel("目标变量", { exact: true }).inputValue(),
    "conversation.report.history",
  );
  assert.equal(
    await inspector.getByLabel("赋值方式", { exact: true }).inputValue(),
    "追加",
  );
  await page.getByRole("link", { name: "运行调试", exact: true }).click();

  async function run(report, sessionId = "") {
    await page.getByLabel("执行范围", { exact: true }).selectOption("service");
    await page.getByLabel("会话", { exact: true }).selectOption(sessionId);
    await page
      .getByLabel("输入 JSON", { exact: true })
      .fill(JSON.stringify({ store_code: "门店甲", report }));
    const running = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === path &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "运行调试", exact: true }).click();
    const executed = await running;
    assert.equal(executed.status(), 201, await executed.text());
    assert.equal(executed.request().postDataJSON().scope, "workflow");
    const result = await executed.json();
    assert.equal(result.execution_state, "Succeeded");
    await page.waitForURL(
      (url) =>
        new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
        result.run_id,
    );
    return result;
  }

  const first = await run("浏览器首次报告");
  assert.deepEqual(first.report.workflow.output.history, ["浏览器首次报告"]);
  const second = await run("浏览器后续报告", first.session_id);
  assert.equal(second.session_id, first.session_id);
  assert.deepEqual(second.report.workflow.output.history, [
    "浏览器首次报告",
    "浏览器后续报告",
  ]);
  const nodes = page.getByRole("region", { name: "节点执行与变量" });
  await nodes.getByRole("button", { name: "追加记录", exact: true }).click();
  const output = nodes.locator(".dev4-node-detail pre").filter({
    hasText: "浏览器首次报告",
  });
  await output.waitFor();
  await page.reload();
  await output.waitFor();

  await page.goto(
    `${origin}/#/F09?project=${project_id}&application=${application_id}`,
  );
  const boundary = page.getByRole("region", { name: "运行边界与配置版本" });
  await boundary.getByRole("cell", { name: "流程文档", exact: true }).waitFor();
  const runs = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/runs" &&
      url.searchParams.get("project_id") === project_id &&
      url.searchParams.get("application_id") === application_id
    );
  });
  await boundary.getByRole("link", { name: "查看运行与人工记录" }).click();
  const recorded = await runs;
  assert.equal(recorded.status(), 200);
  await page
    .getByRole("heading", { name: "运行历史与日志", exact: true })
    .waitFor();
  const runRow = page.getByRole("row").filter({ hasText: second.run_id });
  await runRow.getByRole("cell", { name: "4", exact: true }).waitFor();
  await runRow.getByRole("link", { name: "查看本次记录" }).click();
  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
      second.run_id,
  );
  const detail = page.getByRole("region", { name: "当前运行记录" });
  await detail
    .getByText(second.report.workflow.revision_ref, { exact: true })
    .waitFor();
  const append = detail.locator("details.trace-node").filter({
    has: page.locator("summary").filter({ hasText: "追加记录" }),
  });
  await append.locator("summary").click();
  await append.getByText("浏览器首次报告", { exact: false }).waitFor();
  await detail.getByText("本次路径与未执行分支", { exact: true }).click();
  await detail
    .getByText("登记报告 → 覆盖报告 · 完成", { exact: true })
    .waitFor();
  const replay = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === path && url.searchParams.get("run_id") === second.run_id
    );
  });
  await page.reload();
  assert.equal((await replay).status(), 200);
  await detail.getByText(second.run_id, { exact: true }).waitFor();
  await detail
    .getByText(second.report.workflow.revision_ref, { exact: true })
    .waitFor();

  const nextPage = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname === path && url.searchParams.has("cursor");
  });
  await page.getByRole("button", { name: "加载更多运行", exact: true }).click();
  const continued = await nextPage;
  assert.equal(continued.status(), 200, await continued.text());
  const { items } = await continued.json();
  const older = items.find((item) => item.report.workflow);
  assert.ok(older);
  const olderRow = page.getByRole("row").filter({ hasText: older.run_id });
  await olderRow.getByRole("link", { name: "查看本次记录" }).click();
  await detail.getByText(older.run_id, { exact: true }).waitFor();
  const selected = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === path && url.searchParams.get("run_id") === older.run_id
    );
  });
  await detail.getByRole("link", { name: "查看调试详情" }).click();
  assert.equal((await selected).status(), 200);
  await page
    .getByRole("region", { name: "节点执行与变量" })
    .getByRole("button", { name: "追加记录", exact: true })
    .waitFor();
});
