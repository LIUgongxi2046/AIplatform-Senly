import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import test from "node:test";
import { setTimeout } from "node:timers/promises";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("M03 使用已发布配置执行验证并重读原运行", { timeout: 120_000 }, async (t) => {
  const { configuration, dataset } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const accounts = JSON.parse(await readFile(
    join(dirname(configuration.session_path), "test-accounts.json"), "utf8",
  ));
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(30_000);
  await page.goto(`${origin}/#/L01`);
  await page.getByRole("link", { name: "企业账号登录" }).click();
  await page.getByLabel("账号", { exact: true }).fill("senly.governance");
  await page.getByLabel("密码", { exact: true }).fill(accounts["senly.governance"]);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.waitForURL(/#\/(L02|H01|W01|G01|F07)$/);
  if (/#\/?L02$/.test(page.url())) {
    for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const field = page.getByLabel(label);
      const allowed = field.locator("option").nth(1);
      await allowed.waitFor({ state: "attached" });
      await field.selectOption(await allowed.getAttribute("value"));
    }
    await page.getByRole("button", { name: "进入工作空间" }).click();
    await page.waitForURL(/#\/(H01|W01|G01|F07)/);
  }
  const session = await context.request.get(`${origin}/api/v1/session`);
  assert.equal(session.status(), 200);
  assert.equal((await session.json()).current_scope.purpose, dataset.purpose);

  const model = `/api/v1/models/${dataset.model_id}`;
  const profilesRead = page.waitForResponse((response) => {
    const query = new URL(response.url());
    return query.pathname === "/api/v1/asset-revisions" &&
      query.searchParams.get("kind") === "MODEL_VERIFICATION_PROFILE";
  });
  await page.goto(`${origin}/#/M03?model=${dataset.model_id}`);
  const available = await profilesRead;
  assert.equal(available.status(), 200);
  assert.equal((await available.json()).items.length, 1);
  const configurationField = page.locator("label.field").filter({ hasText: "验证配置" })
    .locator("select");
  const profile = configurationField.locator("option").filter({ hasText: "SIMULATED模型验证配置" });
  await profile.waitFor({ state: "attached" });
  await configurationField.selectOption(await profile.getAttribute("value"));
  const submitted = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `${model}/verify`,
  );
  await page.getByRole("button", { name: "执行验证", exact: true }).click();
  const accepted = await submitted;
  assert.equal(accepted.status(), 202);
  const verification = (await accepted.json()).verification_ref;
  assert.ok(verification);

  let result;
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    const history = await context.request.get(`${origin}${model}/verifications`);
    assert.equal(history.status(), 200);
    result = (await history.json()).find((item) => item.verification_id === verification);
    if (result?.status !== undefined && result.status !== "Pending") break;
    await setTimeout(250);
  }
  assert.equal(result?.status, "Passed");
  assert.equal(result.call_ids.length, 1);
  const recordRow = page.getByRole("row").filter({ hasText: verification });
  await page.getByRole("button", { name: "刷新验证记录", exact: true }).click();
  await recordRow.getByText(result.call_ids[0], { exact: true }).waitFor();
  const runLink = recordRow.getByRole("link", { name: "查看运行", exact: true });
  assert.ok((await runLink.getAttribute("href")).endsWith(`run=${result.run_id}`));
  const stored = await context.request.get(`${origin}/api/v1/results/${result.result_ref}`);
  assert.equal(stored.status(), 200);
  assert.deepEqual((await stored.json()).content, result);
  const [callId] = result.call_ids;
  const usageRead = page.waitForResponse((response) =>
    new URL(response.url()).pathname === `/api/v1/usage/calls/${callId}`,
  );
  await recordRow.getByRole("link", { name: callId, exact: true }).click();
  await page.waitForURL((url) => url.hash === `#/U04?call=${callId}`);
  const usage = await usageRead;
  assert.equal(usage.status(), 200);
  const receipt = await usage.json();
  assert.equal(receipt.call_id, callId);
  assert.equal(receipt.run_id, result.run_id);
  const details = page.getByRole("region", { name: "调用计量详情" });
  await details.getByText("request_count", { exact: true }).waitFor();
  await details.getByText("0.01000000", { exact: true }).waitFor();
});
