import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { readFile, rename, watch, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { execPath } from "node:process";
import test from "node:test";
import { URL, URLSearchParams } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("R01 筛选技术运行并从 R09 核对原记录", { timeout: 160_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const state = JSON.parse(await readFile(configuration.state_path, "utf8"));
  const seeded = await globalThis.fetch(`${backend}/__simulation/control`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Simulation-Control": fixture.control_secret,
    },
    body: JSON.stringify({ operation: "prepare_project_schemas" }),
  });
  assert.equal(seeded.status, 200, await seeded.clone().text());
  const source = await seeded.json();
  const server = spawn(execPath, ["tests/web/runtime-server.mjs"], {
    stdio: ["ignore", "pipe", "inherit"],
  });
  t.after(async () => {
    if (server.exitCode !== null || server.signalCode !== null) return;
    const stopped = once(server, "exit");
    server.kill();
    await stopped;
  });
  await Promise.race([
    once(server.stdout, "data"),
    once(server, "exit").then(() => {
      throw new Error("SIMULATED 网页服务没有启动");
    }),
  ]);
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  page.setDefaultTimeout(20_000);
  const selectWorkspace = async () => {
    await page.goto(`${origin}/#/L02`);
    for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const select = page.getByLabel(name);
      const expected = select.locator("option").nth(1);
      await expected.waitFor({ state: "attached" });
      await select.selectOption(await expected.getAttribute("value"));
    }
    const scoped = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        new URL(response.url()).pathname === "/api/v1/session/scope",
    );
    await page.getByRole("button", { name: "进入工作空间" }).click();
    const selected = await scoped;
    assert.equal(
      selected.status(),
      200,
      selected.ok() ? undefined : (await selected.json()).error?.code,
    );
    await page.waitForURL(/#\/(H01|W01)/);
  };
  await selectWorkspace();
  await page.getByLabel("工作台", { exact: true }).selectOption("developer");
  const project = new URLSearchParams({
    project: source.project_id,
    application: source.application_id,
  });
  await page.goto(`${origin}/#/D03?${project}`);
  await page.getByLabel("输入 JSON", { exact: true }).fill(
    JSON.stringify({
      store_code: "SIMULATED-R01",
    }),
  );
  const path = `/api/v1/applications/${source.application_id}/debug-runs`;
  const created = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      new URL(response.url()).pathname === path,
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const submitted = await created;
  assert.equal(submitted.status(), 201, await submitted.text());
  const original = await submitted.json();
  assert.equal(original.execution_state, "Succeeded");
  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("devrun") ===
      original.run_id,
  );

  const directory = "/api/v1/runtime/technical-runs";
  const initial = await context.request.get(
    `${origin}${directory}?${new URLSearchParams({
      project_id: source.project_id,
      kind: "debug",
    })}`,
  );
  assert.equal(initial.status(), 200, await initial.text());
  assert.deepEqual(
    (await initial.json()).items.map((item) => item.run_id),
    [original.run_id],
  );
  const filter = new URLSearchParams({
    project: source.project_id,
    kind: "debug",
  });
  await page.goto(`${origin}/#/R01?${filter}`);
  assert.equal(
    await page.getByLabel("工作台", { exact: true }).inputValue(),
    "developer",
  );
  const heading = page.getByRole("heading", {
    name: "技术运行列表 · 1 条",
    exact: true,
  });
  await heading.waitFor();
  const columns = (selector) =>
    page
      .locator(selector)
      .evaluate(
        (element) =>
          globalThis.getComputedStyle(element).gridTemplateColumns.split(" ")
            .length,
      );
  assert.equal(await columns(".dev7 .metric-grid"), 4);
  const search = page.getByLabel("搜索运行", { exact: true });
  const projectName = await page
    .getByLabel("切换项目", { exact: true })
    .locator("option:checked")
    .innerText();
  await search.fill(projectName);
  await page.getByLabel("执行状态", { exact: true }).selectOption("Succeeded");
  const query = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === directory &&
      url.searchParams.get("search") === projectName
    );
  });
  await page.getByRole("button", { name: "查询", exact: true }).click();
  const listed = await query;
  assert.equal(listed.status(), 200, await listed.text());
  const result = await listed.json();
  assert.deepEqual(result.summary, {
    total: "1",
    debug: "1",
    service: "0",
    failed: "0",
  });
  assert.deepEqual(
    result.items.map((item) => item.run_id),
    [original.run_id],
  );
  assert.equal(
    result.items[0].application_revision,
    original.report.application_revision,
  );
  assert.equal(result.items[0].project_id, source.project_id);
  assert.ok(result.items[0].elapsed_ms !== null);

  const directoryUrl = page.url();
  const details = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === `/api/v1/runs/${original.run_id}/technical` &&
      url.searchParams.get("project_id") === source.project_id
    );
  });
  await page
    .getByRole("row")
    .filter({ hasText: original.run_id })
    .getByRole("link", { name: "查看运行", exact: true })
    .click();
  const detail = await details;
  assert.equal(detail.status(), 200, await detail.text());
  const fixed = await detail.json();
  assert.equal(fixed.run.run_id, original.run_id);
  assert.equal(fixed.run.manifest_id, result.items[0].manifest_id);
  assert.equal(fixed.application_id, source.application_id);
  await page.getByRole("heading", { name: "技术运行详情", level: 1 }).waitFor();
  assert.equal(
    await page.getByRole("heading", { name: "技术运行详情", level: 1 }).count(),
    1,
  );
  await page
    .locator(".dev7-run-banner")
    .getByText(`草稿 r${original.report.application_revision}`, {
      exact: false,
    })
    .waitFor();

  const [originalStep] = fixed.steps;
  const evidence = page.locator("section.panel").filter({
    has: page.getByRole("heading", {
      name: `节点证据 · ${originalStep.node_key}`,
    }),
  });
  const nodeLink = page.getByRole("link", {
    name: "查看输入输出",
    exact: true,
  });
  await evidence
    .getByText("当前没有步骤结果读取权限", { exact: true })
    .waitFor();
  await nodeLink.click();
  await page.waitForURL(
    (url) =>
      new URLSearchParams(url.hash.split("?")[1]).get("step") ===
      originalStep.step_id,
  );
  const nodeUrl = page.url();
  const changeOutputGrant = async (operation) => {
    const changed = await globalThis.fetch(`${backend}/__simulation/control`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Simulation-Control": fixture.control_secret,
      },
      body: JSON.stringify({ operation, text: originalStep.step_id }),
    });
    assert.equal(changed.status, 200);
    await page.reload();
    await selectWorkspace();
    await page.goto(nodeUrl);
  };
  await changeOutputGrant("grant_step_output_read");
  const documents = evidence.locator("pre");
  await documents.nth(1).waitFor();
  assert.deepEqual(JSON.parse(await documents.first().textContent()), {
    store_code: "SIMULATED-R01",
  });
  assert.deepEqual(
    JSON.parse(await documents.nth(1).textContent()),
    original.report,
  );
  await page.reload();
  await documents.nth(1).waitFor();
  assert.equal(page.url(), nodeUrl);
  await changeOutputGrant("revoke_step_output_read");
  await evidence
    .getByText("当前没有步骤结果读取权限", { exact: true })
    .waitFor();
  assert.equal(await evidence.locator("pre").count(), 0);
  assert.equal(
    await page.getByRole("heading", { name: "运行快照" }).count(),
    1,
  );

  await page.setViewportSize({ width: 420, height: 720 });
  await page.reload();
  await page.getByRole("link", { name: "返回运行记录", exact: true }).click();
  await heading.waitFor();
  assert.equal(page.url(), directoryUrl);
  assert.equal(await search.inputValue(), projectName);
  assert.equal(await columns(".dev7 .metric-grid"), 2);

  await page.getByRole("link", { name: /线上运行/ }).click();
  await page
    .getByRole("heading", { name: "技术运行列表 · 0 条", exact: true })
    .waitFor();
  await page
    .getByRole("heading", { name: "当前范围没有记录", exact: true })
    .waitFor();
  await page.goto(`${origin}/#/R01?kind=service&q=${state.run_id}`);
  await page
    .getByRole("row")
    .filter({ hasText: state.run_id })
    .getByRole("link", { name: "查看运行", exact: true })
    .click();
  await page
    .locator(".dev7-run-banner")
    .getByText("线上运行", { exact: false })
    .waitFor();
  const mismatched = await context.request.get(
    `${origin}/api/v1/runs/${state.run_id}/technical?kind=debug`,
  );
  assert.equal(mismatched.status(), 403);

  const firstPage = await context.request.get(`${origin}${directory}?limit=1`);
  assert.equal(firstPage.status(), 200, await firstPage.text());
  const { next_cursor } = await firstPage.json();
  assert.ok(next_cursor);
  const cursor = new URLSearchParams({ limit: "1", cursor: next_cursor });
  const continued = await context.request.get(
    `${origin}${directory}?${cursor}`,
  );
  assert.equal(continued.status(), 200, await continued.text());
  const sessionPath = `${origin}/api/v1/session`;
  const session = await context.request.get(sessionPath);
  assert.equal(session.status(), 200);
  const { current_scope: scope, policy_version } = await session.json();
  const csrf = (await context.cookies(origin)).find(
    ({ name }) => name === "senly_csrf",
  );
  assert.ok(csrf);
  const switched = await context.request.post(`${sessionPath}/scope`, {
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
      Origin: origin,
      "X-CSRF-Token": csrf.value,
      "Idempotency-Key": randomUUID(),
    },
  });
  assert.equal(switched.status(), 200, await switched.text());
  assert.notEqual(
    (await switched.json()).current_scope.scope_id,
    scope.scope_id,
  );
  const oldCursor = await context.request.get(
    `${origin}${directory}?${cursor}`,
  );
  assert.equal(oldCursor.status(), 403);

  const changes = watch(configuration.output, {
    signal: globalThis.AbortSignal.timeout(15_000),
  });
  const confirmed = (async () => {
    for await (const { filename } of changes) {
      if (filename === "technical-run-revoked.json") return;
    }
  })();
  const requestPath = join(configuration.output, "technical-run-revoke.json");
  const staged = `${requestPath}.pending`;
  await writeFile(
    staged,
    JSON.stringify({ application_id: source.application_id }),
    { flag: "wx" },
  );
  await rename(staged, requestPath);
  await confirmed;
  await page.goto(`${origin}/#/R01?${filter}`);
  await page
    .getByRole("heading", { name: "技术运行列表 · 0 条", exact: true })
    .waitFor();
  assert.equal(
    await page.getByRole("row").filter({ hasText: original.run_id }).count(),
    0,
  );
  assert.equal(
    await page
      .getByRole("link", { name: /项目调试/ })
      .locator(".metric-number")
      .innerText(),
    "0",
  );
  await page.goto(
    `${origin}/#/R09?${new URLSearchParams({
      devrun: original.run_id,
      project: source.project_id,
    })}`,
  );
  await page
    .getByRole("alert")
    .getByText("当前没有访问权限", { exact: true })
    .waitFor();
  assert.equal(await page.locator(".dev7-run-banner").count(), 0);
});
