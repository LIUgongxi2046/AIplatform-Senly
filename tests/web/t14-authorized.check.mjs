import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("T14 通过浏览器提交、独立审批、核查、启停并收回授权", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const origin = configuration.web_origin;
  const fixture = JSON.parse(await readFile(configuration.session_path, "utf8"));
  const passwords = JSON.parse(await readFile(
    join(dirname(configuration.session_path), "test-accounts.json"), "utf8",
  ));
  const serviceToken = await readFile(
    join(dirname(configuration.session_path), "tool-service-token"), "utf8",
  );
  const endpoint = `${origin}/api/v1/access-grants`;
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());

  async function employee(username, workbench) {
    const context = await browser.newContext({
      ignoreHTTPSErrors: true,
      viewport: { width: 1440, height: 1000 },
    });
    const page = await context.newPage();
    page.setDefaultTimeout(60_000);
    assert.equal((await context.request.get(`${origin}/api/v1/session`)).status(), 401);
    await page.goto(`${origin}/api/v1/auth/login`);
    await page.getByLabel("账号", { exact: true }).fill(username);
    assert.ok(passwords[username]);
    await page.getByLabel("密码", { exact: true }).fill(passwords[username]);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    await page.waitForURL((url) => url.origin === origin && url.pathname === "/");
    await page.goto(`${origin}/#/L02`);
    for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const field = page.getByLabel(label);
      const option = field.locator("option").nth(1);
      await option.waitFor({ state: "attached" });
      await field.selectOption(await option.getAttribute("value"));
    }
    await page.getByRole("button", { name: "进入工作空间" }).click();
    await page.waitForURL(/#\/(H01|W01)/);
    await page.getByLabel("工作台", { exact: true }).selectOption(workbench);
    const target = `${origin}/api/v1/tooling/apis/${fixture.selected.api}`;
    const [directory] = await Promise.all([
      page.waitForResponse((response) => response.url() === target),
      page.goto(`${origin}/#/T14?api=${fixture.selected.api}`),
    ]);
    if (directory.status() !== 200) {
      const failure = await directory.json();
      assert.equal(directory.status(), 200, `读取当前登记接口失败 ${failure.code}`);
    }
    await page.getByRole("button", { name: "申请访问授权", exact: true }).waitFor();
    return { context, page };
  }

  const requester = await employee(fixture.requester, "developer");
  await requester.page.getByRole("button", { name: "申请访问授权", exact: true }).click();
  const form = requester.page.getByRole("dialog", { name: "申请接口访问授权" });
  await form.getByLabel("消费方服务账户").selectOption(fixture.selected.consumer);
  await form.getByLabel("额度政策").selectOption(fixture.selected.quota);
  await form.getByLabel("授权角色").selectOption(fixture.selected.role);
  assert.equal(await form.getByLabel("每分钟请求上限").inputValue(), "12");
  assert.equal(await form.getByLabel("每日预算").inputValue(), "不适用");
  assert.equal(
    await form.locator(".dev7-form-grid").evaluate((grid) =>
      grid.ownerDocument.defaultView.getComputedStyle(grid).display),
    "grid",
  );
  const requestReason = "从浏览器申请已登记接口的经营指标读取";
  await form.getByLabel("申请理由").fill(requestReason);
  const [created, requested] = await Promise.all([
    requester.page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "POST").then(async (response) => {
      if (response.status() !== 201) {
        const failure = await response.json();
        assert.equal(response.status(), 201, `创建授权失败 ${failure.code}`);
      }
      return response;
    }),
    requester.page.waitForResponse((response) =>
      response.url().startsWith(endpoint) && response.url().endsWith("/request") &&
        response.request().method() === "POST"),
    form.getByRole("button", { name: "提交申请", exact: true }).click(),
  ]);
  assert.equal(requested.status(), 200);
  const createdView = await created.json();
  assert.equal(createdView.definition.valid_from, fixture.selected.valid_from);
  const id = createdView.grant_id;
  const requestHeaders = await requested.request().allHeaders();
  assert.equal(requestHeaders["if-match"], '"1"');
  assert.ok(requestHeaders["idempotency-key"]);
  assert.equal((await requested.json()).status, "Pending");
  await requester.page.getByRole("heading", { name: `授权详情 · ${id}` }).waitFor();
  await requester.page.getByText("申请理由：" + requestReason, { exact: true }).waitFor();
  const original = await requester.context.request.get(`${endpoint}/${id}`);
  assert.equal(original.status(), 200);
  assert.equal((await original.json()).definition.quota_policy_ref, fixture.selected.quota);
  assert.equal(await requester.page.getByRole("button", { name: "审批访问申请", exact: true }).count(), 0);

  const approver = await employee(fixture.approver, "governance");
  const row = approver.page.getByRole("row").filter({ hasText: id });
  await row.getByRole("button", { name: "审批", exact: true }).click();
  const approval = approver.page.getByRole("dialog", { name: "审批访问申请" });
  await approval.getByLabel("审批意见").fill("已核对原接口、服务账户及已发布额度");
  const [decision] = await Promise.all([
    approver.page.waitForResponse((response) => response.url() === `${endpoint}/${id}/approve`),
    approval.getByRole("button", { name: "提交审批结论" }).click(),
  ]);
  assert.equal(decision.status(), 200);
  assert.equal((await decision.request().allHeaders())["if-match"], '"2"');
  const saved = await decision.json();
  assert.equal(saved.status, "Approved");
  assert.notEqual(saved.decided_by, saved.requested_by);
  assert.equal(saved.effective, false);
  await approver.page.getByRole("heading", { name: `授权详情 · ${id}` }).waitFor();
  await requester.page.reload();
  await requester.page.getByRole("heading", { name: `授权详情 · ${id}` }).waitFor();
  const requesterRow = requester.page.getByRole("row").filter({ hasText: id });
  await requesterRow.getByText("已批准", { exact: true }).waitFor();

  async function command({ action, name, button, version, status, fill }) {
    await requester.page.getByRole("button", { name, exact: true }).click();
    const dialog = requester.page.getByRole("dialog", { name });
    await fill(dialog);
    const [response] = await Promise.all([
      requester.page.waitForResponse((item) =>
        item.url() === `${endpoint}/${id}/${action}` && item.request().method() === "POST"),
      dialog.getByRole("button", { name: button, exact: true }).click(),
    ]);
    if (response.status() !== status) {
      const failure = await response.json();
      assert.equal(response.status(), status, `${name}失败 ${failure.code}`);
    }
    const headers = await response.request().allHeaders();
    assert.equal(headers["if-match"], `"${version}"`);
    assert.ok(headers["idempotency-key"]);
    await dialog.waitFor({ state: "hidden" });
    return response.json();
  }

  const queued = await command({
    action: "verify", name: "核查授权", button: "核查授权", version: "3", status: 202,
    fill: (dialog) => dialog.getByLabel("核查配置").selectOption(fixture.selected.profile),
  });
  assert.equal(queued.verification_state, "Pending");
  assert.equal(queued.effective, false);
  await requesterRow.getByText("未启用", { exact: true }).waitFor();
  const readVerified = await requester.context.request.get(`${endpoint}/${id}`);
  assert.equal(readVerified.status(), 200);
  const verified = await readVerified.json();
  assert.equal(verified.verification_state, "Passed");
  assert.ok(verified.verification_ref);
  assert.equal(verified.effective, false);

  const consumer = await browser.newContext({ ignoreHTTPSErrors: true });
  const queryMetrics = () => consumer.request.post(`${origin}${fixture.selected.tool_call_path}`, {
    headers: { Authorization: `Bearer ${serviceToken}` },
    data: {
      arguments: { store_id: fixture.selected.store_id, report_date: fixture.selected.report_date },
      idempotency_key: randomUUID(),
    },
  });
  async function assertCannotQueryMetrics() {
    const response = await queryMetrics();
    assert.equal(response.status(), 403);
    assert.equal((await response.json()).code, "ACCESS_GRANT_NOT_EFFECTIVE");
  }
  await assertCannotQueryMetrics();

  const enabled = await command({
    action: "enable", name: "启用授权", button: "启用授权", version: "5", status: 200,
    fill: (dialog) => dialog.getByLabel("变更原因").fill("启用已经核查的接口授权"),
  });
  assert.equal(enabled.verification_ref, verified.verification_ref);
  assert.equal(enabled.effective, false);
  await requesterRow.getByText("已授权", { exact: true }).waitFor();

  const query = await queryMetrics();
  assert.equal(query.status(), 200);
  const result = await query.json();
  assert.equal(result.decision, "Allow");
  assert.equal(result.outcome, "Succeeded");
  assert.equal(result.response.store_id, fixture.selected.store_id);
  assert.equal(result.response.source_version, "SIMULATED-ERP-SALES-20261107");
  assert.equal(result.response.sales, 86420);
  assert.equal(result.request.access_grant.grant_id, id);
  assert.equal(result.request.access_grant.grant_version, enabled.version);
  assert.ok(result.request.access_grant.receipt_id);

  const disabled = await command({
    action: "disable", name: "停用授权", button: "停用授权", version: "6", status: 200,
    fill: (dialog) => dialog.getByLabel("变更原因").fill("暂停当前接口授权"),
  });
  assert.equal(disabled.enforcement_state, "DISABLED");
  assert.equal(disabled.effective, false);
  await assertCannotQueryMetrics();

  const revoked = await command({
    action: "revoke", name: "收回访问授权", button: "确认收回", version: "7", status: 200,
    fill: (dialog) => dialog.getByLabel("收回原因").fill("当前接口已停止使用"),
  });
  assert.equal(revoked.status, "Revoked");
  assert.ok(revoked.revocation_ref);
  await assertCannotQueryMetrics();
  await requester.page.reload();
  await requesterRow.getByText("已收回", { exact: true }).waitFor();
  const final = await requester.context.request.get(`${endpoint}/${id}`);
  assert.equal(final.status(), 200);
  assert.deepEqual(await final.json(), revoked);
});
