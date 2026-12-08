import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { setTimeout } from "node:timers/promises";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

async function openRuntimeSession(t) {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  function controlRequest(operation, input) {
    return globalThis.fetch(`${backend}/__simulation/control`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Simulation-Control": fixture.control_secret,
      },
      body: JSON.stringify({ operation, ...input }),
    });
  }
  async function control(operation, input = {}) {
    const response = await controlRequest(operation, input);
    assert.equal(response.status, 200, operation);
    return response.json();
  }
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();

  async function originalWrite() {
    await control("new_run");
    const write = await control("create_unknown_write");
    const run = `/api/v1/runs/${write.run_id}`;
    const lookup = `${run}/waits/${write.wait_id}/original-write`;
    return {
      ...write,
      run,
      lookup,
      detail: `#/L17?run=${write.run_id}&wait=${write.wait_id}`,
    };
  }

  return { origin, control, controlRequest, context, page, originalWrite };
}

test("FR12 L17 回读原业务单据并打开同一单据的履约", async (t) => {
  const { origin, control, controlRequest, context, page } =
    await openRuntimeSession(t);
  const { run_id } = await control("new_fulfillment_run");
  async function selectCurrentScope() {
    await page.goto(`${origin}/#/L02`);
    await page.reload({ waitUntil: "domcontentloaded" });
    for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const select = page.getByLabel(name);
      const option = select.locator("option").nth(1);
      await option.waitFor({ state: "attached" });
      await select.selectOption(await option.getAttribute("value"));
    }
    const selection = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().endsWith("/api/v1/session/scope"),
    );
    await page.getByRole("button", { name: "进入工作空间" }).click();
    assert.equal((await selection).status(), 200);
    await page.waitForURL(/#\/(H01|W01)/);
  }
  const csrf = (await context.cookies()).find(
    (cookie) => cookie.name === "senly_csrf",
  );
  assert.ok(csrf);
  async function post(path, data, key = randomUUID()) {
    return context.request.post(origin + path, {
      timeout: 65000,
      headers: {
        Origin: origin,
        "X-CSRF-Token": csrf.value,
        "Idempotency-Key": key,
      },
      data,
    });
  }
  const preflightResponse = await context.request.get(
    `${origin}/api/v1/fulfillment/submissions?case_number=INV-0248`,
  );
  assert.equal(preflightResponse.status(), 200);
  const preflight = await preflightResponse.json();
  const countsBefore = await control("fulfillment_source_state", {
    text: "pending",
  });
  const submitPath = "/api/v1/fulfillment/submissions";
  const submitKey = randomUUID();
  const submitInput = {
    case_number: preflight.case_number,
    approval_id: preflight.approval_id,
    approval_parameter_digest: preflight.approval_parameter_digest,
    reason: "核对当前库存与原审批参数后提交",
    verified: true,
    run_ref: run_id,
  };
  await selectCurrentScope();
  t.diagnostic("已读取原审批并选择当前工作范围");
  await control("fulfillment_source_state", { text: "pause" });
  const firstSubmit = post(submitPath, submitInput, submitKey);
  let inProgress;
  try {
    const deadline = Date.now() + 15000;
    while (
      (await control("fulfillment_source_state")).submissions ===
      countsBefore.submissions
    ) {
      assert.ok(Date.now() < deadline, "原发送需进入来源系统");
      await setTimeout(100);
    }
    t.diagnostic("原提交已进入模拟来源系统，正在等待回执");
    const duplicate = await post(submitPath, submitInput, submitKey);
    assert.equal(duplicate.status(), 201);
    inProgress = await duplicate.json();
    assert.equal(inProgress.state, "Submitting");
    assert.equal(inProgress.attempt_count, 1);
    const changed = await post(
      submitPath,
      { ...submitInput, reason: "改用另一份核对依据" },
      submitKey,
    );
    assert.equal(changed.status(), 409);
    t.diagnostic("已回读原提交并拒绝变更同键请求");
    await page.goto(
      `${origin}/#/I07?case=${encodeURIComponent(preflight.case_number)}`,
    );
    const originalLink = page.getByRole("link", { name: "查询原请求回执" });
    await originalLink.waitFor();
    assert.equal(
      await page.getByRole("button", { name: "确认提交" }).count(),
      0,
    );
    await originalLink.click();
    await page
      .getByText(inProgress.request_number, { exact: true })
      .first()
      .waitFor();
    await page
      .getByRole("button", { name: "查询原请求", exact: true })
      .waitFor();
    t.diagnostic("已从提交中页面打开原请求查询入口");
  } finally {
    await control("fulfillment_source_state", { text: "resume" });
  }
  const submittedResponse = await firstSubmit;
  assert.equal(submittedResponse.status(), 201, await submittedResponse.text());
  const original = await submittedResponse.json();
  assert.equal(original.state, "Unknown");
  assert.equal(original.document, null);
  assert.equal(original.request_id, inProgress.request_id);
  assert.equal(original.run_ref, run_id);
  const waitsUrl = `${origin}/api/v1/runs/${run_id}/waits`;
  const persistedWaits = await context.request.get(waitsUrl);
  assert.equal(persistedWaits.status(), 200);
  const entries = (await persistedWaits.json()).items;
  const originalWaits = entries.filter(
    (entry) =>
      entry.kind === "UNKNOWN_WRITE" && entry.object_id === original.request_id,
  );
  assert.equal(originalWaits.length, 1, "提交未知时应在原Run登记一条等待");
  const [wait] = originalWaits;
  assert.equal(wait.parameter_hash, original.parameter_digest);
  const sourceRef = `fulfillment_request/${original.request_id}`;
  const repeat = await post(submitPath, submitInput, submitKey);
  assert.equal(repeat.status(), 201);
  assert.equal((await repeat.json()).request_id, original.request_id);
  const repeatedWaits = await context.request.get(waitsUrl);
  assert.equal(repeatedWaits.status(), 200);
  assert.deepEqual((await repeatedWaits.json()).items, entries);

  const actionPath = `${origin}/api/v1/actions/${original.request_id}`;
  await control("grant_action_read", { text: original.request_id });
  await selectCurrentScope();
  const actionResponse = await context.request.get(actionPath);
  assert.equal(actionResponse.status(), 200, await actionResponse.text());
  const unknownAction = await actionResponse.json();
  assert.match(unknownAction.reconciliation_job_id, /^[\da-f-]{36}$/);
  assert.deepEqual(unknownAction, {
    action_id: original.request_id,
    version: "2",
    status: "Unknown",
    source_state: null,
    source_version: null,
    receipt_refs: [],
    reconciliation_job_id: unknownAction.reconciliation_job_id,
  });
  const actionRepeat = await context.request.get(actionPath);
  assert.equal(actionRepeat.status(), 200);
  assert.deepEqual(await actionRepeat.json(), unknownAction);
  assert.equal((await control("fulfillment_source_state")).lookups, countsBefore.lookups);

  await page.goto(`${origin}/#/I08?request=${original.request_id}`);
  const reason = page.getByRole("textbox", { name: "查询依据" });
  const lookup = async () => {
    await reason.fill("按当前原请求编号核对原系统回执");
    await page
      .getByRole("checkbox", { name: "已核对当前请求与幂等键" })
      .check();
    const posted = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().endsWith(`/submissions/${original.request_id}/query`),
    );
    await page.getByRole("button", { name: "查询原请求", exact: true }).click();
    const response = await posted;
    assert.equal(response.status(), 200);
    return response.json();
  };
  const pending = await lookup();
  assert.equal(pending.state, "Unknown");
  assert.equal(pending.latest_receipt, null);
  t.diagnostic("已回读仍待确认的原请求");
  await control("fulfillment_source_state", { text: "recover" });
  const writePath = `/runs/${run_id}/waits/${wait.wait_id}/original-write`;
  const reconcile = async () => {
    await selectCurrentScope();
    await page.goto(`${origin}/#/L17?run=${run_id}&wait=${wait.wait_id}`);
    await page.getByText(sourceRef, { exact: true }).waitFor();
    await page
      .getByRole("textbox", { name: "处理依据", exact: true })
      .fill("按同一业务键复查原请求回执");
    const posted = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().endsWith(writePath),
    );
    await page
      .getByRole("button", { name: "查询原请求回执", exact: true })
      .click();
    return posted;
  };
  await control("revoke_fulfillment_submission_query");
  assert.equal((await reconcile()).status(), 403);
  const stillPending = await context.request.get(
    `${origin}/api/v1${writePath}`,
  );
  assert.equal(stillPending.status(), 200);
  assert.equal((await stillPending.json()).status, "Unknown");
  assert.equal(
    (await control("fulfillment_source_state")).lookups - countsBefore.lookups,
    1,
  );
  await control("grant_fulfillment_submission_query");

  await control("fulfillment_source_state", { text: "pause_query" });
  const inFlight = reconcile();
  try {
    const deadline = Date.now() + 15000;
    while (
      (await control("fulfillment_source_state")).lookups ===
      countsBefore.lookups + 1
    ) {
      assert.ok(Date.now() < deadline, "L17 原请求查询已发出");
      await setTimeout(100);
    }
    await control("revoke_fulfillment_submission_query");
  } finally {
    await control("fulfillment_source_state", { text: "resume_query" });
  }
  const revokedResponse = await inFlight;
  assert.equal(revokedResponse.status(), 409);
  assert.equal(
    (await revokedResponse.json()).code,
    "IDENTITY_DIRECTORY_POLICY_CHANGED",
  );
  await selectCurrentScope();
  const pendingAfterRevocation = await context.request.get(
    `${origin}/api/v1${writePath}`,
  );
  assert.equal(pendingAfterRevocation.status(), 200);
  const pendingRun = await pendingAfterRevocation.json();
  assert.equal(pendingRun.status, "Unknown");
  assert.equal(pendingRun.result_ref, null);
  await control("grant_fulfillment_submission_query");

  const reconciled = await reconcile();
  const resolution = await reconciled.json();
  assert.equal(reconciled.status(), 200, resolution.code);
  assert.equal(resolution.status, "Succeeded");
  assert.equal(resolution.run_state, "Succeeded");
  assert.equal(resolution.object_id, original.request_id);
  assert.equal(resolution.parameter_hash, original.parameter_digest);
  const sourceResponse = await context.request.get(
    `${origin}/api/v1/fulfillment/submissions/${original.request_id}`,
  );
  assert.equal(sourceResponse.status(), 200);
  const submission = await sourceResponse.json();
  assert.equal(submission.state, "Accepted");
  const replayedSubmission = await post(submitPath, submitInput, submitKey);
  assert.equal(replayedSubmission.status(), 201);
  assert.deepEqual(await replayedSubmission.json(), submission);
  assert.equal(submission.request_id, original.request_id);
  assert.equal(submission.parameter_digest, original.parameter_digest);
  assert.equal(submission.run_ref, run_id);
  assert.equal(submission.attempt_count, 1);
  assert.ok(submission.document);
  const receipt = submission.latest_receipt;
  assert.equal(receipt.source_event_id, submission.document.source_event_id);
  assert.equal(receipt.evidence_ref, submission.document.source_event_id);
  const recoveredAction = await context.request.get(actionPath);
  assert.equal(recoveredAction.status(), 200, await recoveredAction.text());
  assert.deepEqual(await recoveredAction.json(), {
    action_id: original.request_id,
    version: "3",
    status: "Verified",
    source_state: submission.document.state,
    source_version: submission.document.source_version,
    receipt_refs: [receipt.evidence_ref],
    reconciliation_job_id: null,
  });
  assert.equal(
    resolution.resolution_ref,
    `${sourceRef}/receipts/${receipt.evidence_id}`,
  );
  const result = await context.request.get(
    `${origin}/api/v1/results/${resolution.result_ref}`,
  );
  assert.equal(result.status(), 200);
  assert.deepEqual((await result.json()).content.receipt_refs, [
    receipt.evidence_ref,
  ]);
  t.diagnostic("L17 已通过原业务查询确认同一请求的回执");
  await page.getByRole("link", { name: "查看原请求回执" }).click();
  await page.getByRole("link", { name: "查看回执证据" }).click();
  await page.getByRole("heading", { name: "证据完整性检查" }).waitFor();
  await page
    .getByText(receipt.source_event_id, { exact: true })
    .first()
    .waitFor();
  await page.reload();
  await page
    .getByText(receipt.source_event_id, { exact: true })
    .first()
    .waitFor();
  const persistedEvidence = await context.request.get(
    `${origin}/api/v1/fulfillment/submissions/${original.request_id}/evidence`,
  );
  assert.equal(persistedEvidence.status(), 200);
  assert.deepEqual(await persistedEvidence.json(), receipt);
  const countsAfter = await control("fulfillment_source_state", {
    text: "normal",
  });
  assert.equal(countsAfter.submissions - countsBefore.submissions, 1);
  assert.equal(countsAfter.lookups - countsBefore.lookups, 2);
  const fulfillmentResponse = await post("/api/v1/fulfillment/fulfillments", {
    document_number: submission.document.document_number,
    warehouse: "广州中心仓",
    ordered_quantity: submission.quantity,
    responsible_id: preflight.approver_id,
    responsible_name: preflight.approver_name,
    source_system: submission.document.source_system,
  });
  assert.equal(fulfillmentResponse.status(), 201);
  const fulfillment = await fulfillmentResponse.json();
  assert.equal(fulfillment.request_id, submission.request_id);
  await page.goto(`${origin}/#/L17?run=${run_id}&wait=${wait.wait_id}`);
  const table = page.getByRole("table");
  await table.getByText(new RegExp(submission.sku)).waitFor();
  await table.getByText(new RegExp(submission.store_name)).waitFor();
  await page
    .getByText(submission.document.document_number, { exact: true })
    .waitFor();
  const execution = page.getByRole("link", { name: "查看原请求回执" });
  const delivery = page.getByRole("link", { name: "履约与差异" });
  assert.equal(
    await execution.getAttribute("href"),
    `#I08?request=${submission.request_id}`,
  );
  await execution.click();
  await page
    .getByRole("heading", { name: "单据执行记录", exact: true })
    .first()
    .waitFor();
  await page
    .getByText(submission.request_number, { exact: true })
    .first()
    .waitFor();
  await page.goBack();
  await delivery.click();
  await page
    .getByRole("heading", { name: "履约详情", exact: true })
    .first()
    .waitFor();
  await page
    .getByText(submission.document.document_number, { exact: true })
    .first()
    .waitFor();

  const otherRun = await control("new_run");
  const wrongRun = await post(submitPath, { ...submitInput, run_ref: otherRun.run_id });
  assert.equal(wrongRun.status(), 409);
  assert.equal((await wrongRun.json()).code, "SUBMISSION_RUN_UNAVAILABLE");
  assert.equal(
    (await control("fulfillment_source_state")).submissions - countsBefore.submissions,
    1,
  );
  await control("revoke_fulfillment_submission_read");
  const denied = await context.request.get(
    `${origin}/api/v1/fulfillment/submissions/${submission.request_id}`,
  );
  assert.equal(denied.status(), 403);
  await page.goto(`${origin}/#/L17?run=${run_id}&wait=${wait.wait_id}`);
  await page.reload();
  await page
    .getByText("当前没有原业务请求读取权限。", { exact: true })
    .waitFor();
  await page
    .getByRole("button", { name: "查询原请求回执", exact: true })
    .waitFor();
  assert.equal(await page.getByRole("link", { name: "履约与差异" }).count(), 0);
  assert.equal(
    await page
      .getByText(submission.document.document_number, { exact: true })
      .count(),
    0,
  );
});

