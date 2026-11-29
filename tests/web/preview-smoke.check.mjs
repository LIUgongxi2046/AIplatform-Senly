import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { env } from "node:process";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";

test("本地体验版登录后读取工作台、任务及本人上报", async (t) => {
  const origin = new URL(env.SENLY_PREVIEW_ORIGIN ?? "https://localhost:5279");
  assert.equal(origin.protocol, "https:");
  assert.equal(origin.hostname, "localhost");

  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await context.newPage();
  page.setDefaultTimeout(60_000);
  const rejected = await context.request.get(
    new URL("/api/v1/session", origin).href,
  );
  assert.equal(rejected.status(), 401);
  await page.goto(origin.href, {
    waitUntil: "domcontentloaded",
  });
  await page.waitForURL((url) => /^#\/?L01$/.test(url.hash));
  const login = page.locator('main[data-page="L01"] .login-card');
  await login.getByRole("heading", { name: "登录 Senly" }).waitFor();
  assert.equal(await page.getByRole("main").getByRole("heading").count(), 1);
  assert.equal(await login.locator(".login-org").innerText(), "大药业集团");
  for (const viewport of [[1440, 1000], [420, 720]]) {
    await page.setViewportSize({ width: viewport[0], height: viewport[1] });
    assert.deepEqual(
      await login.evaluate((card) => {
        const image = card.querySelector(".login-character");
        const action = card.querySelector("a.button.primary");
        const view = card.ownerDocument.defaultView;
        return {
          maxWidth: view.getComputedStyle(card).maxWidth,
          topMargin: view.getComputedStyle(card).marginTop,
          imageWidth: view.getComputedStyle(image).width,
          actionMinHeight: view.getComputedStyle(action).minHeight,
          fitsViewport: card.getBoundingClientRect().right <= view.innerWidth,
        };
      }),
      {
        maxWidth: "400px",
        topMargin: viewport[0] === 1440 ? "70px" : "40px",
        imageWidth: "150px",
        actionMinHeight: "44px",
        fitsViewport: true,
      },
    );
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await login.getByRole("link", { name: "服务条款与隐私说明" }).click();
  await page.getByText("正式服务条款与隐私文本待企业提供。").waitFor();
  await page
    .getByRole("main")
    .getByRole("link", { name: "员工登录", exact: true })
    .click();
  const authorize = page.waitForResponse((response) => {
    return new URL(response.url()).pathname === "/api/v1/auth/login";
  });
  await login.getByRole("link", { name: "企业账号登录" }).click();
  assert.equal((await authorize).status(), 302);
  const accountFile = env.SENLY_PREVIEW_ACCOUNTS;
  if (accountFile) {
    const accounts = JSON.parse(await readFile(accountFile, "utf8"));
    const card = page.locator("main .login-card.preview-auth-card");
    await card.getByRole("heading", { name: "登录 Senly" }).waitFor({
      timeout: 10_000,
    });
    assert.equal(new URL(page.url()).origin, origin.origin);
    for (const [width, height] of [
      [1440, 1000],
      [420, 720],
    ]) {
      await page.setViewportSize({ width, height });
      assert.deepEqual(
        await card.evaluate((element) => {
          const image = element.querySelector(".login-character");
          const button = element.querySelector("button[type=submit]");
          const account = element.querySelector("input[name=username]");
          const view = element.ownerDocument.defaultView;
          return {
            maxWidth: view.getComputedStyle(element).maxWidth,
            topMargin: view.getComputedStyle(element).marginTop,
            imageWidth: view.getComputedStyle(image).width,
            buttonMinHeight: view.getComputedStyle(button).minHeight,
            buttonColor: view.getComputedStyle(button).backgroundColor,
            inputHeight: view.getComputedStyle(account).minHeight,
            fitsViewport: element.getBoundingClientRect().right <= view.innerWidth,
          };
        }),
        {
          maxWidth: "400px",
          topMargin: width === 1440 ? "70px" : "40px",
          imageWidth: "150px",
          buttonMinHeight: "44px",
          buttonColor: "rgb(8, 112, 79)",
          inputHeight: "38px",
          fitsViewport: true,
        },
      );
    }
    const account = card.getByLabel("账号", { exact: true });
    const password = card.getByLabel("密码", { exact: true });
    const submit = card.getByRole("button", { name: "登录", exact: true });
    await account.fill("senly.governance");
    await password.fill(randomUUID());
    const invalid = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/__simulation/authorize" &&
        response.request().method() === "POST",
    );
    await submit.click();
    assert.equal((await invalid).status(), 401);
    const alert = card.getByRole("alert");
    await alert.waitFor();
    assert.equal(await alert.innerText(), "账号或密码无效，请重新输入。");
    assert.equal(await account.inputValue(), "senly.governance");
    assert.equal(await password.inputValue(), "");
    assert.equal(
      (
        await context.request.get(new URL("/api/v1/session", origin).href)
      ).status(),
      401,
    );
    await password.fill(accounts["senly.governance"]);
    await submit.click();
  }
  await page.waitForURL(/#\/(L02|H01|W01|G01|F07)$/);
  if (/#\/?L02$/.test(page.url())) {
    for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const field = page.getByLabel(label);
      const available = field.locator("option").nth(1);
      await available.waitFor({ state: "attached" });
      const value = await available.getAttribute("value");
      assert.ok(value);
      await field.selectOption(value);
    }
    await page.getByRole("button", { name: "进入工作空间" }).click();
    await page.waitForURL(/#\/(H01|W01|G01|F07)/);
  }
  await page
    .getByRole("main")
    .getByRole("heading", { level: 1 })
    .first()
    .waitFor();

  const session = await context.request.get(
    new URL("/api/v1/session", origin).href,
  );
  assert.equal(session.status(), 200);
  assert.equal(session.headers()["x-senly-environment-mode"], "SIMULATED");
  const current = (await session.json()).current_scope;
  assert.ok(current?.environment_id && current?.organization_id);

  const models = await context.request.get(new URL("/api/v1/models", origin).href);
  assert.equal(models.status(), 200);
  const [model] = (await models.json()).items;
  assert.match(model.model_id, /^[0-9a-f-]{36}$/);
  const verificationId = randomUUID();
  const review = new URL(
    `/api/v1/models/${model.model_id}/verifications/${verificationId}/review`,
    origin,
  );
  const absentReview = await context.request.get(review.href);
  assert.equal(absentReview.status(), 404);
  await page.goto(
    new URL(`/#/M03?model=${model.model_id}&verification=${verificationId}`, origin).href,
  );
  await page.getByText("当前模型范围内无法读取所选验证记录。").waitFor();

  const runs = await context.request.get(
    new URL("/api/v1/runs?limit=1", origin).href,
  );
  assert.equal(runs.status(), 200);
  const [run] = (await runs.json()).items;
  assert.ok(run?.run_id);
  const previewState = env.SENLY_PREVIEW_STATE;
  const runId = previewState
    ? JSON.parse(await readFile(previewState, "utf8")).run_id
    : run.run_id;
  assert.match(runId, /^[0-9a-f-]{36}$/);
  await page.goto(new URL(`/#/R02?run=${runId}`, origin).href);
  await page.getByRole("heading", { name: "任务详情", exact: true }).waitFor();
  await page
    .locator(".object-line")
    .getByText(runId, { exact: true })
    .waitFor();

  for (const [screen, resource, title] of [
    ["K15", "submissions", "我的上报"],
    ["K20", "review-queue", "企业知识审核"],
  ]) {
    const listPath = `/api/v1/knowledge/${resource}`;
    const list = page.waitForResponse(
      (response) => new URL(response.url()).pathname === listPath,
    );
    await page.goto(new URL(`/#/${screen}?status=pending`, origin).href);
    const submissions = await list;
    assert.equal(submissions.status(), 200);
    const result = await submissions.json();
    assert.match(
      result.total_count ?? "",
      /^(0|[1-9][0-9]*)$/,
      "知识上报需要匹配的后端分页响应",
    );
    const main = page.getByRole("main");
    await main
      .getByText(`共 ${result.total_count} 条`, { exact: true })
      .waitFor();
    await main
      .getByRole("heading", { level: 1, name: title, exact: true })
      .waitFor();
    assert.equal(await main.getByRole("heading", { level: 1 }).count(), 1);
  }

  await page.goto(new URL("/#/X04", origin).href);
  await page.getByRole("button", { name: "退出当前会话" }).click();
  await login.getByRole("link", { name: "企业账号登录" }).waitFor();
  const revoked = await context.request.get(new URL("/api/v1/session", origin).href);
  assert.equal(revoked.status(), 401);
});
