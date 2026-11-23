import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 D02 固定来源版本并验证依赖保存", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const seed = await globalThis.fetch(backend + "/__simulation/control", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Simulation-Control": fixture.control_secret,
    },
    body: JSON.stringify({ operation: "prepare_project_dependencies" }),
  });
  assert.equal(seed.status, 200, seed.ok ? undefined : await seed.text());
  const source = await seed.json();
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
  await page.goto(origin + "/#/D02?project=" + source.project_id);
  await page.getByRole("heading", { name: "推理与运行策略" }).waitFor();
  await page
    .getByRole("button", { name: "绑定依赖", exact: true })
    .click({ timeout: 8000 });
  const dialog = page.getByRole("dialog", { name: "绑定项目依赖" });
  await dialog.getByLabel("Skill 固定版本").selectOption(source.skill_id);
  await dialog.getByLabel("知识资产名称").selectOption(source.doc_id);
  assert.equal(
    await dialog.getByLabel("知识版本").inputValue(),
    source.doc_version,
  );
  await dialog.getByLabel("只读工具凭证引用").selectOption(source.tool_id);
  const path = "/api/v1/applications/" + source.application_id;
  const patched = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path &&
      response.request().method() === "PATCH",
  );
  await dialog.getByRole("button", { name: "保存依赖草稿" }).click();
  const response = await patched;
  assert.equal(response.status(), 200, await response.text());
  const current = await response.json();
  const bindings = {
    skill: { resource_id: source.skill_id, version: source.skill_version },
    knowledge: { resource_id: source.doc_id, version: source.doc_version },
    read_tool: { resource_id: source.tool_id, version: source.tool_version },
    tool_credential_ref: source.credential_ref,
  };
  assert.equal(current.revision, "2");
  assert.deepEqual(current.definition.dependency_bindings, bindings);
  assert.deepEqual(current.definition.dependency_versions, [
    { resource_id: source.dependency_id, version: source.dependency_version },
    bindings.skill,
    bindings.knowledge,
    bindings.read_tool,
  ]);
  await page.getByText("已保存应用草稿 r2").waitFor();
  await page.reload();
  const table = page.getByRole("table", { name: "固定依赖清单" });
  for (const name of [
    "SIMULATED 日报核查 Skill",
    "SIMULATED 日报核查规范",
    "SIMULATED 日报读取工具",
  ]) {
    await table.getByRole("cell", { name: new RegExp(name) }).waitFor();
  }
  await table.getByRole("button", { name: "查看工具" }).click();
  const tool = page.getByRole("dialog", { name: "SIMULATED 日报读取工具" });
  await tool.getByText(source.credential_ref, { exact: true }).waitFor();
  await tool.getByRole("button", { name: "关闭窗口" }).click();
  const csrf = (await context.cookies()).find(
    ({ name }) => name === "senly_csrf",
  ).value;
  const command = () => ({
    Origin: origin,
    "X-CSRF-Token": csrf,
    "Idempotency-Key": randomUUID(),
  });
  const skillPath = "/api/v1/skills/" + source.skill_id;
  const newestSkill = await context.request.patch(origin + skillPath, {
    headers: command(),
    data: { name: "SIMULATED 日报核查 Skill 新版本" },
  });
  assert.equal(newestSkill.status(), 200, await newestSkill.text());
  assert.equal((await newestSkill.json()).revision, "2");
  await page.reload();
  const skillPackage = page.waitForResponse((result) => {
    const url = new URL(result.url());
    return (
      url.pathname === skillPath + "/package" &&
      url.searchParams.get("revision") === source.skill_version
    );
  });
  await table.getByRole("link", { name: "查看技能" }).click();
  const fixedSkill = await skillPackage;
  assert.equal(fixedSkill.status(), 200, await fixedSkill.text());
  const fixedPackage = await fixedSkill.json();
  assert.equal(fixedPackage.version, source.skill_version);
  assert.equal(fixedPackage.name, "SIMULATED 日报核查 Skill");
  await page.goBack();
  await table.getByRole("link", { name: "查看企业正文" }).waitFor();
  const documentRead = page.waitForResponse(
    (result) =>
      new URL(result.url()).pathname ===
      "/api/v1/knowledge/documents/" +
        source.doc_id +
        "/versions/" +
        source.doc_version,
  );
  await table.getByRole("link", { name: "查看企业正文" }).click();
  const fixedDocument = await documentRead;
  assert.equal(fixedDocument.status(), 200, await fixedDocument.text());
  assert.equal((await fixedDocument.json()).doc_version, source.doc_version);
  await page.goBack();
  const recalled = await context.request.get(origin + path + "?revision=1");
  assert.equal(recalled.status(), 200);
  assert.equal(
    (await recalled.json()).definition.dependency_bindings ?? null,
    null,
  );
  const patch = (definition) =>
    context.request.patch(origin + path, {
      headers: { ...command(), "If-Match": '"2"' },
      data: { definition },
    });
  const rejected = await patch({
    ...current.definition,
    dependency_bindings: {
      ...bindings,
      tool_credential_ref: "SIMULATED-OTHER",
    },
  });
  assert.equal(rejected.status(), 422, await rejected.text());
  assert.equal(
    (await rejected.json()).code,
    "CATALOG_TOOL_BINDING_UNAVAILABLE",
  );
  const unpinned = await patch({
    ...current.definition,
    dependency_bindings: {
      ...bindings,
      skill: { ...bindings.skill, version: "2" },
    },
  });
  assert.equal(unpinned.status(), 422, await unpinned.text());
  assert.equal((await unpinned.json()).code, "CATALOG_DEPENDENCY_NOT_PINNED");
  const preserved = await context.request.get(origin + path);
  assert.deepEqual(await preserved.json(), current);
});
