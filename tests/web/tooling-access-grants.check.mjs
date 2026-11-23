import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR09 授权接口校验当前会话、范围和写入权限", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());

  const anonymous = await browser.newContext({ ignoreHTTPSErrors: true });
  const endpoint = `${origin}/api/v1/access-grants`;
  const anonymousResponse = await anonymous.request.get(endpoint);

  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  const unselected = await context.request.get(endpoint);
  await page.goto(`${origin}/#/L02`);
  for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(label);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);

  const authorized = await context.request.get(`${endpoint}?limit=100`);
  assert.equal(authorized.status(), 200);
  const grants = await authorized.json();
  assert.deepEqual(grants.items, []);
  assert.equal(grants.next_cursor, null);
  assert.ok(Number.isFinite(Date.parse(grants.as_of)));
  assert.equal(anonymousResponse.status(), 401);
  assert.equal(unselected.status(), 403);

  await page.getByLabel("工作台", { exact: true }).selectOption("developer");
  await page.goto(`${origin}/#/T14`);
  await page.getByRole("heading", { name: "接口访问授权", exact: true }).waitFor();
  await page.getByRole("button", { name: "申请访问授权", exact: true }).click({ timeout: 5_000 });
  const requestDialog = page.getByRole("dialog", { name: "申请接口访问授权" });
  await requestDialog.getByLabel("接口", { exact: true }).waitFor();
  await requestDialog.getByLabel("申请理由").waitFor();
  assert.equal(await requestDialog.getByRole("button", { name: "提交申请" }).isEnabled(), false);
  await page.keyboard.press("Escape");
  await requestDialog.waitFor({ state: "hidden" });

  const unavailable = await context.request.get(`${endpoint}/${randomUUID()}`);
  assert.equal(unavailable.status(), 404);
  assert.equal((await unavailable.json()).code, "ACCESS_GRANT_UNAVAILABLE");

  const session = await context.request.get(`${origin}/api/v1/session`);
  assert.equal(session.status(), 200);
  const scope = (await session.json()).current_scope;
  const definition = {
    resource_kind: "API",
    resource_id: randomUUID(),
    resource_revision: "1",
    consumer: { kind: "SERVICE", consumer_id: randomUUID() },
    scope_ref: scope.organization_id,
    actions: ["api.read"],
    purpose: scope.purpose,
    budget_scope_id: null,
    quota_policy_ref: randomUUID(),
    valid_from: new Date().toISOString(),
    expires_at: new Date(Date.now() + 60_000).toISOString(),
    policy_ref: randomUUID(),
    replaces_grant_id: null,
    reason: "核验当前访问授权入口",
  };
  const headers = { Origin: origin, "Idempotency-Key": randomUUID() };
  const missingCsrf = await context.request.post(endpoint, {
    headers,
    data: definition,
  });
  assert.equal(missingCsrf.status(), 403);
  assert.equal((await missingCsrf.json()).code, "CSRF_REQUIRED");

  const csrf = (await context.cookies()).find(
    (cookie) => cookie.name === "senly_csrf",
  );
  assert.ok(csrf);
  const denied = await context.request.post(endpoint, {
    headers: { ...headers, "X-CSRF-Token": csrf.value },
    data: definition,
  });
  assert.equal(denied.status(), 403);
  assert.equal((await denied.json()).code, "RESOURCE_ACCESS_DENIED");

  const grantId = randomUUID();
  const deniedVerification = await context.request.post(
    `${endpoint}/${grantId}/verify`,
    {
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf.value,
        "Idempotency-Key": randomUUID(),
        "If-Match": '"3"',
      },
      data: {
        grant_id: grantId,
        request_version: "3",
        profile_ref: randomUUID(),
        scope_ref: scope.organization_id,
      },
    },
  );
  assert.equal(deniedVerification.status(), 403);
  assert.equal(
    (await deniedVerification.json()).code,
    "RESOURCE_ACCESS_DENIED",
  );

  const deniedEnable = await context.request.post(
    `${endpoint}/${grantId}/enable`,
    {
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf.value,
        "Idempotency-Key": randomUUID(),
        "If-Match": '"5"',
      },
      data: {
        grant_id: grantId,
        request_version: "5",
        verification_ref: randomUUID(),
        scope_ref: scope.organization_id,
        policy_ref: randomUUID(),
        reason: "核验授权启用权限",
      },
    },
  );
  assert.equal(deniedEnable.status(), 403);
  assert.equal((await deniedEnable.json()).code, "RESOURCE_ACCESS_DENIED");

  for (const action of ["disable", "revoke"]) {
    const deniedWithdrawal = await context.request.post(
      `${endpoint}/${grantId}/${action}`,
      {
        headers: {
          Origin: origin,
          "X-CSRF-Token": csrf.value,
          "Idempotency-Key": randomUUID(),
          "If-Match": '"6"',
        },
        data: {
          grant_id: grantId,
          request_version: "6",
          scope_ref: scope.organization_id,
          policy_ref: randomUUID(),
          reason: "核验当前授权变更权限",
        },
      },
    );
    assert.equal(deniedWithdrawal.status(), 403);
    assert.equal(
      (await deniedWithdrawal.json()).code,
      "RESOURCE_ACCESS_DENIED",
    );
  }
});
