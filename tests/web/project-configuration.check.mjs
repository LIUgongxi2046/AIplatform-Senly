import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 D02 保存固定推理策略并从新草稿回读", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const seeded = await globalThis.fetch(`${backend}/__simulation/control`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Simulation-Control": fixture.control_secret,
    },
    body: JSON.stringify({ operation: "prepare_project_directory" }),
  });
  assert.equal(seeded.status, 200);
  const source = await seeded.json();
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  await page.goto(`${origin}/#/L02`, { waitUntil: "domcontentloaded" });
  for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(name);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  await page.getByLabel("工作台", { exact: true }).selectOption("developer");
  const directory = `${origin}/#/D01?sort=name&view=list`;
  await page.goto(directory);
  const row = page.getByRole("row").filter({
    has: page.getByText("SIMULATED 开发目录 01", { exact: true }),
  });
  await row.getByRole("link", { name: "进入项目", exact: true }).click();
  await page.waitForURL((url) =>
    url.hash.startsWith(`#/D02?project=${source.project_id}&`),
  );
  await page
    .getByRole("heading", { name: "配置与依赖", exact: true })
    .waitFor({ timeout: 8000 });
  await page.getByRole("heading", { name: "推理与运行策略" }).waitFor();
  const columns = () =>
    page
      .locator(".dev4-two")
      .evaluate(
        (element) =>
          element.ownerDocument.defaultView
            .getComputedStyle(element)
            .gridTemplateColumns.split(" ").length,
      );
  assert.equal(await columns(), 2);
  await page.setViewportSize({ width: 420, height: 720 });
  assert.equal(await columns(), 1);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const model = `${source.dependency_id}@${source.dependency_version}`;
  await page.getByLabel("主模型", { exact: true }).selectOption(model);
  await page.getByLabel("备用模型", { exact: true }).selectOption(model);
  const fields = [
    ["温度", "0.4"],
    ["最大输出 Tokens", "768"],
    ["整体超时（秒）", "45"],
    ["单次预算（元）", "2.50"],
  ];
  for (const [label, value] of fields) await page.getByLabel(label).fill(value);
  const path = `/api/v1/applications/${source.application_id}`;
  const saving = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path &&
      response.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: "保存项目草稿" }).click();
  const saved = await saving;
  assert.equal(saved.status(), 200, await saved.text());
  assert.equal(saved.request().headers()["if-match"], '"1"');
  const receipt = await saved.json();
  assert.equal(receipt.revision, "2");
  assert.equal(receipt.release_pointer, null);
  assert.deepEqual(receipt.definition.inference_policy, {
    primary_model: {
      resource_id: source.dependency_id,
      version: source.dependency_version,
    },
    standby_model: {
      resource_id: source.dependency_id,
      version: source.dependency_version,
    },
    temperature: 0.4,
    max_output_tokens: 768,
    timeout_seconds: 45,
    max_cost_cny: "2.50",
  });
  assert.match(receipt.configuration_checksum, /^[a-f0-9]{64}$/);
  await page.getByText("已保存应用草稿 r2").waitFor();
  await page.reload();
  await page.getByRole("heading", { name: "推理与运行策略" }).waitFor();
  assert.equal(
    await page.getByLabel("主模型", { exact: true }).inputValue(),
    model,
  );
  assert.equal(
    await page.getByLabel("备用模型", { exact: true }).inputValue(),
    model,
  );
  for (const [label, value] of fields)
    assert.equal(await page.getByLabel(label).inputValue(), value);
  const prior = await context.request.get(`${origin}${path}?revision=1`);
  assert.equal(prior.status(), 200);
  const earlier = await prior.json();
  assert.equal(earlier.definition.inference_policy ?? null, null);
  assert.notEqual(
    earlier.configuration_checksum,
    receipt.configuration_checksum,
  );

  const csrf = (await context.cookies()).find(
    ({ name }) => name === "senly_csrf",
  ).value;
  const update = (revision, definition) =>
    context.request.patch(`${origin}${path}`, {
      data: { definition },
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf,
        "If-Match": `"${revision}"`,
        "Idempotency-Key": randomUUID(),
      },
    });
  const stale = await update("1", receipt.definition);
  assert.equal(stale.status(), 409, await stale.text());
  const policy = receipt.definition.inference_policy;
  const disagree = { ...policy.primary_model, version: "999" };
  const notPinned = await update("2", {
    ...receipt.definition,
    inference_policy: { ...policy, primary_model: disagree },
  });
  assert.equal(notPinned.status(), 422, await notPinned.text());
  assert.equal((await notPinned.json()).code, "CATALOG_MODEL_NOT_PINNED");
  const missing = await update("2", {
    ...receipt.definition,
    dependency_versions: [disagree],
    inference_policy: {
      ...policy,
      primary_model: disagree,
      standby_model: disagree,
    },
  });
  assert.equal(missing.status(), 422, await missing.text());
  assert.equal((await missing.json()).code, "CATALOG_MODEL_VERSION_UNKNOWN");
  const unsupported = { ...policy.primary_model, resource_id: randomUUID() };
  const forbidden = await update("2", {
    ...receipt.definition,
    dependency_versions: [unsupported],
    inference_policy: {
      ...policy,
      primary_model: unsupported,
      standby_model: unsupported,
    },
  });
  assert.equal(forbidden.status(), 403, await forbidden.text());
  const overBudget = await update("2", {
    ...receipt.definition,
    inference_policy: { ...policy, max_cost_cny: "100.01" },
  });
  assert.equal(overBudget.status(), 422, await overBudget.text());
  const current = await context.request.get(`${origin}${path}`);
  assert.equal(current.status(), 200, await current.text());
  assert.deepEqual(await current.json(), receipt);
  await page.getByRole("link", { name: "返回", exact: true }).click();
  await page.waitForURL(directory);
  await row.getByRole("link", { name: "进入项目", exact: true }).waitFor();
});
