import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import test from "node:test";
import { URLSearchParams } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR08 我的上报和审核队列按服务端分页并打开固定版本", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await context.newPage();
  page.setDefaultTimeout(120_000);
  await page.goto(`${origin}/api/v1/auth/login`, {
    waitUntil: "domcontentloaded",
  });
  await page.goto(`${origin}/#/L02`, { waitUntil: "domcontentloaded" });
  for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(name);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  const csrf = (await context.cookies()).find(
    ({ name }) => name === "senly_csrf",
  );
  assert.ok(csrf);
  const post = (path, data) =>
    context.request.post(origin + path, {
      data,
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf.value,
        "Idempotency-Key": randomUUID(),
      },
    });
  const prefix = `分页验收 ${randomUUID()}`;
  const batchTag = `复核-${randomUUID().slice(0, 8)}`;
  const titles = [];
  for (let index = 1; index <= 9; index++) {
    const title = `${prefix} ${index}`;
    titles.push(title);
    const created = await post("/api/v1/knowledge/documents", {
      scope: "PERSONAL",
      title,
      category: "门店流程",
      body: `# ${title}\n\n审核时回读原提交资料。`,
      folder: "门店流程",
      tags: [batchTag],
      owner_name: "演示员工",
      source_name: "演示门店流程",
      source_version: "1",
      source_locator: "交接说明",
    });
    assert.equal(created.status(), 201);
    const { doc_id } = await created.json();
    const submitted = await post(
      `/api/v1/knowledge/documents/${doc_id}/submit`,
      {
        doc_version: "1",
        audience: "business",
        effective_from: "2026-11-01",
        effective_until: "2027-10-31",
        purpose: "供门店员工查看原流程",
      },
    );
    assert.equal(submitted.status(), 202);
  }

  for (const [screen, detail] of [
    ["K15", "K18"],
    ["K20", "K21"],
  ]) {
    const filter = new URLSearchParams({ status: "pending", q: batchTag });
    await page.goto(`${origin}/#/${screen}?${filter}`);
    await page.getByText("共 9 条", { exact: true }).waitFor();
    assert.equal(
      await page.getByRole("link", { name: titles[0], exact: true }).count(),
      0,
    );
    const next = page.getByRole("button", { name: "下一页", exact: true });
    await next.click();
    await page.getByText("2 / 2", { exact: true }).waitFor();
    assert.equal(await next.isDisabled(), true);
    await page.getByRole("button", { name: "上一页", exact: true }).click();
    await page.getByRole("link", { name: titles[8], exact: true }).waitFor();
    await next.click();
    await page.getByRole("link", { name: titles[0], exact: true }).click();
    await page.waitForURL(new RegExp(`#/?${detail}\\?submission=`));
    await page
      .getByRole("article")
      .getByRole("heading", { name: titles[0], exact: true })
      .waitFor();
  }
});
