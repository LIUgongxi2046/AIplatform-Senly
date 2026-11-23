import assert from "node:assert/strict";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR19 员工学习、提交考核、复训并回读两份原答卷", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await context.newPage();
  page.setDefaultTimeout(60_000);
  await page.goto(`${origin}/api/v1/auth/login`, {
    waitUntil: "domcontentloaded",
  });
  await page.goto(`${origin}/#/L02`);
  for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const field = page.getByLabel(label);
    const option = field.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await field.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  await page.goto(`${origin}/#/O02`);
  await page
    .getByRole("button", { name: "门店开闭店操作", exact: true })
    .click();
  await page.waitForURL(/#\/O03\?course=/);
  const course = new URL(page.url().split("#")[1], origin).searchParams.get(
    "course",
  );
  assert.ok(course);

  await page.getByRole("checkbox", { name: "完成开店与闭店操作" }).check();
  await page.getByRole("button", { name: "保存学习进度" }).click();
  await page.locator("dd").getByText("50%", { exact: true }).waitFor();
  await page.reload();
  assert.equal(
    await page
      .getByRole("checkbox", { name: "完成开店与闭店操作" })
      .isChecked(),
    true,
  );
  await page.getByRole("checkbox", { name: "完成营业数据核对" }).check();
  await page.getByRole("button", { name: "保存学习进度" }).click();
  await page.locator("dd").getByText("100%", { exact: true }).waitFor();
  await page
    .getByRole("link", { name: "进入岗位考核", exact: true })
    .first()
    .click();

  async function submit(answer) {
    await page
      .getByLabel(/闭店前必须完成的核对动作是/)
      .selectOption("营业数据核对");
    await page.getByLabel(/营业数据核对的责任人是/).selectOption(answer);
    const requestPath = `/api/v1/training/courses/${course}/attempts`;
    const [submitted] = await Promise.all([
      page.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          new URL(response.url()).pathname === requestPath,
      ),
      page.getByRole("button", { name: "提交答卷", exact: true }).click(),
    ]);
    const submittedResult = await submitted.json();
    assert.equal(submitted.status(), 201, submittedResult.code);
    await page.waitForURL(/#\/?O05\?attempt=/);
    const attempt = new URL(page.url().split("#")[1], origin).searchParams.get(
      "attempt",
    );
    assert.ok(attempt);
    assert.equal(attempt, submittedResult.attempt_id);
    const response = await context.request.get(
      `${origin}/api/v1/training/attempts/${attempt}`,
    );
    assert.equal(response.status(), 200);
    const result = await response.json();
    assert.equal(result.course_id, course);
    assert.equal(result.attempt_id, attempt);
    assert.equal(result.question_bank_version, "v2.1");
    return result;
  }

  const failed = await submit("任意访客");
  assert.equal(failed.score, 50);
  assert.equal(failed.state, "Retraining");
  assert.ok(failed.score_basis[0].basis);
  const scoredQuestion = page.getByRole("heading", {
    name: /闭店前必须完成的核对动作是/,
  });
  await scoredQuestion
    .locator("..")
    .getByText(`评分依据：${failed.score_basis[0].basis}`, { exact: true })
    .waitFor();
  await page
    .getByText(failed.retraining_requirement, { exact: true })
    .waitFor();
  await page.getByRole("link", { name: "再次练习", exact: true }).click();
  const resultLink = page.getByRole("link", {
    name: "查看考核结果",
    exact: true,
  });
  assert.match(
    await resultLink.getAttribute("href"),
    new RegExp(failed.attempt_id),
  );
  await page.getByRole("button", { name: "开始复训", exact: true }).click();
  await page.locator("dd").getByText("0%", { exact: true }).waitFor();
  const opening = page.getByRole("checkbox", { name: "完成开店与闭店操作" });
  assert.equal(await opening.isChecked(), false);
  await opening.check();
  await page.getByRole("checkbox", { name: "完成营业数据核对" }).check();
  await page.getByRole("button", { name: "保存学习进度" }).click();
  await page.locator("dd").getByText("100%", { exact: true }).waitFor();
  await page
    .getByRole("link", { name: "进入岗位考核", exact: true })
    .first()
    .click();
  const passed = await submit("门店负责人");
  assert.equal(passed.score, 100);
  assert.notEqual(passed.attempt_id, failed.attempt_id);
  const first = await context.request.get(
    `${origin}/api/v1/training/attempts/${failed.attempt_id}`,
  );
  assert.equal(first.status(), 200);
  const original = await first.json();
  assert.equal(original.score, 50);
  assert.deepEqual(original.score_basis, failed.score_basis);
  const learning = await context.request.get(
    `${origin}/api/v1/training/courses/${course}`,
  );
  assert.equal(learning.status(), 200);
  assert.equal((await learning.json()).enrollment.state, "Completed");
  await page.reload();
  await page
    .getByRole("heading", { name: passed.attempt_number, exact: true })
    .waitFor();
});
