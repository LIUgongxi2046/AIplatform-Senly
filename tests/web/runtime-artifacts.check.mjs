import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL, URLSearchParams } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR12 D11 刷新保留所选产物并隔离原运行", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  context.setDefaultTimeout(15000);
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const create = async () => {
    const response = await fetch(
      `${configuration.backend_origin}/__simulation/control`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Simulation-Control": fixture.control_secret,
        },
        body: JSON.stringify({ operation: "new_run" }),
        signal: AbortSignal.timeout(30000),
      },
    );
    assert.equal(response.status, 200);
    return (await response.json()).run_id;
  };
  const originalRun = await create();
  const nextRun = await create();
  await page.goto(`${origin}/api/v1/auth/login`, {
    waitUntil: "domcontentloaded",
  });
  await page.goto(`${origin}/#/L02`);
  for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(name);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  t.diagnostic("已登录并选择当前工作范围");

  const readArtifact = async (runId) => {
    const response = await context.request.get(
      `${origin}/api/v1/runs/${runId}/artifacts`,
    );
    assert.equal(response.status(), 200);
    const item = (await response.json()).items.find(
      ({ resource_type }) => resource_type === "message_content",
    );
    assert.ok(item);
    const result = await context.request.get(
      `${origin}/api/v1/results/${item.result_ref}`,
    );
    assert.equal(result.status(), 200);
    return { item, content: (await result.json()).content };
  };
  const original = await readArtifact(originalRun);
  const next = await readArtifact(nextRun);
  assert.notEqual(original.item.result_ref, next.item.result_ref);
  t.diagnostic("已读取两个原运行的持久产物");

  const href = (runId, resultRef) => {
    const params = new URLSearchParams([
      ["project", "inventory"],
      ["run", runId],
      ["return", "#D02"],
      ["filter", "first"],
      ["filter", "second"],
    ]);
    if (resultRef) params.set("result", resultRef);
    return `${origin}/#/D11?${params}`;
  };
  const clickedRecord = ({ item }) =>
    page.getByRole("button", {
      name: `${item.label} · ${item.result_ref.slice(0, 8)}`,
      exact: true,
    });

  await page.goto(href(originalRun));
  const heading = page.getByRole("heading", { name: "文件与产物", level: 1 });
  await heading.waitFor();
  assert.equal(await heading.count(), 1);
  const outputTable = page.locator("section").filter({
    has: page.getByRole("heading", { name: "结构化运行产物" }),
  });
  await outputTable.getByRole("table").waitFor();
  assert.deepEqual(
    await outputTable.getByRole("columnheader").allTextContents(),
    ["产物", "来源Run", "版本", "状态", "操作"],
  );
  t.diagnostic("已进入 D11 并核对标题");
  await clickedRecord(original).click();
  const preview = page.locator("pre");
  await preview.waitFor();
  assert.deepEqual(JSON.parse(await preview.textContent()), original.content);
  t.diagnostic("已从当前列表读取原产物内容");
  await page.reload();
  await preview.waitFor();
  assert.deepEqual(JSON.parse(await preview.textContent()), original.content);
  t.diagnostic("刷新后已回读同一份原产物");

  const originalTechnical = await context.request.get(
    `${origin}/api/v1/runs/${originalRun}/technical`,
  );
  assert.equal(originalTechnical.status(), 200);
  const originalInput = (await originalTechnical.json()).input;
  await page
    .getByRole("row")
    .filter({ has: clickedRecord(original) })
    .getByRole("link", { name: "查看输入与产物" })
    .click();
  await page.waitForURL(/#\/R09\?/);
  const technicalHeading = page.getByRole("heading", {
    name: "技术运行详情",
    level: 1,
  });
  await technicalHeading.waitFor();
  assert.equal(await technicalHeading.count(), 1);
  const evidence = page.locator("section").filter({
    has: page.getByRole("heading", { name: "原运行输入与产物" }),
  });
  const evidenceValues = evidence.locator("pre");
  const verifyEvidence = async (columns) => {
    await evidenceValues.nth(1).waitFor();
    const layout = await evidence
      .locator(".grid-two")
      .evaluate(
        (element) =>
          getComputedStyle(element).gridTemplateColumns.split(" ").length,
      );
    assert.equal(layout, columns);
    assert.deepEqual(
      JSON.parse(await evidenceValues.first().textContent()),
      originalInput,
    );
    assert.deepEqual(
      JSON.parse(await evidenceValues.nth(1).textContent()),
      original.content,
    );
  };
  await verifyEvidence(2);
  await page.setViewportSize({ width: 420, height: 720 });
  await page.reload();
  await verifyEvidence(1);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("link", { name: "返回文件与产物" }).click();
  await page.waitForURL(href(originalRun, original.item.result_ref));
  await preview.waitFor();
  assert.deepEqual(JSON.parse(await preview.textContent()), original.content);
  t.diagnostic("已进入原运行详情、读取输入与产物并返回同一记录");

  await page.getByLabel("来源运行").selectOption(nextRun);
  await clickedRecord(next).waitFor();
  const current = new URLSearchParams(new URL(page.url()).hash.split("?")[1]);
  assert.equal(current.get("run"), nextRun);
  assert.equal(current.get("project"), "inventory");
  assert.equal(current.get("return"), "#D02");
  assert.deepEqual(current.getAll("filter"), ["first", "second"]);
  assert.equal(current.get("result"), null);
  await preview.waitFor({ state: "hidden" });
  await clickedRecord(next).click();
  await preview.waitFor();
  assert.deepEqual(JSON.parse(await preview.textContent()), next.content);
  t.diagnostic("切换运行后已读取当前产物并保留路由参数");

  const foreignReads = [];
  page.on("request", (request) => {
    if (
      new URL(request.url()).pathname ===
      `/api/v1/results/${original.item.result_ref}`
    ) {
      foreignReads.push(request);
    }
  });
  await page.evaluate(
    (hash) => {
      window.location.hash = hash;
    },
    new URL(href(nextRun, original.item.result_ref)).hash,
  );
  await page.getByText("所选产物不属于当前运行", { exact: true }).waitFor();
  assert.equal(foreignReads.length, 0);
  await preview.waitFor({ state: "hidden" });
  const foreignTechnical = new URLSearchParams({
    run: nextRun,
    result: original.item.result_ref,
  });
  await page.goto(`${origin}/#/R09?${foreignTechnical}`);
  await page.getByText("所选产物不属于当前运行", { exact: true }).waitFor();
  assert.equal(foreignReads.length, 0);
  assert.deepEqual(errors, []);
  t.diagnostic("已拒绝从当前运行读取其他运行的产物");
});
