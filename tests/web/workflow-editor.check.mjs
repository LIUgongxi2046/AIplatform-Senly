import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 F02 保存节点配置和连接后从应用修订回读", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const prepared = await globalThis.fetch(
    configuration.backend_origin + "/__simulation/control",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Simulation-Control": fixture.control_secret,
      },
      body: JSON.stringify({ operation: "prepare_project_directory" }),
    },
  );
  assert.equal(
    prepared.status,
    200,
    prepared.ok ? undefined : await prepared.text(),
  );
  const source = await prepared.json();
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  page.on("pageerror", (error) => t.diagnostic(error.message));
  page.on("response", (response) => {
    const pathname = new URL(response.url()).pathname;
    if (pathname.startsWith("/api/v1/") && response.status() >= 400) {
      t.diagnostic(`${response.status()} ${pathname}`);
    }
  });
  await page.goto(origin + "/#/L02", { waitUntil: "domcontentloaded" });
  for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const control = page.getByLabel(name);
    const option = control.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await control.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  await page.getByLabel("工作台", { exact: true }).selectOption("developer");
  await page.goto(
    origin +
      "/#/D02?" +
      new URLSearchParams({
        project: source.project_id,
        application: source.application_id,
      }),
  );
  await page.waitForURL(/#\/D02\?/);
  await page
    .getByRole("heading", { name: "配置与依赖", exact: true })
    .waitFor();
  await page.getByRole("link", { name: "打开编排", exact: true }).click();
  const mode = page.getByLabel("应用编排类型");
  await mode.selectOption("Chatflow");
  const library = page.getByRole("complementary", { name: "节点库" });
  await library.getByRole("button", { name: /用户输入/ }).click();
  const canvas = page.locator("#workflow-canvas");
  await canvas.getByText("用户输入", { exact: true }).waitFor();
  await page.getByRole("button", { name: "撤销", exact: true }).click();
  await canvas
    .getByText("用户输入", { exact: true })
    .waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "重做", exact: true }).click();
  await canvas.getByText("用户输入", { exact: true }).waitFor();
  await library.getByRole("button", { name: /流程输出/ }).click();
  const inspector = page.getByRole("complementary", { name: "节点配置" });
  await inspector.getByLabel("节点名称").fill("交付经营日报");
  const outputBinding = " report={{start.report}} ";
  await inspector.getByLabel("输出变量", { exact: true }).fill(outputBinding);
  await inspector.getByRole("button", { name: "应用配置" }).click();
  await canvas.getByText("交付经营日报", { exact: true }).waitFor();
  const minimap = page.getByRole("group", { name: "画布缩略图" });
  await library.getByRole("button", { name: /代码执行/ }).click();
  const code = "function main(input) {\n  return input;\n}\n";
  await inspector.getByLabel("代码与提示词编辑").fill(code);
  await inspector.getByRole("button", { name: "应用配置" }).click();
  await inspector
    .getByLabel("目标节点")
    .selectOption({ label: "交付经营日报" });
  await inspector.getByRole("button", { name: "添加连接" }).click();
  await minimap.getByRole("button", { name: "用户输入" }).click();
  await inspector.getByLabel("目标节点").selectOption({ label: "代码执行" });
  await inspector.getByRole("button", { name: "添加连接" }).click();
  await inspector.getByText("完成 → 代码执行").waitFor();
  await page.getByRole("button", { name: "注释", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "添加画布注释" });
  await dialog.getByLabel("注释", { exact: true }).fill("由运营岗位接收");
  await dialog.getByRole("button", { name: "保存注释" }).click();
  const path = "/api/v1/applications/" + source.application_id + "/workflow";
  const writing = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path &&
      response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const saved = await writing;
  assert.equal(saved.status(), 200, await saved.text());
  const body = await saved.json();
  assert.equal(body.asset_revision, "1");
  assert.equal(body.mode, "Chatflow");
  assert.equal(body.workflow.nodes.length, 3);
  assert.equal(body.workflow.edges.length, 2);
  const codeNode = body.workflow.nodes.find(({ kind }) => kind === "code");
  assert.equal(codeNode.configuration.代码, code);
  assert.deepEqual(body.workflow.notes, ["由运营岗位接收"]);
  const output = body.workflow.nodes.find(({ kind }) => kind === "end");
  assert.equal(output.configuration.输出变量, outputBinding);
  await page.reload();
  await canvas.getByText("交付经营日报", { exact: true }).waitFor();
  assert.equal(await mode.inputValue(), "Chatflow");
  await minimap.getByRole("button", { name: "用户输入" }).click();
  await inspector.getByText("完成 → 代码执行").waitFor();
  await minimap.getByRole("button", { name: "代码执行", exact: true }).click();
  await inspector.getByText("完成 → 交付经营日报").waitFor();
  const restoredCode = inspector.getByLabel("代码与提示词编辑");
  await restoredCode.getByText("return input;", { exact: true }).waitFor();
  await page.locator("#wf-notes").getByText("由运营岗位接收").waitFor();
  const layout = page.locator(".workflow-workspace");
  const columns = () =>
    layout.evaluate(
      (element) =>
        getComputedStyle(element).gridTemplateColumns.split(" ").length,
    );
  assert.equal(await columns(), 3);
  await page.setViewportSize({ width: 420, height: 720 });
  assert.equal(await columns(), 1);
  const persisted = await context.request.get(origin + path);
  assert.equal(persisted.status(), 200);
  assert.deepEqual(await persisted.json(), body);
  await mode.selectOption("Workflow");
  const secondWrite = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path &&
      response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const secondSave = await secondWrite;
  assert.equal(secondSave.status(), 200, await secondSave.text());
  const second = await secondSave.json();
  assert.equal(second.mode, "Workflow");
  assert.equal(second.asset_revision, "2");
  assert.deepEqual(second.workflow, body.workflow);
  const historical = await context.request.get(origin + path, {
    params: { revision: body.application_revision },
  });
  assert.equal(historical.status(), 200);
  assert.deepEqual(await historical.json(), body);
});
