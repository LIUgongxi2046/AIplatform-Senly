import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("D03 查询原模型回执并展示确认费用", { timeout: 90_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const { project_id, application_id, run_id, call_id, settled_expiry } =
    JSON.parse(process.env.SENLY_D03_RECEIPT_SCOPE);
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
  const path = `/api/v1/applications/${application_id}/debug-runs/${run_id}/calls/${call_id}/original-receipt`;
  const debug = new URLSearchParams({
    project: project_id,
    application: application_id,
    devrun: run_id,
  });
  if (!settled_expiry) debug.set("node", "model");
  const lookup = page.getByRole("button", { name: "查询原调用", exact: true });
  await page.goto(`${origin}/#/D03?${debug}`);
  const result = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path &&
      response.request().method() === (settled_expiry ? "GET" : "POST"),
  );
  await lookup.click();
  const response = await result;
  assert.equal(
    response.status(),
    200,
    response.ok() ? undefined : await response.text(),
  );
  assert.equal((await response.json()).call_id, call_id);
  const trace = page.getByRole("region", { name: "节点执行与变量" });
  await trace.getByText("0.01000000 CNY", { exact: true }).waitFor();
  await trace.getByText("等待上游", { exact: true }).waitFor();
  await page
    .getByRole("region", { name: "运行结果" })
    .getByText(settled_expiry ? "已超时" : "运行失败", { exact: true })
    .waitFor();
  await page.reload();
  const reopened = page.waitForResponse(
    (read) =>
      new URL(read.url()).pathname === path &&
      read.request().method() === "GET",
  );
  await lookup.click();
  assert.equal((await reopened).status(), 200);
  await trace.getByText("0.01000000 CNY", { exact: true }).waitFor();
});
