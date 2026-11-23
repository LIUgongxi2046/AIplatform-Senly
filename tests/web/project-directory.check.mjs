import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL, URLSearchParams } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 D01 读取真实目录、恢复筛选并从同一模板创建草稿", async (t) => {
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
  await page.goto(`${origin}/#/D01?sort=name`);
  await page.getByRole("heading", { name: "开发项目", exact: true }).waitFor();
  const directory = page.getByRole("region", { name: "项目目录", exact: true });
  const grid = directory.locator(".dev8-project-grid");
  const cards = grid.locator(".dev4-project-card");
  const pageText = (number) =>
    directory.getByText(`共 13 个项目 · 当前第 ${number} / 2 页`);
  await pageText(1).waitFor();
  assert.equal(await cards.count(), 12);
  assert.equal(
    await cards.first().locator(".dev4-project-name").textContent(),
    "SIMULATED 开发目录 01",
  );
  const columns = () =>
    grid.evaluate(
      (element) =>
        element.ownerDocument.defaultView
          .getComputedStyle(element)
          .gridTemplateColumns.split(" ").length,
    );
  assert.equal(await columns(), 3);
  await page.setViewportSize({ width: 420, height: 720 });
  assert.equal(await columns(), 1);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await directory.getByRole("link", { name: "下一页" }).click();
  await pageText(2).waitFor();
  await cards.getByText("SIMULATED 开发目录 13", { exact: true }).waitFor();
  assert.equal(await cards.count(), 1);
  await page.reload();
  await pageText(2).waitFor();
  await directory.getByRole("link", { name: "列表", exact: true }).click();
  const table = directory.getByRole("table", { name: "开发项目列表" });
  await table.getByText("SIMULATED 开发目录 01", { exact: true }).waitFor();
  await directory.getByLabel("搜索项目").fill("目录 01");
  await directory.getByLabel("业务分类").selectOption("经营分析");
  await directory.getByLabel("项目类型").selectOption("Workflow");
  await directory.getByLabel("当前阶段").selectOption("DEVELOPING");
  await directory.getByRole("button", { name: "查询", exact: true }).click();
  await directory.getByText("共 1 个项目 · 当前第 1 / 1 页").waitFor();
  const filtered = page.url();
  await table.getByRole("link", { name: "进入项目", exact: true }).click();
  await page.waitForURL(`**/#/D02?project=${source.project_id}*`);
  assert.equal(
    new URLSearchParams(page.url().split("?")[1]).get("return"),
    `#D01${new URL(filtered).hash.slice("#/D01".length)}`,
  );
  await page.goBack();
  await directory.getByText("共 1 个项目 · 当前第 1 / 1 页").waitFor();
  assert.equal(page.url(), filtered);
  await page.getByRole("button", { name: /固定版本依赖/ }).click();
  const dependencies = page.getByRole("dialog", { name: "固定版本依赖" });
  await dependencies.getByText(source.dependency_id, { exact: true }).waitFor();
  await dependencies
    .getByText(source.dependency_version, { exact: true })
    .waitFor();
  await dependencies.getByRole("button", { name: "关闭窗口" }).click();
  await page.getByRole("button", { name: "创建项目", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "创建开发项目" });
  assert.equal(
    await dialog.getByLabel("起始模板").inputValue(),
    source.application_id,
  );
  assert.equal(await dialog.getByLabel("项目类型").inputValue(), "Workflow");
  await dialog.getByLabel("项目名称").fill("SIMULATED 目录新草稿");
  await dialog.getByLabel("项目目标").fill("新项目独立配置经营日报");
  const writing = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/projects" &&
      response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "创建项目", exact: true }).click();
  const written = await writing;
  assert.equal(written.status(), 201, await written.text());
  assert.equal(
    written.request().postDataJSON().template.application_id,
    source.application_id,
  );
  const receipt = await written.json();
  assert.equal(receipt.status, "Draft");
  assert.equal(receipt.definition.description, "新项目独立配置经营日报");
  await page.getByText(/已创建项目草稿「SIMULATED 目录新草稿」/).waitFor();
});
