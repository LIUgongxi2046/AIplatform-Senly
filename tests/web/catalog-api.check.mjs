import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 当前会话通过正式入口创建项目草稿并回读原回执", async (t) => {
  const { configuration, dataset } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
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
  const session = await context.request.get(`${origin}/api/v1/session`);
  assert.equal(session.status(), 200);
  const { current_scope: scope } = await session.json();
  assert.equal(scope.purpose, dataset.purpose);
  const csrf = (await context.cookies(origin)).find(
    (item) => item.name === "senly_csrf",
  );
  assert.ok(csrf);
  const data = {
    name: "SIMULATED 开发工作台项目",
    owner_id: dataset.principal_id,
    definition: {
      business_domain_ref: null,
      purpose: scope.purpose,
      scope_ref: scope.scope_id,
      processing_region: "SIMULATED-ENV01",
      budget_scope_id: randomUUID(),
      service_objective_ref: randomUUID(),
      onboarding_ref: null,
    },
  };
  const headers = { Origin: origin, "Idempotency-Key": randomUUID() };
  const entry = `${origin}/api/v1/projects`;
  const protectedWrite = await context.request.post(entry, { headers, data });
  assert.equal(protectedWrite.status(), 403);
  const request = { headers: { ...headers, "X-CSRF-Token": csrf.value }, data };
  const created = await context.request.post(entry, request);
  assert.equal(created.status(), 201, await created.text());
  const project = await created.json();
  assert.equal(project.status, "Draft");
  assert.equal(project.name, data.name);
  assert.equal(project.organization_id, scope.organization_id);
  assert.equal(created.headers().etag, '"1"');
  const replay = await context.request.post(entry, request);
  assert.equal(replay.status(), 201);
  assert.deepEqual(await replay.json(), project);
  const unpublished = await context.request.get(`${entry}?status=Published`);
  assert.equal(unpublished.status(), 200);
  assert.deepEqual((await unpublished.json()).items, []);
  const denied = await context.request.get(`${entry}/${project.project_id}`);
  assert.equal(denied.status(), 403);
});
