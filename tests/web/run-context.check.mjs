import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("AX-FR14 正式SIMULATED入口从服务端读取原Run范围", async (t) => {
  const { configuration, configuration_sha256, dataset } =
    await loadRuntimeConfig();
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  const errors = [];
  const traffic = [];
  const modules = new Set();
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (url.pathname.endsWith("/src/app/context.ts")) modules.add(url.href);
    if (url.pathname.startsWith("/api/v1/"))
      traffic.push({ path: url.pathname, status: response.status() });
  });
  const metadata = await context.request.get(
    `${configuration.web_origin}/__simulated-c05-config`,
  );
  assert.deepEqual(await metadata.json(), {
    environment: "SIMULATED",
    configuration_sha256,
  });
  await page.goto(
    `${configuration.web_origin}/__simulated-c05-runtime#R02?run=${dataset.run_id}`,
  );
  await page
    .getByLabel("任务消息", { exact: true })
    .waitFor({ timeout: 15000 });
  await page
    .getByText("连接状态 streaming", { exact: true })
    .waitFor({ timeout: 30000 });
  assert.equal(modules.size, 1);
  const current = await page.evaluate(
    async (moduleURL) => {
      const { contextStore } = await import(moduleURL);
      const state = contextStore.store.getState();
      return {
        context: state.context,
        current_scope: state.session?.current_scope ?? null,
      };
    },
    [...modules][0],
  );
  assert.equal(current.context.scope_source, "RUN");
  assert.equal(current.context.object_id, dataset.run_id);
  assert.equal(current.context.organization_id, dataset.organization_id);
  assert.equal(current.context.environment_id, dataset.environment_id);
  assert.equal(current.current_scope, null);
  const runRead = traffic.findIndex(
    (item) => item.path === `/api/v1/runs/${dataset.run_id}`,
  );
  const snapshotRead = traffic.findIndex((item) =>
    item.path.endsWith("/snapshot"),
  );
  assert.ok(runRead >= 0 && snapshotRead > runRead);
  assert.equal(traffic[runRead].status, 200);
  assert.equal(traffic[snapshotRead].status, 200);
  assert.equal(await page.getByRole("alert").count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    JSON.stringify({
      environment: "SIMULATED",
      configuration_sha256,
      run_id: dataset.run_id,
      scope_source: current.context.scope_source,
      traffic,
      passed_at: new Date().toISOString(),
    }),
  );
});
