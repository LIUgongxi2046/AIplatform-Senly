import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR12 R04 取消后从原任务创建及回读关联任务", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const control = async (operation, input = {}) => {
    const response = await globalThis.fetch(`${backend}/__simulation/control`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Simulation-Control": fixture.control_secret,
      },
      body: JSON.stringify({ operation, ...input }),
    });
    assert.equal(response.status, 200, operation);
    return response.json();
  };
  const original = await control("new_run");
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  const source = `/api/v1/runs/${original.run_id}`;
  const continuation = `${source}/continuations`;
  const continuationUrl = `${origin}${continuation}`;
  const readSource = async () => {
    const response = await context.request.get(`${origin}${source}/snapshot`);
    assert.equal(response.status(), 200);
    return response.json();
  };
  await page.goto(`${origin}/#/R02?run=${original.run_id}`);
  await page.getByRole("link", { name: "处理任务", exact: true }).click();
  for (const [width, height, columns] of [
    [1440, 1000, 2],
    [420, 720, 1],
  ]) {
    await page.setViewportSize({ width, height });
    const actual = await page
      .locator(".configuration.section-space")
      .evaluate(
        (element) =>
          element.ownerDocument.defaultView
            .getComputedStyle(element)
            .gridTemplateColumns.split(" ").length,
      );
    assert.equal(actual, columns);
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page
    .getByLabel("处理依据", { exact: true })
    .fill("确认保留原结果并停止未完成步骤");
  const cancelled = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${source}/cancel`) &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  assert.equal((await cancelled).status(), 200);
  const terminal = await readSource();
  assert.equal(terminal.run.execution_state, "Cancelled");
  assert.ok(
    terminal.resources.some((item) => item.resource_type === "message"),
  );
  await page
    .getByLabel("处理依据", { exact: true })
    .fill("继续尚未完成的原任务目标");
  const writes = [];
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      new URL(request.url()).pathname === continuation
    )
      writes.push(request);
  });
  const accepted = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${source}/continuations`) &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "确认处理", exact: true })
    .evaluate((button) => {
      button.click();
      button.click();
    });
  const response = await accepted;
  assert.equal(response.status(), 202);
  const continued = await response.json();
  assert.notEqual(continued.run_id, original.run_id);
  assert.equal(continued.resumed_from_run_id, original.run_id);
  assert.equal(continued.initiator_id, terminal.run.initiator_id);
  assert.equal(continued.execution_state, "Running");
  const newRun = page.getByText(continued.run_id, { exact: true });
  await newRun.waitFor();
  await page.reload();
  await newRun.waitFor();
  const after = await readSource();
  assert.equal(after.run.version, terminal.run.version);
  assert.equal(after.run.execution_state, "Cancelled");
  assert.deepEqual(after.resources, terminal.resources);
  assert.equal(writes.length, 1);
  const csrf = (await context.cookies()).find(
    (cookie) => cookie.name === "senly_csrf",
  );
  assert.ok(csrf);
  const persisted = await context.request.get(continuationUrl);
  assert.equal(persisted.status(), 200);
  assert.equal((await persisted.json()).run_id, continued.run_id);
  const repeat = () =>
    context.request.post(continuationUrl, {
      headers: {
        Origin: origin,
        "Idempotency-Key": writes[0].headers()["idempotency-key"],
        "X-CSRF-Token": csrf.value,
      },
      data: writes[0].postDataJSON(),
    });
  const replay = await repeat();
  assert.equal(replay.status(), 202);
  assert.equal((await replay.json()).run_id, continued.run_id);
  await control("revoke_notification_source", { text: original.run_id });
  assert.equal((await context.request.get(continuationUrl)).status(), 403);
  assert.equal((await repeat()).status(), 403);
});
