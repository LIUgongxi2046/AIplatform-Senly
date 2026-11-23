import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR07与FR14正常页面读取当前PostgreSQL目录", async (t) => {
  const { configuration, configuration_sha256, dataset } =
    await loadRuntimeConfig();
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const modelFixture = JSON.parse(
    await readFile(`${configuration.output}/model-fixture.json`, "utf8"),
  );
  const control = async (operation) => {
    const response = await fetch(
      `${configuration.backend_origin}/__simulation/control`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Simulation-Control": fixture.control_secret,
        },
        body: JSON.stringify({ operation }),
      },
    );
    assert.equal(response.status, 200);
    return response.json();
  };
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  t.after(() => context.close());
  await context.addCookies(fixture.cookies);
  const config = await context.request.get(
    `${configuration.web_origin}/__simulated-c05-config`,
  );
  assert.deepEqual(await config.json(), {
    environment: "SIMULATED",
    configuration_sha256,
  });
  const sessionResponse = await context.request.get(
    `${configuration.web_origin}/api/v1/session`,
  );
  assert.equal(sessionResponse.status(), 200);
  const session = await sessionResponse.json();
  const member = session.memberships.find(
    (item) =>
      item.organization_id === dataset.organization_id &&
      item.membership_id &&
      item.position_id,
  );
  const grant = session.capabilities.find(
    (item) =>
      item.environment_id === dataset.environment_id &&
      item.organization_id === dataset.organization_id &&
      item.action === "identity_mapping.read",
  );
  assert.ok(member && grant);
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${configuration.web_origin}/#L02`);
  await page.getByLabel("授权组织").selectOption(dataset.organization_id);
  await page.getByLabel("当前环境").selectOption(dataset.environment_id);
  await page.getByLabel("当前任职").selectOption(member.membership_id);
  await page.getByLabel("访问用途").selectOption(grant.purpose);
  const selected = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/session/scope" &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "进入工作空间" }).click();
  assert.equal((await selected).status(), 200);
  await page.waitForURL("**/#/W01");
  const identityResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/identity-mappings",
  );
  await page.goto(`${configuration.web_origin}/#G02`);
  const identity = await identityResponse;
  assert.equal(identity.status(), 200);
  const identityPage = await identity.json();
  await page.getByRole("table", { name: "员工身份映射" }).waitFor();
  assert.equal(
    await page
      .getByRole("table", { name: "员工身份映射" })
      .locator("tbody tr")
      .count(),
    identityPage.items.length,
  );
  const modelResponse = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/v1/models",
  );
  await page.goto(`${configuration.web_origin}/#M01`);
  const models = await modelResponse;
  assert.equal(models.status(), 200);
  const modelPage = await models.json();
  await page.getByRole("region", { name: "模型服务" }).waitFor();
  const model = modelPage.items.find(
    (item) => item.model_id === modelFixture.model_id,
  );
  assert.ok(model);
  assert.equal(model.status, "Draft");
  const row = page.getByRole("row").filter({ hasText: model.name });
  await row.getByText("草稿").waitFor();
  const detailResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/api/v1/models/${model.model_id}`,
  );
  await row.getByRole("link", { name: "查看详情" }).click();
  const detail = await detailResponse;
  assert.equal(detail.status(), 200);
  const detailBody = await detail.json();
  assert.equal(detailBody.model_id, model.model_id);
  assert.equal(detailBody.verification_state, "NOT_RUN");
  assert.equal(detailBody.active_configuration, null);
  await page.getByRole("heading", { name: model.name }).waitFor();
  await page.getByText("尚未启用").waitFor();
  try {
    const secondary = await control("switch_secondary");
    assert.equal(secondary.principal_id, dataset.secondary_principal_id);
    const changedFixture = JSON.parse(
      await readFile(configuration.session_path, "utf8"),
    );
    await context.clearCookies();
    await context.addCookies(changedFixture.cookies);
    await page
      .locator(".topbar")
      .getByText("模拟第二员工", { exact: true })
      .waitFor({ timeout: 15000 });
    await page
      .getByRole("heading", { name: model.name })
      .waitFor({ state: "hidden" });
    const denied = await context.request.get(
      `${configuration.web_origin}/api/v1/models/${model.model_id}`,
    );
    assert.equal(denied.status(), 403);
  } finally {
    await control("switch_primary");
  }
  const primaryFixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  await context.clearCookies();
  await context.addCookies(primaryFixture.cookies);
  await page.goto(`${configuration.web_origin}/#L02`);
  await page.reload();
  await page.getByLabel("授权组织").selectOption(dataset.organization_id);
  await page.getByLabel("当前环境").selectOption(dataset.environment_id);
  await page.getByLabel("当前任职").selectOption(member.membership_id);
  await page.getByLabel("访问用途").selectOption(grant.purpose);
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL("**/#/W01");
  await page.goto(`${configuration.web_origin}/#M04?model=${model.model_id}`);
  await page.getByRole("heading", { name: model.name }).waitFor();
  try {
    await control("revoke");
    await page
      .getByRole("heading", { name: model.name })
      .waitFor({ state: "hidden", timeout: 15000 });
    const revoked = await context.request.get(
      `${configuration.web_origin}/api/v1/models/${model.model_id}`,
    );
    assert.equal(revoked.status(), 403);
  } finally {
    await control("restore");
    await control("switch_primary");
  }
  assert.deepEqual(errors, []);
  console.log(
    JSON.stringify({
      environment: "SIMULATED",
      configuration_sha256,
      identity_count: identityPage.items.length,
      model_count: modelPage.items.length,
      model_id: model.model_id,
      model_state: model.status,
      verification_state: detailBody.verification_state,
      principal_switch: "PASS",
      revoked_access: "PASS",
      page_errors: errors.length,
    }),
  );
});
