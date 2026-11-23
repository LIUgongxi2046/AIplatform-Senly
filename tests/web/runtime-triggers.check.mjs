import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR12 F08 保存并刷新回读触发器启停历史", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const created = await globalThis.fetch(`${backend}/__simulation/control`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Simulation-Control": fixture.control_secret,
    },
    body: JSON.stringify({ operation: "new_trigger_run" }),
  });
  assert.equal(created.status, 200);
  const { run_id } = await created.json();
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  page.setDefaultTimeout(120_000);
  await page.goto(`${origin}/#/L02`, { waitUntil: "domcontentloaded" });
  for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(name);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  const scope = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/session/scope" &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "进入工作空间" }).click();
  assert.equal((await scope).status(), 200);
  await page.waitForURL(/#\/(H01|W01)/);
  const scheduleProjection = async () => {
    const response = await context.request.get(`${origin}/api/v1/triggers`);
    assert.equal(response.status(), 200);
    const { items } = await response.json();
    return items.find((item) => item.node_key === "trigger-schedule").schedule;
  };
  const begin = Date.now();
  let projection = await scheduleProjection();
  while (
    projection.last_disposition !== "CREATED" &&
    Date.now() - begin < 10_000
  ) {
    await delay(100);
    projection = await scheduleProjection();
  }
  assert.equal(projection.last_disposition, "CREATED");
  assert.equal(projection.timezone, "Asia/Shanghai");
  assert.ok(Date.parse(projection.next_run_at) > Date.now());
  const triggers = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/v1/triggers",
  );
  await page.goto(`${origin}/#/F08`);
  assert.equal((await triggers).status(), 200);
  const settings = (node) =>
    page.locator("li.insight-row").filter({
      has: page.getByText(node, { exact: true }),
    });
  const schedule = settings("trigger-schedule");
  await schedule.getByText(/Cron .* Asia\/Shanghai/).waitFor();
  await page.getByText("已创建任务", { exact: true }).waitFor();
  const nextTime = new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: projection.timezone,
  }).format(new Date(projection.next_run_at));
  await page.getByText(nextTime, { exact: true }).waitFor();
  const webhook = settings("trigger-webhook");
  const history = page.getByRole("table", { name: "触发器启停历史" });

  await webhook.getByRole("button", { name: "启停历史" }).click();
  await page.getByText("当前触发器暂无启停记录。").waitFor();
  const path = "/api/v1/triggers/trigger-schedule/state";
  const off = page.waitForResponse((response) => response.url().endsWith(path));
  await schedule.getByRole("button", { name: "停用", exact: true }).click();
  assert.equal((await off).status(), 201);
  assert.equal((await scheduleProjection()).next_run_at, null);
  await page.getByText("已停用", { exact: true }).waitFor();
  await history.getByText("停用", { exact: true }).waitFor();
  await history.getByRole("link", { name: run_id }).waitFor();

  const on = page.waitForResponse((response) => response.url().endsWith(path));
  await schedule.getByRole("button", { name: "启用", exact: true }).click();
  assert.equal((await on).status(), 201);
  assert.equal(
    (await scheduleProjection()).next_run_at,
    projection.next_run_at,
  );
  await history.getByText("启用", { exact: true }).waitFor();
  await page.reload();
  await schedule.getByRole("button", { name: "启停历史" }).click();
  await history.getByText("启用", { exact: true }).waitFor();
  assert.deepEqual(await history.locator("tbody .pill").allTextContents(), [
    "启用",
    "停用",
  ]);
  await webhook.getByRole("button", { name: "启停历史" }).click();
  await page.getByText("当前触发器暂无启停记录。").waitFor();
  assert.equal(await history.count(), 0);
  await schedule.getByRole("button", { name: "启停历史" }).click();
  await history.getByRole("link", { name: run_id }).first().click();
  await page.getByRole("heading", { name: "任务详情", exact: true }).waitFor();
  await page
    .locator(".object-line")
    .getByText(run_id, { exact: true })
    .waitFor();
});
