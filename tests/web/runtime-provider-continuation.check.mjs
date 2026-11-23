import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile, writeFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("供应方回调从原任务进入关联执行", { timeout: 150_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { phase, original, child, cookies, evidence } = JSON.parse(
    await readFile(process.env.SENLY_PROVIDER_CONTINUATION_FIXTURE, "utf8"),
  );
  const origin = configuration.web_origin;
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
  const openRun = async (run) => {
    await page.goto(`${origin}/#/R01`);
    await page.getByLabel("搜索运行", { exact: true }).fill(run);
    await page.getByRole("button", { name: run, exact: true }).click();
    await page
      .getByRole("heading", { name: "任务详情", exact: true })
      .waitFor();
  };
  const responseFor = (path, method) =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === path &&
        response.request().method() === method,
    );
  const originalPath = `/api/v1/runs/${original.run_id}/continuations`;
  const receipt = page
    .getByRole("status")
    .filter({ hasText: "已登记关联任务" });
  if (phase === "continue") {
    await openRun(original.run_id);
    await page.getByRole("link", { name: "处理任务", exact: true }).click();
    await page.getByLabel("处理依据", { exact: true }).fill("继续原回调任务");
    const submitting = responseFor(originalPath, "POST");
    await page.getByRole("button", { name: "确认处理", exact: true }).click();
    const response = await submitting;
    assert.equal(response.status(), 202, await response.text());
    const linked = await response.json();
    assert.equal(linked.resumed_from_run_id, original.run_id);
    assert.equal(linked.manifest_id, original.manifest_id);
    await receipt.getByText(linked.run_id, { exact: true }).waitFor();
    await page.reload();
    await receipt.getByText(linked.run_id, { exact: true }).waitFor();
    const request = response.request();
    const headers = await request.allHeaders();
    const replay = await context.request.post(`${origin}${originalPath}`, {
      data: request.postDataJSON(),
      headers: {
        Origin: origin,
        "Idempotency-Key": headers["idempotency-key"],
        "X-CSRF-Token": headers["x-csrf-token"],
      },
    });
    assert.equal(replay.status(), 202);
    assert.equal((await replay.json()).run_id, linked.run_id);
    await writeFile(evidence, JSON.stringify({ linked_run: linked.run_id }));
    return;
  }
  if (phase === "revoked") {
    const denied = [];
    for (const [screen, run] of [
      ["R04", original.run_id],
      ["R02", child.run_id],
    ]) {
      const reading = responseFor(`/api/v1/runs/${run}`, "GET");
      await page.goto(`${origin}/#/${screen}?run=${run}`);
      const response = await reading;
      assert.equal(response.status(), 403);
      await page
        .getByRole("alert")
        .getByText("当前没有访问权限", { exact: true })
        .waitFor();
      denied.push({ screen, status: response.status() });
    }
    await writeFile(evidence, JSON.stringify({ denied }));
    return;
  }
  assert.equal(phase, "approve");
  await openRun(original.run_id);
  await page.getByRole("link", { name: "处理任务", exact: true }).click();
  await receipt.getByText(child.run_id, { exact: true }).waitFor();
  await receipt
    .getByRole("link", { name: "查看关联任务", exact: true })
    .click();
  await page.waitForURL(`${origin}/#/R02?run=${child.run_id}`);
  await page.getByRole("link", { name: "处理任务", exact: true }).click();
  await page.getByLabel("处理方式").selectOption("continue");
  const deciding = responseFor(
    `/api/v1/waits/${child.wait_id}/decisions`,
    "POST",
  );
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  const saved = await deciding;
  assert.equal(saved.status(), 201, await saved.text());
  const decision = await saved.json();
  await page.getByText(decision.decision_id, { exact: true }).waitFor();
  await page.getByRole("link", { name: "返回任务详情", exact: true }).click();
  const outcome = page.getByRole("region", { name: "最终结果" });
  await outcome
    .getByText(`结果引用 ${child.result_ref}`, { exact: true })
    .waitFor();
  assert.deepEqual(JSON.parse(await outcome.locator("pre").innerText()), {
    day: "2026-11-29",
  });
  await page.reload();
  await outcome
    .getByText(`结果引用 ${child.result_ref}`, { exact: true })
    .waitFor();
  await writeFile(
    evidence,
    JSON.stringify({
      linked_run: child.run_id,
      decision_id: decision.decision_id,
      result_ref: child.result_ref,
    }),
  );
});
