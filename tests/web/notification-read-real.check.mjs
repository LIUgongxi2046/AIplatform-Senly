import assert from "node:assert/strict";
import console from "node:console";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("SIMULATED L04 从空结果恢复并读取原任务及持久阅读回执", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const policy = JSON.parse(
    await readFile(
      `${configuration.output}/notification-policies.json`,
      "utf8",
    ),
  );
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  t.after(async () => {
    await context.close();
    await browser.close();
  });
  context.setDefaultTimeout(15000);
  const page = await context.newPage();
  const failures = [];
  const deliveryResponses = [];
  const accessFailures = [];
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (
      url.pathname.startsWith("/api/v1/") &&
      [401, 403].includes(response.status())
    ) {
      accessFailures.push({ path: url.pathname, status: response.status() });
    }
    if (
      url.pathname === "/api/v1/notifications/stream" ||
      url.pathname.endsWith("/delivery-receipts")
    ) {
      deliveryResponses.push({
        path: url.pathname,
        status: response.status(),
        scopeId: url.searchParams.get("scope_id"),
        scopeVersion: url.searchParams.get("scope_version"),
      });
    }
  });
  const selectScope = async () => {
    await page.goto(`${origin}/#/L02`);
    for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const select = page.getByLabel(name);
      const option = select.locator("option").nth(1);
      await option.waitFor({ state: "attached" });
      await select.selectOption(await option.getAttribute("value"));
    }
    const selected = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v1/session/scope" &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "进入工作空间" }).click();
    const response = await selected;
    assert.equal(response.status(), 200, "切换当前组织与岗位");
    await page.waitForURL(/#\/(H01|W01)/);
    return (await response.json()).current_scope;
  };
  await page.goto(`${origin}/#/L01`);
  await page.getByRole("link", { name: "企业账号登录", exact: true }).click();
  await page.waitForURL(`${origin}/`);
  const initialScope = await selectScope();
  const csrf = (await context.cookies()).find(
    (item) => item.name === "senly_csrf",
  );
  assert.ok(csrf);
  const headers = { Origin: origin, "X-CSRF-Token": csrf.value };
  const control = async (operation, input = {}) => {
    const response = await context.request.post(
      `${origin}/__simulation/control`,
      {
        headers: { ...headers, "X-Simulation-Control": fixture.control_secret },
        data: { operation, ...input },
      },
    );
    assert.equal(response.status(), 200, operation);
    return response.json();
  };
  const settings = await context.request.post(
    `${origin}/api/v1/notifications`,
    {
      headers: { ...headers, "Idempotency-Key": randomUUID() },
      data: {
        kind: "NOTIFICATION_SETTINGS",
        definition: {
          enabled_event_types: ["HUMAN_REQUIRED"],
          channels: ["WORKBENCH"],
          quiet_hours: {
            enabled: false,
            start: "22:00",
            end: "07:00",
            timezone: "Asia/Shanghai",
          },
          hide_body_when_locked: true,
          public_device_presence_only: true,
          ...policy.references,
        },
      },
    },
  );
  assert.equal(settings.status(), 201);
  await control("grant_notification_settings", {
    text: (await settings.json()).resource_id,
  });
  const run = await control("new_run");
  await control("grant_notification_worker_run", { text: run.run_id });
  const wait = await control("create_human_wait");
  const sessionResponse = await context.request.get(`${origin}/api/v1/session`);
  assert.equal(sessionResponse.status(), 200);
  const currentSession = await sessionResponse.json();
  assert.equal(currentSession.current_scope, null);
  assert.notEqual(currentSession.policy_version, initialScope.policy_version);
  const list = async (filter) => {
    const response = await context.request.get(
      `${origin}/api/v1/notifications`,
      { params: { kind: "NOTIFICATION", ...filter } },
    );
    assert.equal(response.status(), 200);
    return (await response.json()).items;
  };
  const findMessage = (items) =>
    items.find((item) => item.source_resource_id === wait.wait_id);
  await t.waitFor(
    async () => assert.ok(findMessage(await list({ read_state: "UNREAD" }))),
    { timeout: 30000, interval: 250 },
  );
  const message = findMessage(await list({ read_state: "UNREAD" }));
  assert.equal(message.delivery_status, "Pending");
  await page.reload({ waitUntil: "domcontentloaded" });
  const scope = await selectScope();
  assert.equal(scope.policy_version, currentSession.policy_version);
  assert.notEqual(scope.scope_id, initialScope.scope_id);
  await t.waitFor(
    () =>
      assert.ok(
        deliveryResponses.some(
          ({ path, status, scopeId, scopeVersion }) =>
            path === "/api/v1/notifications/stream" &&
            status === 200 &&
            scopeId === scope.scope_id &&
            scopeVersion === scope.scope_version,
        ),
        JSON.stringify(deliveryResponses),
      ),
    { timeout: 30000, interval: 250 },
  );
  const enterNotifications = async () => {
    await page.getByRole("button", { name: "通知", exact: true }).click();
    await page
      .getByRole("heading", { name: "通知中心", exact: true })
      .waitFor();
  };
  await enterNotifications();
  const row = page
    .locator("#record-results tbody tr")
    .filter({ hasText: wait.wait_id });
  let lastDeliveryObservation;
  await t.waitFor(
    async () => {
      const current = findMessage(await list({ read_state: "UNREAD" }));
      if (current?.delivery_status === "Delivered") return;
      const connection = await control("delivery_connection_state");
      const alerts = await page
        .getByRole("region", { name: "通知连接状态" })
        .allTextContents();
      const observation = JSON.stringify({
        status: current?.delivery_status,
        deliveryResponses,
        accessFailures,
        connection,
        alerts,
      });
      if (observation !== lastDeliveryObservation) {
        t.diagnostic(observation);
        lastDeliveryObservation = observation;
      }
      assert.equal(current?.delivery_status, "Delivered", observation);
    },
    { timeout: 30000, interval: 250 },
  );
  await row.locator('[title="已送达"]').waitFor();
  await page.getByRole("tab", { name: "未读", exact: true }).click();
  const search = page.getByRole("searchbox", { name: "搜索记录" });
  const missing = randomUUID();
  const filtered = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/notifications" &&
      url.searchParams.get("read_state") === "UNREAD" &&
      url.searchParams.get("search") === missing
    );
  });
  await search.fill(missing);
  assert.deepEqual((await (await filtered).json()).items, []);
  await page
    .getByRole("heading", { name: "没有找到相关记录", exact: true })
    .waitFor();
  assert.ok(
    await page.getByRole("button", { name: "打开关联任务" }).isDisabled(),
  );
  const desktop = { width: 1440, height: 1000 };
  const mobile = { width: 420, height: 720 };
  for (const viewport of [desktop, mobile]) {
    await page.setViewportSize(viewport);
    const empty = page.locator("#record-results .empty");
    const styles = await empty.evaluate((element) => {
      const view = element.ownerDocument.defaultView;
      const layout = view.getComputedStyle(element);
      return {
        display: layout.display,
        minHeight: layout.minHeight,
        padding: layout.padding,
        iconWidth: view.getComputedStyle(element.querySelector("img")).width,
        hintFontSize: view.getComputedStyle(element.querySelector("p"))
          .fontSize,
      };
    });
    assert.deepEqual(styles, {
      display: "flex",
      minHeight: "240px",
      padding: "32px",
      iconWidth: "32px",
      hintFontSize: "12px",
    });
  }
  await page.setViewportSize(desktop);
  await page.getByRole("button", { name: "清除筛选", exact: true }).click();
  await row.waitFor();
  assert.equal(await search.inputValue(), "");
  assert.equal(
    await page
      .getByRole("tab", { name: "全部", exact: true })
      .getAttribute("aria-selected"),
    "true",
  );

  const receiptPath = `/api/v1/notifications/${message.resource_id}/acknowledge`;
  const writes = [];
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      new URL(request.url()).pathname === receiptPath
    ) {
      writes.push(request);
    }
  });
  const readResponse = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      new URL(response.url()).pathname === receiptPath,
  );
  await row.locator("button.table-record").evaluate((button) => {
    button.click();
    button.click();
  });
  assert.equal((await readResponse).status(), 200, "本人阅读确认");
  await page.waitForURL(
    (url) => url.hash.includes("R02") && url.hash.includes(run.run_id),
  );
  const runHeading = page.getByRole("heading", {
    name: "任务详情",
    level: 1,
    exact: true,
  });
  await runHeading.waitFor();
  const snapshot = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname ===
      `/api/v1/runs/${run.run_id}/snapshot`,
  );
  await page.reload();
  const snapshotResponse = await snapshot;
  assert.equal(snapshotResponse.status(), 200);
  const persistedRun = (await snapshotResponse.json()).run;
  assert.equal(persistedRun.run_id, run.run_id);
  assert.equal(persistedRun.execution_state, "WaitingHuman");
  await runHeading.waitFor();
  await enterNotifications();
  await row.getByText("已读", { exact: true }).waitFor();
  assert.equal(writes.length, 1);
  const saved = findMessage(await list({ read_state: "READ" }));
  assert.equal(saved.source_run_id, run.run_id);
  assert.equal(saved.read_by, message.receiver_id);
  assert.ok(saved.read_receipt_ref);
  assert.equal(findMessage(await list({ read_state: "UNREAD" })), undefined);
  const receipts = await context.request.get(
    `${origin}/api/v1/notifications/${message.resource_id}/receipts`,
  );
  assert.equal(receipts.status(), 200);
  const entries = (await receipts.json()).items;
  const reads = entries.filter((item) => item.kind === "READ");
  const deliveries = entries.filter((item) => item.kind === "DELIVERY");
  assert.equal(deliveries.length, 1);
  assert.equal(deliveries[0].notification_id, message.resource_id);
  assert.equal(deliveries[0].receiver_id, message.receiver_id);
  assert.equal(reads.length, 1);
  assert.equal(reads[0].read_by, message.receiver_id);
  assert.equal(reads[0].notification_id, message.resource_id);
  assert.deepEqual(failures, []);
  console.log(
    JSON.stringify({
      environment: "SIMULATED",
      browser: browser.version(),
      viewports: [desktop, mobile],
      filter_empty: true,
      filter_cleared: true,
      original_run_reloaded: true,
      read_receipt_count: writes.length,
    }),
  );
});
