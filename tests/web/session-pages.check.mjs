import assert from "node:assert/strict";
import test from "node:test";
import path from "node:path";
import { createServer } from "vite";
import { chromium } from "playwright";

test("AX-FR14 正常浏览器入口的登录、公共异常及账户会话", async (t) => {
  const principal_id = "00000000-0000-4000-8000-000000000071";
  const organization_id = "00000000-0000-4000-8000-000000000072";
  let authenticated = false;
  let logoutCount = 0;
  let logoutDenied = false;
  let delayedSession = null;
  let origin;
  const session = {
    principal: {
      principal_id,
      kind: "EMPLOYEE",
      display_name: "SIMULATED账户员工",
      status: "ACTIVE",
    },
    memberships: [
      {
        organization_id,
        valid_from: "2026-01-01T00:00:00Z",
        valid_until: null,
      },
    ],
    capabilities: [],
    policy_version: "1",
    current_scope: null,
  };
  const server = await createServer({
    configFile: false,
    root: path.resolve("apps/web"),
    server: { host: "127.0.0.1", port: 0, fs: { allow: [process.cwd()] } },
    logLevel: "error",
    plugins: [
      {
        name: "SIMULATED-FR14-session-pages",
        configureServer(instance) {
          instance.middlewares.use(async (request, response, next) => {
            response.setHeader("X-Senly-Environment-Mode", "SIMULATED");
            if (request.url === "/api/v1/session") {
              if (delayedSession) await delayedSession;
              response.setHeader("Content-Type", "application/json");
              response.statusCode = authenticated ? 200 : 401;
              response.end(
                JSON.stringify(
                  authenticated
                    ? session
                    : {
                        code: "AUTHENTICATION_REQUIRED",
                        request_id: principal_id,
                        message: "SIMULATED需要当前员工会话",
                        retryable: false,
                        recovery_action: "REAUTHENTICATE",
                        related_refs: [],
                      },
                ),
              );
              return;
            }
            if (request.url === "/api/v1/auth/logout") {
              assert.equal(request.method, "POST");
              assert.equal(request.headers.origin, origin);
              assert.equal(
                request.headers["x-csrf-token"],
                "SIMULATED-session-pages-csrf",
              );
              logoutCount++;
              if (logoutDenied) {
                response.writeHead(403, { "Content-Type": "application/json" });
                response.end(
                  JSON.stringify({
                    code: "SIMULATED_LOGOUT_DENIED",
                    request_id: principal_id,
                    message: "SIMULATED退出请求被拒绝",
                    retryable: false,
                    recovery_action: "READ_CURRENT",
                    related_refs: [],
                  }),
                );
                return;
              }
              authenticated = false;
              response.writeHead(204);
              response.end();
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
  origin = `http://127.0.0.1:${address.port}`;
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  let context;
  let page;
  let errors;
  t.beforeEach(async () => {
    logoutCount = 0;
    logoutDenied = false;
    delayedSession = null;
    session.principal.display_name = "SIMULATED账户员工";
    context = await browser.newContext();
    page = await context.newPage();
    errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
  });
  t.afterEach(async () => {
    assert.deepEqual(errors, []);
    await context.close();
  });
  await t.test("未登录时L01提供正常企业认证入口", async () => {
    authenticated = false;
    await page.goto(`${origin}/#L01`);
    const login = page.getByRole("link", { name: "企业账号登录", exact: true });
    await login.waitFor({ timeout: 15000 });
    assert.equal(await login.getAttribute("href"), "/api/v1/auth/login");
    assert.equal(await page.getByRole("alert").count(), 0);
    assert.equal(
      await page.getByText("SIMULATED账户员工", { exact: true }).count(),
      0,
    );
  });
  await t.test("公共L06提供页面未找到及正常导航", async () => {
    authenticated = false;
    await page.goto(`${origin}/#L06`);
    await page
      .getByRole("heading", { name: "页面未找到", exact: true })
      .waitFor();
    await page
      .getByRole("link", { name: "联系支持", exact: true })
      .waitFor({ timeout: 15000 });
    assert.equal(await page.getByRole("alert").count(), 0);
  });
  await t.test(
    "重新进入账户时读取当前身份，读取完成前清理旧身份字段",
    async (t) => {
      authenticated = true;
      await page.goto(`${origin}/#X04`);
      await page
        .getByLabel("主体编号", { exact: true })
        .waitFor({ timeout: 15000 });
      await page.evaluate(() => {
        window.location.hash = "#X01";
      });
      const account = page
        .getByRole("navigation", { name: "系统设置", exact: true })
        .getByRole("link", { name: "账户与会话", exact: true });
      await account.waitFor();
      session.principal.display_name = "SIMULATED当前账户员工";
      const gate = Promise.withResolvers();
      t.after(() => gate.resolve());
      delayedSession = gate.promise;
      const read = page.waitForRequest(
        (request) => new URL(request.url()).pathname === "/api/v1/session",
      );
      await account.click();
      await read;
      await page.getByText("正在读取", { exact: true }).waitFor();
      assert.equal(
        await page.getByLabel("主体编号", { exact: true }).count(),
        0,
      );
      gate.resolve();
      const identity = page.getByLabel("当前身份", { exact: true });
      await identity.waitFor({ timeout: 15000 });
      assert.equal(await identity.inputValue(), "SIMULATED当前账户员工");
    },
  );
  await t.test(
    "退出被拒绝时显示原结果并保留当前会话，员工可以再次明确提交",
    async () => {
      authenticated = true;
      logoutDenied = true;
      await context.addCookies([
        {
          name: "senly_csrf",
          value: "SIMULATED-session-pages-csrf",
          url: origin,
        },
      ]);
      await page.goto(`${origin}/#X04`);
      const logout = page.getByRole("button", {
        name: "退出当前会话",
        exact: true,
      });
      await logout.waitFor({ timeout: 15000 });
      await logout.click();
      await page
        .getByText("SIMULATED退出请求被拒绝", { exact: true })
        .waitFor();
      assert.equal(logoutCount, 1);
      assert.equal(authenticated, true);
      assert.equal(
        await page.getByLabel("主体编号", { exact: true }).inputValue(),
        principal_id,
      );
      logoutDenied = false;
      await logout.click();
      await page
        .getByRole("link", { name: "企业账号登录", exact: true })
        .waitFor({ timeout: 15000 });
      assert.equal(logoutCount, 2);
      assert.equal(authenticated, false);
    },
  );
  await t.test("未选择组织时查看本人账户，实际退出后清除当前身份", async () => {
    authenticated = true;
    await context.addCookies([
      {
        name: "senly_csrf",
        value: "SIMULATED-session-pages-csrf",
        url: origin,
      },
    ]);
    await page.goto(`${origin}/#X04`);
    const identifier = page.getByLabel("主体编号", { exact: true });
    await identifier.waitFor({ timeout: 15000 });
    assert.equal(await identifier.inputValue(), principal_id);
    assert.equal(await identifier.getAttribute("readonly"), "");
    await page
      .getByRole("button", { name: "退出当前会话", exact: true })
      .click();
    await page
      .getByRole("link", { name: "企业账号登录", exact: true })
      .waitFor({ timeout: 15000 });
    assert.equal(logoutCount, 1);
    assert.equal(await page.getByLabel("主体编号", { exact: true }).count(), 0);
    assert.equal(
      await page.getByText("SIMULATED账户员工", { exact: true }).count(),
      0,
    );
    assert.equal(new URL(page.url()).hash, "#L01");
  });
});
