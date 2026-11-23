import assert from "node:assert/strict";
import test from "node:test";
import path from "node:path";
import { readFile } from "node:fs/promises";
import { JSDOM } from "jsdom";
import { createServer } from "vite";
import { chromium } from "playwright";
import { SimulatedRunApi } from "./simulated-run-api.mjs";

test("AC-C05 实际Chrome中的SIMULATED焦点、键盘、长内容与响应式行为", async (t) => {
  const root = process.cwd();
  const document = new JSDOM(await readFile("apps/web/index.html", "utf8"));
  const stylesheets = [
    ...document.window.document.querySelectorAll('link[rel="stylesheet"]'),
  ]
    .map((element) => element.outerHTML)
    .join("");
  document.window.close();
  const principal = "00000000-0000-4000-8000-000000000001";
  const organization = "00000000-0000-4000-8000-000000000002";
  const environment = "00000000-0000-4000-8000-000000000003";
  const runService = new SimulatedRunApi(principal, environment, organization);
  let form = {
    version: "1",
    value: {
      schema_version: "1.0.0",
      environment_id: environment,
      organization_id: organization,
      run_id: principal,
      message_id: principal,
      message_version: "1",
      text: "SIMULATED初始正文",
      next_part_index: 0,
    },
  };
  const session = {
    principal: {
      principal_id: principal,
      kind: "EMPLOYEE",
      display_name: "SIMULATED浏览器员工",
      status: "ACTIVE",
    },
    memberships: [
      {
        organization_id: organization,
        valid_from: "2026-11-11T00:00:00Z",
        valid_until: null,
      },
    ],
    capabilities: [
      {
        environment_id: environment,
        organization_id: organization,
        resource_id: principal,
        action: "read",
        purpose: "development",
      },
    ],
    policy_version: "1",
  };
  const server = await createServer({
    configFile: false,
    root: path.join(root, "apps/web"),
    server: { host: "127.0.0.1", port: 0, fs: { allow: [root] } },
    plugins: [
      {
        name: "SIMULATED-C05-browser",
        configureServer(instance) {
          instance.middlewares.use((request, response, next) => {
            response.setHeader("X-Senly-Environment", "SIMULATED");
            if (runService.handle(request, response)) return;
            if (request.url === "/__simulated-c05") {
              response.setHeader("Content-Type", "text/html; charset=utf-8");
              response.end(
                `<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">${stylesheets}</head><body><div id="root"></div><script type="module" src="/@vite/client"></script><script type="module" src="/@fs/${path.join(root, "tests/web/browser-harness.tsx")}"></script></body></html>`,
              );
              return;
            }
            if (request.url === "/api/v1/session") {
              response.setHeader("Content-Type", "application/json");
              response.end(JSON.stringify(session));
              return;
            }
            if (request.url === "/api/v1/simulated-form") {
              response.setHeader("Content-Type", "application/json");
              if (request.method === "POST") {
                const chunks = [];
                request.on("data", (chunk) => chunks.push(chunk));
                request.on("end", () => {
                  form = JSON.parse(Buffer.concat(chunks).toString());
                  response.end("{}");
                });
              } else response.end(JSON.stringify(form));
              return;
            }
            next();
          });
        },
      },
    ],
  });
  await server.listen();
  t.after(() => server.close());
  const address = server.httpServer.address();
  assert.ok(address && typeof address !== "string");
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  console.log(
    JSON.stringify({
      environment: "SIMULATED",
      browser: browser.version(),
      browser_channel: "chrome",
      started_at: new Date().toISOString(),
    }),
  );
  let page;
  let errors = [];
  t.beforeEach(async () => {
    await page?.close();
    page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(
      `http://127.0.0.1:${address.port}/__simulated-c05#R02?run=SIMULATED-original&version=1`,
    );
    await page
      .getByText("SIMULATED共用组件开发验证", { exact: true })
      .waitFor();
  });
  t.afterEach(() => assert.deepEqual(errors, []));

  await t.test("资源及增量事件之后的取消使用当前Run版本", async () => {
    for (const kind of ["resource_changed", "delta"]) {
      runService.reset(kind);
      await page.goto(
        `http://127.0.0.1:${address.port}/__simulated-c05#R02?run=${runService.run_id}&run_version_check=${kind}`,
      );
      await page.getByText("SIMULATED事件版本2", { exact: true }).waitFor();
      const response = page.waitForResponse(
        (value) =>
          value.url().endsWith(`/runs/${runService.run_id}/cancel`) &&
          value.request().method() === "POST",
      );
      await page
        .getByRole("button", { name: "取消任务执行", exact: true })
        .click();
      const cancelled = await response;
      assert.equal(runService.cancel_inputs.length, 1);
      assert.equal(runService.cancel_inputs[0].expected_version, "2");
      assert.equal(cancelled.status(), 200);
      await page.getByText("任务已经取消", { exact: true }).waitFor();
    }
  });

  await t.test("键盘打开对话框、循环焦点并通过Escape恢复触发控件", async () => {
    const trigger = page.getByRole("button", {
      name: "打开对话框",
      exact: true,
    });
    await trigger.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "SIMULATED键盘对话框" });
    await dialog.waitFor();
    assert.equal(
      await dialog.evaluate((element) =>
        element.contains(document.activeElement),
      ),
      true,
    );
    for (let index = 0; index < 5; index++) {
      await page.keyboard.press("Tab");
      assert.equal(
        await dialog.evaluate((element) =>
          element.contains(document.activeElement),
        ),
        true,
      );
    }
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    assert.equal(
      await trigger.evaluate((element) => document.activeElement === element),
      true,
    );
  });

  await t.test("未保存编辑阻止页面离开并支持保留和明确放弃", async () => {
    await page
      .getByLabel("编辑正文", { exact: true })
      .fill("SIMULATED浏览器编辑");
    await page.getByRole("link", { name: "查看我的任务", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "处理未保存编辑" });
    await dialog.waitFor();
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    assert.equal(
      await page.getByLabel("编辑正文", { exact: true }).inputValue(),
      "SIMULATED浏览器编辑",
    );
    await page.getByRole("link", { name: "查看我的任务", exact: true }).click();
    await dialog
      .getByRole("button", { name: "放弃编辑并离开", exact: true })
      .click();
    await page
      .getByRole("heading", { level: 1, name: "我的任务", exact: true })
      .waitFor();
    await page.goBack();
    await page.getByLabel("编辑正文", { exact: true }).waitFor();
    assert.equal(
      await page.getByLabel("编辑正文", { exact: true }).inputValue(),
      "SIMULATED初始正文",
    );
  });

  await t.test("键盘跳转到内容并保持主区域焦点", async () => {
    const skip = page.getByRole("link", { name: "跳转到内容", exact: true });
    await skip.focus();
    await page.keyboard.press("Enter");
    assert.equal(
      await page
        .getByRole("main")
        .evaluate((element) => document.activeElement === element),
      true,
    );
  });

  await t.test("长消息使用有界DOM并保持当前阅读位置与末尾跟随", async () => {
    const list = page.getByLabel("任务消息", { exact: true });
    await page.waitForFunction(
      () => document.querySelector(".messages article") !== null,
    );
    assert.ok((await list.locator("article").count()) < 200);
    assert.equal(
      await list.evaluate(
        (element) => element.scrollHeight > element.clientHeight,
      ),
      true,
    );
    await list.focus();
    assert.equal(
      await list.evaluate((element) => document.activeElement === element),
      true,
    );
    await list.evaluate((element) => {
      element.scrollTop = 0;
    });
    await page.waitForFunction(
      () =>
        document.querySelector(".messages article[data-index='0']") !== null,
    );
    await page
      .getByRole("button", { name: "追加当前消息", exact: true })
      .click();
    assert.ok((await list.evaluate((element) => element.scrollTop)) < 2);
    await list.evaluate((element) => {
      element.scrollTop = element.scrollHeight;
    });
    await page.waitForFunction(
      () =>
        document.querySelector(".messages article[data-index='199']") !== null,
    );
    await page
      .getByRole("button", { name: "追加当前消息", exact: true })
      .click();
    await page.waitForFunction(() => {
      const element = document.querySelector(".messages");
      return (
        element.scrollHeight - element.scrollTop - element.clientHeight < 40
      );
    });
  });

  await t.test("适用断点与200%缩放保持导航和操作可用", async () => {
    for (const width of [600, 760, 960, 1100, 1280, 1440]) {
      await page.setViewportSize({ width, height: 1000 });
      const navigation = page.getByRole("complementary", { name: "主导航" });
      const toggle = page.getByRole("button", {
        name: "展开或收起导航",
        exact: true,
      });
      if (width <= 960) {
        assert.ok((await navigation.boundingBox()).x < 0);
        await toggle.focus();
        await page.keyboard.press("Enter");
        assert.equal((await navigation.boundingBox()).x, 0);
        await toggle.press("Enter");
      } else assert.equal(await navigation.isVisible(), true);
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
        true,
      );
      assert.equal(await page.getByRole("heading", { level: 1 }).count(), 1);
    }
    await page.evaluate(() => {
      document.documentElement.style.zoom = "2";
    });
    assert.equal(
      await page
        .getByRole("button", { name: "打开对话框", exact: true })
        .isEnabled(),
      true,
    );
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
      true,
      JSON.stringify(
        await page.evaluate(() => ({
          viewport: innerWidth,
          document: document.documentElement.scrollWidth,
          overflow: [
            ...document.querySelectorAll("#sidebar, .topbar > *, #content > *"),
          ]
            .map((element) => ({
              tag: element.tagName,
              class_name: element.className,
              right: element.getBoundingClientRect().right,
            }))
            .filter((item) => item.right > innerWidth),
        })),
      ),
    );
    await page.getByRole("button", { name: "打开对话框", exact: true }).click();
    await page.getByRole("dialog", { name: "SIMULATED键盘对话框" }).waitFor();
    await page.keyboard.press("Escape");
    await page
      .getByRole("dialog", { name: "SIMULATED键盘对话框" })
      .waitFor({ state: "detached" });
    await page.evaluate(() => {
      document.documentElement.style.zoom = "1";
    });
    await page.emulateMedia({ reducedMotion: "reduce" });
    assert.equal(
      await page.evaluate(() =>
        getComputedStyle(document.documentElement)
          .getPropertyValue("--motion-normal")
          .trim(),
      ),
      "0ms",
    );
  });
  assert.deepEqual(errors, []);
});
