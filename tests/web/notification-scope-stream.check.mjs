import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("通知旧范围正常结束，新范围可立即建立连接", async (t) => {
  const { configuration, dataset } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await context.newPage();
  await page.goto(`${origin}/api/v1/auth/login`, {
    waitUntil: "domcontentloaded",
  });
  await page.goto(`${origin}/api/v1/session`);
  const csrf = (await context.cookies()).find(
    ({ name }) => name === "senly_csrf",
  );
  assert.ok(csrf);

  const selectScope = async () => {
    const sessionResponse = await context.request.get(
      `${origin}/api/v1/session`,
    );
    assert.equal(sessionResponse.status(), 200);
    const session = await sessionResponse.json();
    const membership = session.memberships.find(
      ({ organization_id }) => organization_id === dataset.organization_id,
    );
    assert.ok(membership);
    const response = await context.request.post(
      `${origin}/api/v1/session/scope`,
      {
        headers: {
          Origin: origin,
          "X-CSRF-Token": csrf.value,
          "Idempotency-Key": randomUUID(),
        },
        data: {
          environment_id: dataset.environment_id,
          organization_id: dataset.organization_id,
          membership_id: membership.membership_id,
          position_id: membership.position_id,
          purpose: dataset.purpose,
          policy_version: session.policy_version,
          expected_scope_version: session.current_scope?.scope_version ?? null,
        },
      },
    );
    assert.equal(response.status(), 200);
    return (await response.json()).current_scope;
  };
  const openStream = (name, scope) =>
    page.evaluate(
      async ({ key, scopeId, scopeVersion }) => {
        const url = new URL("/api/v1/notifications/stream", location.origin);
        url.searchParams.set("scope_id", scopeId);
        url.searchParams.set("scope_version", scopeVersion);
        const response = await fetch(url, {
          signal: AbortSignal.timeout(12000),
        });
        if (!response.ok) {
          return {
            status: response.status,
            code: (await response.json()).code,
          };
        }
        const reader = response.body.getReader();
        const first = await reader.read();
        window[key] = reader;
        return { status: response.status, connected: !first.done };
      },
      { key: name, scopeId: scope.scope_id, scopeVersion: scope.scope_version },
    );

  const initialScope = await selectScope();
  assert.deepEqual(await openStream("initialDelivery", initialScope), {
    status: 200,
    connected: true,
  });
  const changedScope = await selectScope();
  assert.notEqual(changedScope.scope_id, initialScope.scope_id);
  assert.ok(
    BigInt(changedScope.scope_version) > BigInt(initialScope.scope_version),
  );
  assert.deepEqual(await openStream("staleDelivery", initialScope), {
    status: 403,
    code: "NOTIFICATION_SCOPE_DENIED",
  });
  assert.deepEqual(await openStream("currentDelivery", changedScope), {
    status: 200,
    connected: true,
  });
  assert.equal(
    await page.evaluate(async () => (await window.initialDelivery.read()).done),
    true,
  );
  assert.deepEqual(await openStream("duplicateDelivery", changedScope), {
    status: 409,
    code: "NOTIFICATION_STREAM_EXISTS",
  });
  await page.evaluate(() => window.currentDelivery.cancel());
  const log = await readFile(
    join(dirname(configuration.output), "backend.log"),
    "utf8",
  );
  assert.equal(
    log.includes("Caught handled exception, but response already started"),
    false,
    "旧范围关闭后服务端应正常结束响应",
  );
});
