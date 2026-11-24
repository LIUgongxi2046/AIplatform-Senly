import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { readFile, watch, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { execPath } from "node:process";
import test from "node:test";
import { URL } from "node:url";
import Papa from "papaparse";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("L04 下载、恢复与范围隔离", { timeout: 120_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const frontend = spawn(execPath, ["tests/web/runtime-server.mjs"], {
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
  const browser = await chromium.launch({
    channel: "chrome",
    headless: true,
    downloadsPath: configuration.output,
  });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(cookies);
  const page = await context.newPage();
  page.setDefaultTimeout(12_000);
  const route = "/api/v1/notifications/export";
  const submissions = [];
  const lookups = [];
  const downloads = [];
  page.on("download", (download) => downloads.push(download));
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname !== route) return;
    if (request.method() === "POST") submissions.push(request);
    if (url.searchParams.has("request_key"))
      lookups.push(url.searchParams.get("request_key"));
  });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${configuration.web_origin}/#/L04`);
  const button = page.getByRole("button", { name: "导出", exact: true });
  const rows = page.locator("#record-results tbody tr");
  await rows.first().waitFor();
  await page.getByRole("tab", { name: "未读", exact: true }).click();
  await rows.first().waitFor();
  await page.getByRole("button", { name: "下一页", exact: true }).click();
  await page.waitForFunction(
    () =>
      globalThis.document.querySelectorAll("#record-results tbody tr")
        .length === 1,
  );
  const visible = await rows.evaluateAll((records) =>
    records.map((record) =>
      Array.from(record.querySelectorAll("td"))
        .slice(0, 5)
        .map((cell) => cell.innerText),
    ),
  );
  const submit = async () => {
    const sending = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname === route,
    );
    await button.click();
    const response = await sending;
    assert.equal(response.status(), 202, await response.text());
    return response;
  };
  const submitted = await submit();
  const admitted = await submitted.json();
  assert.equal(submitted.request().postDataJSON().filters.read_state, "UNREAD");
  const requestKey = submitted.request().headers()["idempotency-key"];
  assert.ok(requestKey);
  await page.reload();
  await page.setViewportSize({ width: 420, height: 720 });
  await rows.first().waitFor();
  const lookingUp = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === route &&
      url.searchParams.get("request_key") === requestKey
    );
  });
  const downloading = page.waitForEvent("download");
  await button.click();
  const original = await lookingUp;
  assert.equal(original.status(), 200, await original.text());
  const recovered = await original.json();
  assert.equal(recovered.run_id, admitted.run_id);
  assert.equal(recovered.job_id, admitted.job_id);
  const download = await downloading;
  assert.match(download.suggestedFilename(), /^通知中心-\d{8}\.csv$/);
  const file = await readFile(await download.path(), "utf8");
  assert.equal(file.codePointAt(0), 0xfeff);
  const parsed = Papa.parse(file, { skipEmptyLines: true });
  assert.deepEqual(parsed.errors, []);
  assert.deepEqual(parsed.data, [
    ["通知内容", "关联对象", "时间", "接收人", "状态"],
    ...visible,
  ]);
  assert.equal(submissions.length, 1);

  const sessionUrl = `${configuration.web_origin}/api/v1/session`;
  const session = await context.request.get(sessionUrl);
  assert.equal(session.status(), 200);
  const { current_scope: scope, policy_version } = await session.json();
  const csrf = (await context.cookies(configuration.web_origin)).find(
    ({ name }) => name === "senly_csrf",
  );
  assert.ok(csrf);
  const pending = await submit();
  const oldRequestKey = pending.request().headers()["idempotency-key"];
  const oldExport = await pending.json();
  const changed = await context.request.post(`${sessionUrl}/scope`, {
    data: {
      environment_id: scope.environment_id,
      organization_id: scope.organization_id,
      membership_id: scope.membership_id,
      position_id: scope.position_id,
      purpose: scope.purpose,
      expected_scope_version: scope.scope_version,
      policy_version,
    },
    headers: {
      Origin: configuration.web_origin,
      "X-CSRF-Token": csrf.value,
      "Idempotency-Key": randomUUID(),
    },
  });
  assert.equal(changed.status(), 200, await changed.text());
  const current = (await changed.json()).current_scope;
  assert.notEqual(current.scope_version, scope.scope_version);
  const denied = await context.request.get(
    `${configuration.web_origin}${route}/${oldExport.export_id}/content`,
  );
  assert.equal(denied.status(), 403, await denied.text());
  await page.reload();
  await rows.first().waitFor();
  const isContent = (url) =>
    url.pathname.startsWith(`${route}/`) && url.pathname.endsWith("/content");
  await page.route(
    isContent,
    async (request) => {
      const changes = watch(configuration.output, {
        signal: globalThis.AbortSignal.timeout(15_000),
      });
      const revoked = (async () => {
        for await (const { filename } of changes) {
          if (filename === "notification-export-source-revoked.json") return;
        }
      })();
      await writeFile(
        join(configuration.output, "notification-export-download-started"),
        "",
        { flag: "wx" },
      );
      await revoked;
      await request.continue();
    },
    { times: 1 },
  );
  const sourceDenied = page.waitForResponse(
    (response) => isContent(new URL(response.url())),
    { timeout: 25_000 },
  );
  const fresh = await submit();
  assert.notEqual(fresh.request().headers()["idempotency-key"], oldRequestKey);
  assert.equal(
    fresh.request().postDataJSON().expected_scope_version,
    current.scope_version,
  );
  assert.deepEqual(lookups, [requestKey]);
  const revoked = await sourceDenied;
  assert.equal(revoked.status(), 403, await revoked.text());
  const failure = await revoked.json();
  assert.equal(failure.code, "NOTIFICATION_EXPORT_SOURCE_DENIED");
  await page.getByRole("alert").getByText(failure.message).waitFor();
  assert.equal(await rows.count(), 0);
  assert.equal(downloads.length, 1);
  const refreshed = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/v1/notifications",
  );
  await page.getByRole("button", { name: "重新读取通知" }).click();
  const currentNotifications = await refreshed;
  assert.equal(currentNotifications.status(), 200);
  assert.equal((await currentNotifications.json()).total_count, "8");
  await rows.first().waitFor();
});
