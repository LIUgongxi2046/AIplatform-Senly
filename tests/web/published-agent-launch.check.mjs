import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { readFile, rename, writeFile } from "node:fs/promises";
import process from "node:process";
import test from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { chromium } from "playwright";

test("发布工作流在执行进程中断后使用原等待和决定", { timeout: 270000 }, async (t) => {
  const config = JSON.parse(await readFile(process.env.SENLY_PUBLISHED_AGENT_CONFIG, "utf8"));
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(config.cookies);
  const page = await context.newPage();
  const triggerRoute = `${config.origin}#/F08?${new URLSearchParams({
    project: config.project_id,
    application: config.application_id,
  })}`;
  await page.goto(triggerRoute);
  const registrations = page.getByRole("table", { name: "已登记配置" });
  const released = registrations.getByRole("row").filter({ hasText: "已发布" });
  const pending = registrations.getByRole("row").filter({ hasText: "待发布" });
  await released.filter({ hasText: "SIMULATED 资料更新" }).waitFor();
  assert.equal(await released.count(), 3);
  assert.equal(await pending.count(), 3);
  await released.getByRole("button", { name: "SIMULATED 日报计划" }).click();
  assert.equal(await page.getByLabel("Cron", { exact: true }).inputValue(), "0 9 * * 1-5");
  assert.equal(await page.getByLabel("Cron", { exact: true }).isDisabled(), true);
  await page.getByRole("button", { name: "编辑草稿" }).click();
  assert.equal(await page.getByLabel("Cron", { exact: true }).inputValue(), "15 10 * * 1-5");
  assert.equal(await page.getByLabel("Cron", { exact: true }).isEnabled(), true);
  await released.getByRole("button", { name: "SIMULATED 审批回执" }).click();
  assert.equal(await page.getByLabel("Webhook路径").inputValue(), "/hooks/daily-approval");
  assert.equal(await page.getByLabel("认证", { exact: true }).inputValue(), "report_credential");
  await page.reload();
  await released.getByRole("button", { name: "SIMULATED 资料更新" }).click();
  assert.equal(await page.getByLabel("事件", { exact: true }).inputValue(), "资料更新");
  assert.equal(await page.getByLabel("认证", { exact: true }).inputValue(), "plugin_credential");
  assert.equal(await page.getByLabel("状态", { exact: true }).inputValue(), "false");
  await page.goto(`${config.origin}#/A01`);
  const search = page.getByRole("searchbox", { name: "搜索智能体或业务系统" });
  await search.fill("SIMULATED 无匹配的日报");
  await page.getByRole("heading", { name: "没有找到匹配的智能体" }).waitFor();
  await page.getByRole("button", { name: "清除筛选" }).click();
  await search.fill(config.name);
  const card = page.locator(".product-agent-card", { hasText: config.name });
  await card.getByText(`修订 ${config.revision}`, { exact: false }).first().waitFor();
  assert.equal(await page.getByRole("heading", { name: "智能体中心", exact: true }).count(), 1);
  assert.equal(await page.locator(".product-agent-grid").evaluate((node) => getComputedStyle(node).display), "grid");
  await page.setViewportSize({ width: 420, height: 720 });
  assert.equal(await page.locator(".product-agent-grid").evaluate(
    (node) => getComputedStyle(node).gridTemplateColumns.trim().split(/\s+/).length,
  ), 1);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await card.getByRole("link", { name: "查看管理详情 →" }).click();
  await page.getByRole("heading", { name: config.name, exact: true }).waitFor();
  assert.equal(new URLSearchParams(page.url().split("?")[1]).get("agent"), config.application_id);
  await page.getByRole("button", { name: "运行记录", exact: true }).click();
  await page.getByRole("heading", { name: "运行记录", exact: true }).waitFor();
  await page.getByRole("button", { name: "概览", exact: true }).click();
  const launchLink = page.getByRole("link", { name: "开始处理", exact: true });
  const launchUrl = await launchLink.evaluate((link) => link.href);
  await launchLink.click();
  await page.getByRole("heading", { name: `使用${config.name}` }).waitFor();
  await page.getByRole("button", { name: "查看资料" }).click();
  const schema = JSON.parse(await page.getByLabel("当前发布的输入 Schema").textContent());
  assert.deepEqual(schema.required, ["day"]);
  assert.equal(schema.properties.day.format, "date");
  const runs = (response) => new URL(response.url()).pathname === "/api/v1/runs" &&
    response.request().method() === "POST";
  await page.getByRole("textbox", { name: "问题", exact: true }).fill("生成经营日报");
  const input = page.getByRole("textbox", { name: "任务变量（JSON）" });
  await input.fill('{"day":"Invalid date"}');
  const rejected = page.waitForResponse(runs);
  await page.getByRole("button", { name: "发送问题" }).click();
  assert.equal((await rejected).status(), 422);
  await input.fill('{"day":"2026-11-25"}');
  const accepted = page.waitForResponse(runs);
  await page.getByRole("button", { name: "发送问题" }).click();
  const response = await accepted;
  assert.equal(response.status(), 202, await response.text());
  const inputRequest = response.request().postDataJSON();
  assert.equal(inputRequest.application_id, config.application_id);
  assert.equal(inputRequest.manifest_id, config.manifest_id);
  assert.deepEqual(inputRequest.input.variables, { day: "2026-11-25" });
  const run = await response.json();
  assert.equal(run.manifest_id, config.manifest_id);
  assert.equal(run.execution_state, "Running");
  const acceptedPath = `${config.accepted_path}.pending`;
  await writeFile(acceptedPath, JSON.stringify({ run_id: run.run_id }), {
    mode: 0o600,
    flag: "wx",
  });
  await rename(acceptedPath, config.accepted_path);
  const receipt = page.getByRole("status", { name: "任务受理回执" });
  await receipt.getByText(run.run_id, { exact: false }).waitFor();
  await receipt.getByRole("link", { name: "查看任务详情" }).click();
  await page.waitForURL(new RegExp(`R02\\?run=${run.run_id}$`));
  await page.getByRole("heading", { name: "任务详情", exact: true }).waitFor();
  await page.getByText("执行：等待人工处理", { exact: true }).waitFor();
  const runPath = new URL(`/api/v1/runs/${run.run_id}`, config.origin);
  const visible = await context.request.get(runPath.toString());
  assert.equal(visible.status(), 200, await visible.text());
  assert.equal((await visible.json()).run_id, run.run_id);
  const waitResponse = await context.request.get(`${runPath}/waits`);
  assert.equal(waitResponse.status(), 200, await waitResponse.text());
  const [wait] = (await waitResponse.json()).items;
  assert.equal(wait.run_id, run.run_id);
  assert.equal(wait.status, "Pending");
  const decisionPath = `/api/v1/waits/${wait.wait_id}/decisions`;
  const outsider = await browser.newContext({ ignoreHTTPSErrors: true });
  t.after(() => outsider.close());
  await outsider.addCookies(config.unassigned_cookies);
  const releaseUrl = new URL(`/api/v1/applications/${config.application_id}?published=true`, config.origin);
  assert.equal((await outsider.request.get(releaseUrl.toString())).status(), 403);
  assert.equal((await outsider.request.get(runPath.toString())).status(), 403);
  const csrf = config.unassigned_cookies.find((cookie) => cookie.name === "senly_csrf");
  const outsiderDecision = await outsider.request.post(new URL(decisionPath, config.origin).toString(), {
    headers: {
      Origin: new URL(config.origin).origin,
      "X-CSRF-Token": csrf.value,
      "Idempotency-Key": crypto.randomUUID(),
    },
    data: {
      decision: { kind: "APPROVE" },
      expected_version: wait.version,
      parameter_hash: wait.parameter_hash,
      evidence_refs: [],
    },
  });
  assert.equal(outsiderDecision.status(), 403, await outsiderDecision.text());

  const project = new URLSearchParams({ project: config.project_id, application: config.application_id });
  const route = (name) => `${config.origin}#/${name}?${project}`;
  const modelDirectoryRequests = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/v1/models") modelDirectoryRequests.push(request);
  });
  await page.goto(route("F09"));
  await page.getByRole("link", { name: "查看运行与人工记录" }).click();
  const selected = page.getByRole("table", { name: "流程运行记录" })
    .getByRole("row").filter({ hasText: run.run_id });
  await selected.getByRole("link", { name: "查看本次记录" }).click();
  const current = page.getByRole("region", { name: "当前运行记录" });
  await current.getByRole("link", { name: "处理人工任务" }).click();
  await page.getByRole("heading", { name: "人工处理", exact: true }).waitFor();
  assert.equal(modelDirectoryRequests.length, 0);
  const reviewDeadline = Date.now() + 125_000;
  while (!existsSync(config.review_ready_path) && Date.now() < reviewDeadline) {
    await delay(100);
  }
  assert.ok(existsSync(config.review_ready_path), "原等待已保存，执行进程须停止后再提交决定");
  const decision = page.waitForResponse((item) =>
    new URL(item.url()).pathname === decisionPath && item.request().method() === "POST",
  );
  await page.getByRole("button", { name: "确认处理" }).click();
  const saved = await decision;
  assert.equal(saved.status(), 201, await saved.text());
  assert.equal(saved.request().postDataJSON().parameter_hash, wait.parameter_hash);
  const savedDecision = await saved.json();
  await page.getByText(savedDecision.decision_id, { exact: true }).waitFor();
  await page.getByRole("link", { name: "返回运行记录", exact: true }).click({ timeout: 8000 });
  await page.waitForURL(/#\/F10\?/);
  const { searchParams: returned } = new URL(page.url().split("#")[1], config.origin);
  assert.equal(returned.get("project"), config.project_id);
  assert.equal(returned.get("application"), config.application_id);
  assert.equal(returned.get("run"), run.run_id);
  await current.getByText(savedDecision.decision_id, { exact: true }).waitFor();
  assert.equal(await current.getByRole("link", { name: "处理人工任务" }).count(), 0);
  await page.reload();
  await current.getByText(savedDecision.decision_id, { exact: true }).waitFor();
  await current.getByRole("link", { name: "查看运行详情", exact: true }).click();
  const originalResult = page.waitForResponse((item) =>
    new URL(item.url()).pathname.startsWith("/api/v1/results/") && item.status() === 200,
  );
  await page.getByRole("link", { name: "业务任务详情", exact: true }).click();
  await page.waitForURL(new RegExp(`R02\\?run=${run.run_id}$`));
  const result = await originalResult;
  const original = await result.json();
  assert.deepEqual(original.content.workflow.output, { day: "2026-11-25" });
  const final = page.getByRole("region", { name: "最终结果" });
  assert.deepEqual(JSON.parse(await final.locator("pre").textContent()), { day: "2026-11-25" });
  await page.getByText("执行：已完成", { exact: true }).waitFor();
  assert.equal((await outsider.request.get(result.url())).status(), 403);
  await page.reload();
  await page.getByText(`结果引用 ${original.result_ref}`, { exact: true }).waitFor();
  await page.goto(`${config.origin}#/R03?${new URLSearchParams({ run: run.run_id, wait: wait.wait_id })}`);
  await page.getByText(savedDecision.decision_id, { exact: true }).waitFor();
  await page.getByRole("link", { name: "返回任务详情", exact: true }).click();
  await page.waitForURL(new RegExp(`R02\\?run=${run.run_id}$`));
  await writeFile(config.receipt_path, JSON.stringify({
    run_id: run.run_id,
    wait_id: wait.wait_id,
    decision_ref: savedDecision.decision_id,
    result_ref: original.result_ref,
  }), { mode: 0o600, flag: "wx" });

  await page.goto(launchUrl);
  await page.getByRole("textbox", { name: "问题", exact: true }).fill("继续核对经营日报");
  await input.fill('{"day":"2026-11-26"}');
  const second = page.waitForResponse(runs);
  await page.getByRole("button", { name: "发送问题" }).click();
  const submitted = await second;
  assert.equal(submitted.status(), 202, await submitted.text());
  const source = await submitted.json();
  await receipt.getByText(source.run_id, { exact: false }).waitFor();
  await receipt.getByRole("link", { name: "查看任务详情" }).click();
  await page.getByText("执行：等待人工处理", { exact: true }).waitFor();
  await page.getByRole("link", { name: "处理任务", exact: true }).click();
  await page.getByRole("link", { name: "取消与恢复", exact: true }).click();
  const sourceUrl = new URL(`/api/v1/runs/${source.run_id}`, config.origin);
  const cancelled = page.waitForResponse((item) => item.url() === `${sourceUrl}/cancel`);
  await page.getByLabel("处理依据", { exact: true }).fill("停止原任务并保留已核验步骤");
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  const cancelReceipt = await cancelled;
  assert.equal(cancelReceipt.status(), 200, await cancelReceipt.text());
  const cancelledRun = (await cancelReceipt.json()).run;
  assert.equal(cancelledRun.execution_state, "Cancelled");

  await page.goto(route("F10"));
  const history = page.getByRole("table", { name: "流程运行记录" });
  await history.getByRole("row").filter({ hasText: source.run_id })
    .getByRole("link", { name: "查看本次记录" }).click();
  await current.getByRole("link", { name: "创建关联的新 Run" }).click();
  for (const [width, height, columns] of [[1440, 1000, 2], [420, 720, 1]]) {
    await page.setViewportSize({ width, height });
    assert.equal(await page.locator(".configuration.section-space").evaluate((node) =>
      getComputedStyle(node).gridTemplateColumns.trim().split(/\s+/).length), columns);
    assert.equal(await page.getByRole("heading", { name: "取消与恢复", exact: true }).count(), 1);
    assert.equal(await page.getByRole("navigation", { name: "当前模块功能" }).count(), 1);
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  const continued = page.waitForResponse((item) =>
    item.url() === `${sourceUrl}/continuations` && item.request().method() === "POST",
  );
  await page.getByLabel("处理依据", { exact: true }).fill("完成原日报的人工确认和交付");
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  const linked = await continued;
  assert.equal(linked.status(), 202, await linked.text());
  const child = await linked.json();
  assert.equal(child.resumed_from_run_id, source.run_id);
  assert.equal(child.manifest_id, source.manifest_id);
  assert.equal(child.initiator_id, source.initiator_id);
  assert.notEqual(child.run_id, source.run_id);
  await page.getByText(child.run_id, { exact: true }).waitFor();
  await page.reload();
  await page.getByText(child.run_id, { exact: true }).waitFor();
  assert.equal((await outsider.request.get(`${sourceUrl}/continuations`)).status(), 403);

  const childUrl = new URL(`/api/v1/runs/${child.run_id}`, config.origin);
  const childWaitDeadline = Date.now() + 20_000;
  let childState = child.execution_state;
  while (childState === "Running" && Date.now() < childWaitDeadline) {
    const snapshot = await context.request.get(childUrl.toString());
    assert.equal(snapshot.status(), 200, await snapshot.text());
    childState = (await snapshot.json()).execution_state;
    if (childState === "Running") await delay(100);
  }
  assert.equal(childState, "WaitingHuman");
  await page.goto(route("F10"));
  await history.getByRole("row").filter({ hasText: child.run_id })
    .getByRole("link", { name: "查看本次记录" }).click();
  await current.getByRole("link", { name: "处理人工任务" }).click();
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  await page.getByRole("link", { name: "返回运行记录", exact: true }).click();
  await current.getByRole("link", { name: "查看运行详情", exact: true }).click();
  const childResult = page.waitForResponse((item) =>
    new URL(item.url()).pathname.startsWith("/api/v1/results/") && item.status() === 200,
  );
  await page.getByRole("link", { name: "业务任务详情", exact: true }).click();
  const output = await (await childResult).json();
  const sourceSteps = await (await context.request.get(`${sourceUrl}/steps`)).json();
  const sourceStart = sourceSteps.items.find((step) => step.node_key === "start");
  const childStart = output.content.workflow.steps.find((step) => step.node_id === "start");
  assert.deepEqual(output.content.workflow.output, { day: "2026-11-26" });
  assert.equal(childStart.state, "Skipped");
  assert.equal(childStart.result_ref, sourceStart.result_ref);
  const unchanged = await (await context.request.get(sourceUrl.toString())).json();
  assert.equal(unchanged.version, cancelledRun.version);
  assert.equal(unchanged.execution_state, "Cancelled");
  await writeFile(config.continuation_path, JSON.stringify({
    original_run_id: source.run_id, resumed_run_id: child.run_id,
    inherited_result_ref: sourceStart.result_ref, final_result_ref: output.result_ref,
  }), { mode: 0o600, flag: "wx" });

  const applicationUrl = new URL(`/api/v1/applications/${config.application_id}`, config.origin);
  const workflow = await context.request.get(`${applicationUrl}/workflow`);
  assert.equal(workflow.status(), 200, await workflow.text());
  const revision = (await workflow.json()).application_revision;
  const debugCsrf = config.cookies.find((cookie) => cookie.name === "senly_csrf");
  const debugHeaders = { Origin: new URL(config.origin).origin, "X-CSRF-Token": debugCsrf.value };
  const debug = await context.request.post(`${applicationUrl}/debug-runs`, {
    headers: { ...debugHeaders, "Idempotency-Key": crypto.randomUUID() },
    data: {
      application_revision: revision, scope: "workflow", scenario: "standard",
      input: { day: "2026-11-27" }, deadline_at: new Date(Date.now() + 300_000).toISOString(),
    },
  });
  assert.equal(debug.status(), 201, await debug.text());
  const startedDebug = await debug.json();
  assert.equal(startedDebug.execution_state, "WaitingHuman");
  const debugUrl = new URL(`/api/v1/runs/${startedDebug.run_id}`, config.origin);
  const debugSnapshot = await context.request.get(debugUrl.toString());
  assert.equal(debugSnapshot.status(), 200, await debugSnapshot.text());
  const cancelledDebug = await context.request.post(`${debugUrl}/cancel`, {
    headers: { ...debugHeaders, "Idempotency-Key": crypto.randomUUID() },
    data: { expected_version: (await debugSnapshot.json()).version, reason: "保留原调试节点结果" },
  });
  assert.equal(cancelledDebug.status(), 200, await cancelledDebug.text());
  assert.equal((await cancelledDebug.json()).run.execution_state, "Cancelled");

  await page.goto(route("F10"));
  await history.getByRole("row").filter({ hasText: startedDebug.run_id })
    .getByRole("link", { name: "查看本次记录" }).click();
  await current.getByRole("link", { name: "创建关联的新 Run" }).click();
  const continuedDebug = page.waitForResponse((item) =>
    item.url() === `${debugUrl}/continuations` && item.request().method() === "POST",
  );
  await page.getByLabel("处理依据", { exact: true }).fill("继续核验固定调试修订");
  await page.getByRole("button", { name: "确认处理", exact: true }).click();
  const childDebug = await continuedDebug;
  assert.equal(childDebug.status(), 202, await childDebug.text());
  const debugRun = await childDebug.json();
  assert.equal(debugRun.execution_state, "WaitingHuman");
  assert.equal(debugRun.resumed_from_run_id, startedDebug.run_id);
  await page.getByRole("link", { name: "查看关联调试", exact: true }).click();
  await page.waitForURL((url) => new URLSearchParams(url.hash.split("?")[1]).get("devrun") === debugRun.run_id);
  await current.getByText(debugRun.run_id, { exact: true }).waitFor();
  await current.getByText(startedDebug.report.workflow.revision_ref, { exact: true }).waitFor();
  await page.reload();
  await current.getByRole("link", { name: "处理人工任务", exact: true }).waitFor();
  const debugQuery = `${applicationUrl}/debug-runs?run_id=${debugRun.run_id}`;
  const did = await context.request.get(debugQuery);
  assert.equal(did.status(), 200, await did.text());
  const [ownedDebug] = (await did.json()).items;
  const predecessor = startedDebug.report.workflow.steps.find((step) => step.node_id === "start");
  const inherited = ownedDebug.report.workflow.steps.find((step) => step.node_id === "start");
  assert.equal(ownedDebug.session_id, startedDebug.session_id);
  assert.equal(inherited.result_ref, predecessor.result_ref);
  assert.equal(inherited.state, "Skipped");
  assert.equal((await outsider.request.get(debugQuery)).status(), 403);
  await writeFile(config.debug_continuation_path, JSON.stringify({
    original_run_id: startedDebug.run_id, resumed_run_id: debugRun.run_id,
    inherited_result_ref: inherited.result_ref, original_revision: revision,
    current_state: debugRun.execution_state,
  }), { mode: 0o600, flag: "wx" });

  const legacy = config.legacy_debug;
  const legacyUrl = new URL(`/api/v1/runs/${legacy.run_id}`, config.origin);
  await page.goto(route("F10"));
  await history.getByRole("row").filter({ hasText: legacy.run_id })
    .getByRole("link", { name: "查看本次记录" }).click();
  const legacyStart = current.locator("details.trace-node").filter({ hasText: legacy.start_ref });
  await legacyStart.locator("summary").click();
  await legacyStart.getByText(legacy.start_ref, { exact: false }).waitFor();
  const legacyRead = page.waitForResponse((item) =>
    item.url() === `${legacyUrl}/continuations` && item.request().method() === "GET",
  );
  await current.getByRole("link", { name: "创建关联的新 Run" }).click();
  const unavailable = await legacyRead;
  assert.equal(unavailable.status(), 409, await unavailable.text());
  const explanation = await unavailable.json();
  assert.equal(explanation.code, "DEBUG_CONTINUATION_EVIDENCE_UNAVAILABLE");
  assert.match(explanation.message, /原调试未保存固定工作流执行依据/);
  await page.getByRole("heading", { name: "取消与恢复", exact: true }).waitFor();
  const detail = page.getByRole("alert").getByText(explanation.message, { exact: true });
  await detail.waitFor();
  assert.equal(await page.getByRole("button", { name: "确认处理", exact: true }).count(), 0);
  assert.equal(await page.locator("#biz-run-action").count(), 0);
  const viewports = [];
  for (const [width, height, columns] of [[1440, 1000, 2], [420, 720, 1]]) {
    await page.setViewportSize({ width, height });
    const observed = await page.locator(".configuration.section-space").evaluate((node) =>
      getComputedStyle(node).gridTemplateColumns.trim().split(/\s+/).length);
    assert.equal(observed, columns);
    assert.equal(await detail.isVisible(), true);
    assert.equal(await page.getByRole("heading", { name: "取消与恢复", exact: true }).count(), 1);
    assert.equal(await page.getByRole("navigation", { name: "当前模块功能" }).count(), 1);
    viewports.push({ width, height, columns: observed });
  }
  await page.reload();
  await detail.waitFor();
  await page.getByRole("link", { name: "返回任务详情", exact: true }).click();
  await current.getByText(legacy.revision_ref, { exact: true }).waitFor();
  await legacyStart.locator("summary").click();
  await legacyStart.getByText(legacy.start_ref, { exact: false }).waitFor();
  const terminal = await context.request.get(legacyUrl.toString());
  assert.equal(terminal.status(), 200, await terminal.text());
  assert.equal((await terminal.json()).version, legacy.version);
  await writeFile(`${config.debug_continuation_path}.legacy`, JSON.stringify({
    ...legacy, code: explanation.code, viewports,
  }), { mode: 0o600, flag: "wx" });
});
