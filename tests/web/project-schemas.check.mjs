import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 D02 按应用修订读取输入与输出字段", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const seeded = await globalThis.fetch(backend + "/__simulation/control", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Simulation-Control": fixture.control_secret,
    },
    body: JSON.stringify({ operation: "prepare_project_schemas" }),
  });
  assert.equal(seeded.status, 200, seeded.ok ? undefined : await seeded.text());
  const source = await seeded.json();
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  await page.goto(origin + "/#/L02", { waitUntil: "domcontentloaded" });
  for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(name);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  await page.getByLabel("工作台", { exact: true }).selectOption("developer");
  const projectPath = origin + "/#/D02?project=" + source.project_id;
  await page.goto(projectPath + "&application=" + source.application_id);
  const input = page.getByRole("region", { name: "输入 Schema", exact: true });
  const output = page.getByRole("region", { name: "输出 Schema", exact: true });
  await input
    .getByText("store_code", { exact: true })
    .waitFor({ timeout: 8000 });
  await input.getByText("string · 必填", { exact: true }).waitFor();
  await input.getByText("统计门店的登记编号", { exact: true }).waitFor();
  await output.getByText("total", { exact: true }).waitFor();
  await output.getByText("number · 必填", { exact: true }).waitFor();
  await output.getByText("issues", { exact: true }).waitFor();
  await input.getByText("查看完整 Schema", { exact: true }).click();
  const fullSchema = input.locator("pre");
  await fullSchema.waitFor();
  assert.match(await fullSchema.textContent(), /"enum":/);
  await page.setViewportSize({ width: 420, height: 720 });
  assert.ok(
    await fullSchema.evaluate(
      (element) => element.scrollWidth <= element.clientWidth,
    ),
  );
  await output.getByText("total", { exact: true }).waitFor();
  await page.setViewportSize({ width: 1440, height: 1000 });

  const requests = [];
  page.on("request", (request) =>
    requests.push(new URL(request.url()).pathname),
  );
  await page
    .getByLabel("当前应用", { exact: true })
    .selectOption(source.restricted_application_id);
  await output.getByText("当前范围没有 Schema 读取权限").waitFor();
  await input.getByText("store_code", { exact: true }).waitFor();
  assert.ok(!requests.includes("/api/v1/asset-contents/" + source.private_ref));
  assert.equal(
    await output.getByText("restricted_result", { exact: true }).count(),
    0,
  );
  await page
    .getByLabel("当前应用", { exact: true })
    .selectOption(source.application_id);
  await output.getByText("total", { exact: true }).waitFor();

  const csrf = (await context.cookies()).find(
    ({ name }) => name === "senly_csrf",
  ).value;
  const headers = () => ({
    Origin: origin,
    "X-CSRF-Token": csrf,
    "Idempotency-Key": randomUUID(),
  });
  const path = origin + "/api/v1/applications/" + source.application_id;
  const original = await context.request.get(path);
  assert.equal(original.status(), 200, await original.text());
  const draft = await original.json();
  assert.equal(draft.revision, "2");
  const update = (definition) =>
    context.request.patch(path, {
      data: { definition },
      headers: { ...headers(), "If-Match": '"2"' },
    });
  const denied = await update({
    ...draft.definition,
    output_schema_ref: source.private_ref,
  });
  assert.equal(denied.status(), 403, await denied.text());
  const wrongKind = await update({
    ...draft.definition,
    output_schema_ref: source.other_ref,
  });
  assert.equal(wrongKind.status(), 422, await wrongKind.text());
  assert.equal((await wrongKind.json()).code, "CATALOG_SCHEMA_UNAVAILABLE");
  const written = await update({
    ...draft.definition,
    input_schema_ref: source.changed_input_ref,
  });
  assert.equal(written.status(), 200, await written.text());
  assert.equal((await written.json()).revision, "3");
  await page.reload();
  await input.getByText("business_date", { exact: true }).waitFor();
  await output.getByText("total", { exact: true }).waitFor();
  assert.equal(await input.getByText("store_code", { exact: true }).count(), 0);
  const previous = await context.request.get(path + "?revision=2");
  assert.equal(previous.status(), 200, await previous.text());
  assert.equal(
    (await previous.json()).definition.input_schema_ref,
    source.input_ref,
  );
  const previousContent = await context.request.get(
    origin + "/api/v1/asset-contents/" + source.input_ref,
  );
  assert.equal(previousContent.status(), 200, await previousContent.text());
  assert.equal(
    (await previousContent.json()).content.schema.properties.store_code.type,
    "string",
  );
  const malformed = await context.request.post(
    origin + "/api/v1/asset-contents",
    {
      headers: headers(),
      data: {
        kind: "APPLICATION_SCHEMA",
        schema_version: "1.0.0",
        content: { schema: { type: "inexistent" } },
      },
    },
  );
  assert.equal(malformed.status(), 422, await malformed.text());
  assert.equal((await malformed.json()).code, "APPLICATION_SCHEMA_INVALID");
});