test("FR12 L17 查询、回读并核验原写入", async (t) => {
  const { origin, control, context, page, originalWrite } =
    await openRuntimeSession(t);
  const submit = page.getByRole("button", {
    name: "查询原请求回执",
    exact: true,
  });
  const reason = page.getByRole("textbox", { name: "处理依据", exact: true });
  const evidence = page.getByRole("heading", { name: "关联证据" });
  const basis = "核对来源系统保存的原请求及处理结果";
  async function openAfterGrant(hash) {
    await page.goto(`${origin}/${hash}`);
    // 新建模拟任务同时登记新权限，重新加载会话后操作当前表单。
    await page.reload({ waitUntil: "domcontentloaded" });
  }
  async function lookup(write, { twice = false } = {}) {
    await page
      .locator(".recovery-layout")
      .getByText(write.source_ref, { exact: true })
      .waitFor();
    await reason.fill(basis);
    assert.equal(await reason.inputValue(), basis);
    const posted = page.waitForResponse(
      (response) =>
        response.url().endsWith(write.lookup) &&
        response.request().method() === "POST",
    );
    if (twice) {
      await submit.evaluate((button) => {
        button.click();
        button.click();
      });
    } else await submit.click();
    const response = await posted;
    assert.equal(response.status(), 200);
    return response.json();
  }

  const first = await originalWrite();
  await page.goto(`${origin}/#/R02?run=${first.run_id}`);
  await page.getByRole("link", { name: "核查原请求回执", exact: true }).click();
  await page.getByText(first.source_ref, { exact: true }).waitFor();
  await page
    .locator(".recovery-layout")
    .getByText(first.object_id, { exact: true })
    .waitFor();
  await page.getByRole("link", { name: "核查此对象", exact: true }).click();
  await page.waitForURL(new RegExp(`wait=${first.wait_id}$`));
  await evidence.waitFor();
  for (const [width, height, columns] of [
    [1440, 1000, 2],
    [420, 720, 1],
  ]) {
    await page.setViewportSize({ width, height });
    const actual = await page
      .locator(".recovery-layout")
      .evaluate(
        (element) =>
          globalThis.getComputedStyle(element).gridTemplateColumns.split(" ")
            .length,
      );
    assert.equal(actual, columns);
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  const pending = await lookup(first, { twice: true });
  assert.equal(pending.run_version, first.version);
  assert.equal(pending.status, "Unknown");
  assert.equal(pending.result_ref, null);
  await page
    .getByText("来源尚未提供确定回执，原请求仍待核查。", { exact: true })
    .waitFor();
  assert.equal((await control("original_write_query_count")).count, 1);
  const source = await control("publish_original_write_receipt", {
    text: "Succeeded",
  });
  const verified = await lookup(first);
  assert.equal(verified.status, "Succeeded");
  assert.equal(verified.run_state, "Succeeded");
  assert.equal(verified.resolution_ref, source.resolution_ref);
  assert.equal(verified.result_ref, source.result_ref);
  await page.getByText(source.resolution_ref, { exact: true }).waitFor();
  await page.reload();
  await page.getByText(source.resolution_ref, { exact: true }).waitFor();
  assert.equal(await reason.inputValue(), basis);
  assert.equal(await submit.isDisabled(), true);
  const evidencePath = `/api/v1/results/${source.result_ref}`;
  const read = page.waitForResponse((response) =>
    response.url().endsWith(evidencePath),
  );
  await page.getByRole("button", { name: "读取回执内容", exact: true }).click();
  assert.equal((await read).status(), 200);
  await page.getByRole("link", { name: "返回当前任务", exact: true }).click();
  await page.getByRole("heading", { name: "任务详情", exact: true }).waitFor();
  assert.equal((await control("original_write_query_count")).count, 2);
  const statusResponse = page.waitForResponse((response) =>
    response.url().endsWith(`${first.run}/status-check`),
  );
  await page
    .getByRole("link", { name: "核查状态", exact: true })
    .first()
    .click();
  const status = await (await statusResponse).json();
  assert.equal(status.run.run_id, first.run_id);
  assert.equal(status.run.execution_state, "Succeeded");
  assert.deepEqual(
    status.checks.map((check) => check.name),
    ["运行状态", "业务状态", "计量状态", "审计状态"],
  );
  assert.equal(status.checks[2].evidence_ref, null);
  assert.equal(status.checks[3].evidence_ref, null);
  for (const heading of ["四项状态依据", "关联成果", "处理进度", "关联记录"])
    await page.getByRole("heading", { name: heading, exact: true }).waitFor();
  assert.equal(await page.getByRole("heading", { level: 1 }).count(), 1);
  await page.getByText("当前快照尚无审计证据", { exact: true }).waitFor();

  const unexecuted = await originalWrite();
  await control("publish_original_write_receipt", { text: "NotExecuted" });
  await openAfterGrant(unexecuted.detail);
  const closed = await lookup(unexecuted);
  assert.equal(closed.status, "NotExecuted");
  assert.equal(closed.safe_retry_approval_ref, null);
  assert.equal(closed.run_state, "Failed");

  const late = await originalWrite();
  await openAfterGrant(`#/R04?run=${late.run_id}`);
  await page
    .getByLabel("处理依据", { exact: true })
    .fill("停止原任务的后续执行");
  const cancelled = page.waitForResponse(
    (response) =>
      response.url().endsWith(`${late.run}/cancel`) &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  const stopped = await (await cancelled).json();
  assert.equal(stopped.run.execution_state, "Cancelled");
  await control("publish_original_write_receipt", { text: "Succeeded" });
  await page.goto(`${origin}/${late.detail}`);
  const lateResult = await lookup(late);
  assert.equal(lateResult.status, "Succeeded");
  assert.equal(lateResult.late, true);
  assert.equal(lateResult.run_version, stopped.run.version);
  await page
    .getByText("原写入已确认成功，已登记迟到回执", { exact: true })
    .waitFor();

  const denied = await originalWrite();
  const previousCount = (await control("original_write_query_count")).count;
  await openAfterGrant(denied.detail);
  await reason.fill(basis);
  await control("revoke_original_write", { text: denied.wait_id });
  const rejected = page.waitForResponse(
    (response) =>
      response.url().endsWith(denied.lookup) &&
      response.request().method() === "POST",
  );
  await submit.click();
  assert.equal((await rejected).status(), 403);
  await page
    .getByRole("alert")
    .filter({ hasText: "当前没有原请求核查权限" })
    .waitFor();
  await page
    .getByText(denied.source_ref, { exact: true })
    .waitFor({ state: "hidden" });
  assert.equal(
    (await context.request.get(`${origin}${denied.lookup}`)).status(),
    403,
  );
  assert.equal(
    (await control("original_write_query_count")).count,
    previousCount,
  );
});

test("FR12 L17 撤权后显示核查权限提示并隐藏原请求", async (t) => {
  const { origin, control, context, page, originalWrite } = await openRuntimeSession(t);
  const write = await originalWrite();
  const previousCount = (await control("original_write_query_count")).count;
  await page.goto(`${origin}/${write.detail}`);
  await page.locator(".recovery-layout").getByText(write.source_ref, { exact: true }).waitFor();
  await page.getByRole("textbox", { name: "处理依据", exact: true }).fill("核验原请求的访问范围");
  await control("revoke_original_write", { text: write.wait_id });
  const response = page.waitForResponse(request =>
    request.url().endsWith(write.lookup) && request.request().method() === "POST");
  await page.getByRole("button", { name: "查询原请求回执", exact: true }).click();
  assert.equal((await response).status(), 403);
  await page.getByRole("alert").filter({ hasText: "当前没有原请求核查权限" }).waitFor();
  await page.getByText(write.source_ref, { exact: true }).waitFor({ state: "hidden" });
  assert.equal((await context.request.get(`${origin}${write.lookup}`)).status(), 403);
  assert.equal((await control("original_write_query_count")).count, previousCount);
});

test("FR13 R07 读取和刷新原 Run 的审计证据", async (t) => {
  const { origin, control, page, originalWrite } = await openRuntimeSession(t);
  const write = await originalWrite();
  const source = await control("publish_original_write_receipt", {
    text: "Succeeded",
  });
  await page.goto(`${origin}/${write.detail}`);
  await page
    .getByRole("textbox", { name: "处理依据", exact: true })
    .fill("核对来源系统保存的原请求及处理结果");
  await page
    .getByRole("button", { name: "查询原请求回执", exact: true })
    .click();
  await page.getByText(source.resolution_ref, { exact: true }).waitFor();
  await page.getByRole("link", { name: "返回当前任务", exact: true }).click();

  const auditPath = `${write.run}/audit`;
  const auditDenied = page.waitForResponse((response) =>
    response.url().endsWith(auditPath),
  );
  await page.getByRole("link", { name: "查看审计证据", exact: true }).click();
  assert.equal((await auditDenied).status(), 403);
  await page.getByRole("alert").waitFor();
  assert.equal(
    await page.getByRole("heading", { name: "审计事件" }).count(),
    0,
  );

  const event = await control("record_run_audit");
  assert.equal(event.evidence_ref, source.resolution_ref);
  await page.goto(`${origin}/${write.detail}`);
  const auditRead = page.waitForResponse((response) =>
    response.url().endsWith(auditPath),
  );
  await page.getByRole("link", { name: "任务审计记录", exact: true }).click();
  assert.equal((await auditRead).status(), 200);
  await page.getByRole("heading", { name: "审计事件", exact: true }).waitFor();
  const timeline = page.locator(".timeline");
  await timeline.getByText("原请求回执确认", { exact: true }).waitFor();
  await timeline.getByText(source.resolution_ref, { exact: true }).waitFor();
  assert.match(await timeline.textContent(), new RegExp(event.event_id));
  assert.equal(await page.getByRole("heading", { level: 1 }).count(), 1);
  for (const [width, height] of [
    [1440, 1000],
    [420, 720],
  ]) {
    await page.setViewportSize({ width, height });
    const layout = await page.locator(".state-strip").evaluate((element) => {
      const style = globalThis.getComputedStyle(element);
      return [style.display, style.flexWrap];
    });
    assert.deepEqual(layout, ["flex", "wrap"]);
  }
  await page.reload();
  await timeline.getByText(source.resolution_ref, { exact: true }).waitFor();
  await page
    .locator(".page-head")
    .getByRole("link", { name: "返回上一级或来源列表" })
    .click();
  await page.waitForURL(
    new RegExp(`#/?L17\\?run=${write.run_id}&wait=${write.wait_id}$`),
  );
});
