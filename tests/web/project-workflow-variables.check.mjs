/* global document */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import process from "node:process";
import test from "node:test";
import { URL, URLSearchParams } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("F09、D03 与 F11 工作流联调", { timeout: 120_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const { project_id, application_id } = JSON.parse(
    process.env.SENLY_F09_SCOPE,
  );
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
  const path = `/api/v1/applications/${application_id}`;
  const variablePage = `${origin}/#/F09?project=${project_id}&application=${application_id}`;
  await page.goto(variablePage);
  await page
    .getByRole("heading", { name: "变量与作用域", exact: true })
    .waitFor();
  await page
    .getByRole("heading", { name: "作用域规则", exact: true })
    .waitFor();
  const table = page.getByRole("table", { name: "变量记录" });
  const systemRow = table.getByRole("row").filter({ hasText: "sys.user_id" });
  await systemRow.getByText("只读", { exact: true }).waitFor();
  assert.equal(await systemRow.getByRole("button").count(), 0);
  for (const name of [
    "run_id",
    "organization_id",
    "application_id",
    "session_id",
  ]) {
    const row = table.getByRole("row").filter({ hasText: `sys.${name}` });
    await row.getByText("运行时取值", { exact: true }).waitFor();
    assert.equal(await row.getByRole("button").count(), 0);
  }
  await table
    .getByText("引用 SIMULATED-CREDENTIAL-REF", { exact: true })
    .waitFor();
  const inputRow = table.getByRole("row").filter({ hasText: "store_code" });
  await inputRow.getByText("门店甲", { exact: true }).waitFor();
  await inputRow.getByRole("button", { name: "编辑", exact: true }).click();
  await page.waitForFunction(
    () =>
      document.querySelector("#platform-variable-form input[name=name]")
        ?.value === "store_code",
  );
  const initial = page.getByLabel("默认值", { exact: true });
  assert.equal(await initial.inputValue(), "门店甲");
  await initial.fill("门店乙");
  async function saveWith(button) {
    const updating = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === `${path}/workflow` &&
        response.request().method() === "PUT",
    );
    await button.click();
    const saved = await updating;
    assert.equal(saved.status(), 200, await saved.text());
    return saved.json();
  }
  const saveButton = page.getByRole("button", {
    name: "保存变量",
    exact: true,
  });
  const saved = await saveWith(saveButton);
  const defaultValue = inputRow.getByText("门店乙", { exact: true });
  await defaultValue.waitFor();
  await page.reload();
  await defaultValue.waitFor();
  await page.getByRole("link", { name: "调试", exact: true }).click();
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page.getByLabel("输入 JSON", { exact: true }).fill("{}");
  const running = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `${path}/debug-runs` &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const executed = await running;
  assert.equal(executed.status(), 201, await executed.text());
  const result = await executed.json();
  assert.equal(result.execution_state, "Succeeded");
  assert.equal(result.report.application_revision, saved.application_revision);
  assert.equal(result.report.workflow.output.store, "门店乙");
  assert.equal(result.report.workflow.output.total, 0);

  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
      result.run_id,
  );
  await page.goto(variablePage);
  await page
    .getByRole("heading", { name: "变量与作用域", exact: true })
    .waitFor();
  await page.getByLabel("变量名称", { exact: true }).fill("debug.label");
  await page.getByLabel("用途", { exact: true }).fill("核对变量增删");
  await initial.fill("变量新增检查");
  await saveWith(saveButton);
  const customRow = table.getByRole("row").filter({ hasText: "debug.label" });
  await customRow.getByText("变量新增检查", { exact: true }).waitFor();
  await customRow.getByRole("button", { name: "移除", exact: true }).click();
  const confirmation = page.getByRole("dialog", { name: "移除变量" });
  await saveWith(confirmation.getByRole("button", { name: "确认移除" }));
  await customRow.waitFor({ state: "detached" });
  await page.reload();
  await defaultValue.waitFor();
  assert.equal(await customRow.count(), 0);

  await page.getByRole("link", { name: "导出应用包", exact: true }).click();
  await page.getByRole("heading", { name: "流程模板与 DSL" }).waitFor();
  const yaml = page.getByRole("textbox", { name: "应用包 YAML" });
  await yaml.waitFor();
  const download = page.waitForEvent("download");
  const authorizedExport = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === `${path}/workflow-package` &&
      url.searchParams.has("revision")
    );
  });
  await page.getByRole("button", { name: "导出 DSL", exact: true }).click();
  assert.equal((await authorizedExport).status(), 200);
  const downloadedPath = await (await download).path();
  const yamlText = await readFile(downloadedPath, "utf8");
  assert.match(yamlText, /kind: senly-workflow/);
  assert.match(yamlText, /credential_ref: UNBOUND/);
  assert.doesNotMatch(yamlText, /SIMULATED-CREDENTIAL-REF/);
  const importButton = page.getByRole("button", {
    name: "导入 DSL",
    exact: true,
  });
  await importButton.click();
  const preview = page.getByRole("dialog", { name: "检查流程应用包" });
  await preview.getByLabel("凭证映射 · credential", { exact: true }).waitFor();
  await preview.getByRole("button", { name: "关闭窗口" }).click();
  await yaml.fill("kind: [");
  await importButton.click();
  await page.getByText("YAML 读取失败，请检查格式", { exact: true }).waitFor();
  await page.getByRole("button", { name: /库存审批流程/ }).click();
  await preview.getByText(/库存审批流程 · 5 个节点/).waitFor();
  await preview.getByRole("checkbox").check();
  const replacing = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `${path}/workflow-package` &&
      response.request().method() === "PUT",
  );
  await preview.getByRole("button", { name: "确认导入", exact: true }).click();
  const replaced = await replacing;
  assert.equal(replaced.status(), 200, await replaced.text());
  const draft = await replaced.json();
  assert.equal(draft.workflow.nodes.length, 5);
  assert.deepEqual(
    draft.workflow.edges
      .filter((edge) => edge.source_id === "tpl-2")
      .map((edge) => edge.condition),
    ["IF", "ELSE"],
  );
  await page.waitForURL((url) => url.hash.startsWith("#/F02?"));
  const reread = await page.request.get(`${origin}${path}/workflow`);
  assert.deepEqual(await reread.json(), draft);
});
