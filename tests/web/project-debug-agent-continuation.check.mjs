import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile, writeFile } from "node:fs/promises";
import test from "node:test";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("Agent 调试续接复用原轮次", { timeout: 180_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const { project, application, revision, node, variables, evidence } =
    JSON.parse(process.env.SENLY_AGENT_CONTINUATION);
  const origin = configuration.web_origin;
  const frontend = spawn(process.execPath, ["tests/web/runtime-server.mjs"], {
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
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(cookies);
  const page = await context.newPage();
  const route = (name) =>
    `${origin}/#/${name}?${new URLSearchParams({ project, application })}`;
  const debugPath = `/api/v1/applications/${application}/debug-runs`;
  const responseFor = (path, method) =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === path &&
        response.request().method() === method,
    );
  await page.goto(route("D03"));
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page
    .getByLabel("输入 JSON", { exact: true })
    .fill(JSON.stringify(variables));
  const started = responseFor(debugPath, "POST");
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const start = await started;
  assert.equal(start.status(), 201, await start.text());
  const original = await start.json();
  assert.equal(original.execution_state, "Failed");
  assert.equal(original.report.application_revision, revision);
  const originalStep = original.report.workflow.steps.find(
    (step) => step.node_id === node.id,
  );
  const originalCalls = originalStep.output.call_ids;
  assert.equal(originalCalls.length, 2);
  assert.equal(originalStep.output.send_state, "SendUnknown");
  const lastCall = originalCalls.at(-1);
  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
      original.run_id,
  );

  const current = page.getByRole("region", { name: "当前运行记录" });
  const history = page.getByRole("table", { name: "流程运行记录" });
  const openOriginal = async () => {
    await page.goto(route("F10"));
    await history
      .getByRole("row")
      .filter({ hasText: original.run_id })
      .getByRole("link", { name: "查看本次记录" })
      .click();
    await current.getByText(original.run_id, { exact: true }).waitFor();
  };
  const continuationPath = `/api/v1/runs/${original.run_id}/continuations`;
  const submit = async () => {
    await current.getByRole("link", { name: "创建关联的新 Run" }).click();
    await page
      .getByLabel("处理依据", { exact: true })
      .fill("核对原模型回执后继续调试");
    const result = responseFor(continuationPath, "POST");
    await page.getByRole("button", { name: "确认处理", exact: true }).click();
    return result;
  };
  await openOriginal();
  const blocked = await submit();
  assert.equal(blocked.status(), 409, await blocked.text());
  const error = await blocked.json();
  assert.equal(error.code, "DEBUG_CONTINUATION_RECEIPT_REQUIRED");
  assert.match(error.message, /原调用回执/);
  await page
    .getByRole("alert")
    .getByText(error.message, { exact: true })
    .waitFor();
  const request = blocked.request().postDataJSON();
  const empty = await context.request.get(`${origin}${continuationPath}`);
  assert.equal(empty.status(), 200, await empty.text());
  assert.equal(await empty.json(), null);
  await page.getByRole("link", { name: "返回任务详情", exact: true }).click();
  await current.getByRole("link", { name: "查看调试详情" }).click();
  const trace = page.getByRole("region", { name: "节点执行与变量" });
  await trace.getByRole("button", { name: node.title, exact: true }).click();
  const querying = responseFor(
    `${debugPath}/${original.run_id}/calls/${lastCall}/original-receipt`,
    "POST",
  );
  await trace.getByRole("button", { name: "查询原调用" }).click();
  const queried = await querying;
  assert.equal(queried.status(), 200, await queried.text());
  const receipt = await queried.json();
  assert.equal(receipt.call_id, lastCall);
  assert.equal(receipt.run_id, original.run_id);
  assert.equal(receipt.send_state, "Sent");
  assert.equal(receipt.actual_amount, "0.01000000");
  await trace.getByText("0.01000000 CNY", { exact: true }).waitFor();

  await openOriginal();
  const accepted = await submit();
  assert.equal(accepted.status(), 202, await accepted.text());
  const child = await accepted.json();
  assert.equal(child.execution_state, "Succeeded");
  assert.equal(child.resumed_from_run_id, original.run_id);
  await page.getByRole("link", { name: "查看关联调试" }).click();
  await current.getByText(child.run_id, { exact: true }).waitFor();
  await current
    .getByText(original.report.workflow.revision_ref, { exact: true })
    .waitFor();
  await current.getByRole("link", { name: "查看调试详情" }).click();
  await trace.getByRole("button", { name: node.title, exact: true }).click();
  const nodeOutput = trace
    .locator(".dev4-node-detail pre")
    .filter({ hasText: lastCall });
  const finalResult = page
    .getByRole("region", { name: "运行结果" })
    .locator("pre.dev4-code");
  const confirmRendered = async () => {
    const output = JSON.parse(await nodeOutput.innerText());
    assert.deepEqual(output.call_ids, originalCalls);
    assert.deepEqual(output.tools, originalStep.output.tools);
    assert.deepEqual(
      output.skill_revisions,
      originalStep.output.skill_revisions,
    );
    assert.deepEqual(JSON.parse(await finalResult.innerText()), {
      total: variables.total,
      accepted: true,
    });
    return output;
  };
  await confirmRendered();
  await page.reload();
  const rendered = await confirmRendered();
  const source = await context.request.get(
    `${origin}/api/v1/runs/${original.run_id}`,
  );
  assert.equal(source.status(), 200, await source.text());
  const sourceRun = await source.json();
  assert.equal(sourceRun.execution_state, "Failed");
  assert.equal(sourceRun.version, request.expected_version);

  const spanPath = `/api/v1/runs/${original.run_id}/spans`;
  const spans = await context.request.get(`${origin}${spanPath}`);
  assert.equal(spans.status(), 200);
  const originalSpans = (await spans.json()).items;
  const savedSpan = originalSpans.find((item) => item.call_id === lastCall);
  assert.equal(savedSpan.run_id, original.run_id);
  assert.equal(savedSpan.span_id, receipt.span_id);
  assert.equal(savedSpan.trace_id, receipt.trace_id);
  assert.equal(savedSpan.step_id, receipt.step_id);
  assert.deepEqual(
    originalSpans.map((item) => item.call_id),
    originalCalls,
  );

  const expectedSpan = new URLSearchParams({ span_id: savedSpan.span_id });
  const crossRun = await context.request.get(
    `${origin}/api/v1/runs/${child.run_id}/step-evidence?${expectedSpan}`,
  );
  assert.equal(crossRun.status(), 404);

  const tech = `${origin}/#/R09?${new URLSearchParams({ devrun: original.run_id, project })}`;
  await page.goto(tech);
  const spanLink = page.getByRole("link", {
    name: `Span ${savedSpan.span_id}`,
    exact: true,
  });
  const evidenceResponse = responseFor(
    `/api/v1/runs/${original.run_id}/step-evidence`,
    "GET",
  );
  await spanLink.click();
  const evidenceRecord = await evidenceResponse;
  assert.equal(evidenceRecord.status(), 200);
  const originalEvidence = await evidenceRecord.json();
  assert.deepEqual(originalEvidence.span, savedSpan);
  assert.equal(originalEvidence.step.step_id, savedSpan.step_id);
  assert.ok(originalEvidence.attempts.length > 0);
  const details = page.locator(".obs-node-detail");
  const columns = () =>
    details.evaluate(
      (element) =>
        getComputedStyle(element).gridTemplateColumns.split(" ").length,
    );
  await details
    .getByRole("heading", { name: "执行尝试", exact: true })
    .waitFor();
  assert.equal(await columns(), 2);
  await details.getByText(savedSpan.trace_id, { exact: true }).waitFor();
  await details.getByText(lastCall, { exact: true }).waitFor();
  await details.getByRole("link", { name: "查看调用费用" }).waitFor();
  const auditLink = await details
    .getByRole("link", { name: "审计证据" })
    .getAttribute("href");
  const auditScope = new URLSearchParams(auditLink.split("?")[1]);
  assert.equal(auditScope.get("run"), original.run_id);
  assert.equal(auditScope.get("step"), savedSpan.step_id);
  assert.equal(auditScope.get("span"), savedSpan.span_id);
  const deniedAudit = await context.request.get(
    `${origin}/api/v1/runs/${original.run_id}/audit?${new URLSearchParams({ step_id: savedSpan.step_id, span_id: savedSpan.span_id })}`,
  );
  assert.equal(deniedAudit.status(), 403);
  const spanUrl = page.url();
  await page.setViewportSize({ width: 420, height: 720 });
  await page.reload();
  await details.getByText(savedSpan.trace_id, { exact: true }).waitFor();
  assert.equal(page.url(), spanUrl);
  assert.equal(await columns(), 1);
  await page
    .getByRole("link", { name: "返回上一级或来源列表" })
    .first()
    .click();
  await spanLink.waitFor();
  assert.equal(
    new URLSearchParams(new URL(page.url()).hash.split("?")[1]).get("step"),
    savedSpan.step_id,
  );

  await page.goto(
    `${origin}/#/R05?${new URLSearchParams({ run: original.run_id })}`,
  );
  await spanLink.click();
  await details.getByText(savedSpan.trace_id, { exact: true }).waitFor();
  await page.getByRole("link", { name: "返回完整链路" }).first().click();
  await spanLink.waitFor();
  assert.equal(
    new URLSearchParams(new URL(page.url()).hash.split("?")[1]).get("step"),
    savedSpan.step_id,
  );
  await writeFile(
    evidence,
    JSON.stringify({
      source: original.run_id,
      linked: child.run_id,
      call_ids: rendered.call_ids,
      tools: rendered.tools,
      skills: rendered.skill_revisions ?? [],
      actual_amount: receipt.actual_amount,
      revision_ref: original.report.workflow.revision_ref,
      span: originalEvidence.span,
      attempt_count: originalEvidence.attempts.length,
    }),
    { flag: "wx", mode: 0o600 },
  );
});
