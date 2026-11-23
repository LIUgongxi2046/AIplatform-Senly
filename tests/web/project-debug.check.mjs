import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR11 D03 输入规则通过和失败均产生可回读的调试 Run", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin, backend_origin: backend } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const seed = await globalThis.fetch(backend + "/__simulation/control", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Simulation-Control": fixture.control_secret,
    },
    body: JSON.stringify({ operation: "prepare_project_schemas" }),
  });
  assert.equal(seed.status, 200, seed.ok ? undefined : await seed.text());
  const source = await seed.json();
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
  });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  const selectWorkspace = async () => {
    await page.goto(origin + "/#/L02", { waitUntil: "domcontentloaded" });
    await page.reload({ waitUntil: "domcontentloaded" });
    for (const name of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
      const select = page.getByLabel(name);
      const option = select.locator("option").nth(1);
      await option.waitFor({ state: "attached" });
      await select.selectOption(await option.getAttribute("value"));
    }
    const submitted = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v1/session/scope" &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "进入工作空间" }).click();
    const scope = await submitted;
    assert.equal(scope.status(), 200, await scope.text());
    await page.waitForURL(/#\/(H01|W01)/);
    await page.getByLabel("工作台", { exact: true }).selectOption("developer");
  };
  await selectWorkspace();
  const csrf = (await context.cookies()).find(
    ({ name }) => name === "senly_csrf",
  ).value;
  const path = "/api/v1/applications/" + source.application_id + "/debug-runs";
  const idempotency = randomUUID();
  const headers = {
    Origin: origin,
    "X-CSRF-Token": csrf,
    "Idempotency-Key": idempotency,
  };
  const body = {
    application_revision: "2",
    input: { store_code: "SIMULATED-S01" },
    deadline_at: new Date(Date.now() + 120_000).toISOString(),
    scenario: "standard",
  };
  const started = await context.request.post(origin + path, {
    data: body,
    headers,
  });
  assert.equal(started.status(), 201, await started.text());
  const first = await started.json();
  assert.equal(first.execution_state, "Succeeded");
  assert.equal(first.report.input_schema_ref, source.input_ref);
  assert.equal(first.report.application_revision, "2");
  assert.equal(first.report.passed, true);
  const replay = await context.request.post(origin + path, {
    data: body,
    headers,
  });
  assert.equal(replay.status(), 201, await replay.text());
  assert.deepEqual(await replay.json(), first);
  const different = await context.request.post(origin + path, {
    data: { ...body, scenario: "missing_required" },
    headers,
  });
  assert.equal(different.status(), 409, await different.text());
  const stale = await context.request.post(origin + path, {
    data: { ...body, application_revision: "1" },
    headers: { ...headers, "Idempotency-Key": randomUUID() },
  });
  assert.equal(stale.status(), 409, await stale.text());
  const unownedSession = await context.request.post(origin + path, {
    data: { ...body, session_id: randomUUID() },
    headers: { ...headers, "Idempotency-Key": randomUUID() },
  });
  assert.equal(unownedSession.status(), 403, await unownedSession.text());
  const denied = await context.request.get(
    origin +
      "/api/v1/applications/" +
      source.restricted_application_id +
      "/debug-runs",
  );
  assert.equal(denied.status(), 403);

  await page.goto(
    origin +
      "/#/D02?project=" +
      source.project_id +
      "&application=" +
      source.application_id,
  );
  await page.getByRole("link", { name: "带入调试" }).click();
  await page
    .getByRole("heading", { name: "调试工作台", exact: true })
    .waitFor({ timeout: 8000 });
  const debugLayout = page.locator(".dev4-debug");
  const columns = () =>
    debugLayout.evaluate(
      (element) =>
        globalThis.getComputedStyle(element).gridTemplateColumns.split(" ")
          .length,
    );
  assert.equal(await columns(), 2);
  await page.getByLabel("会话", { exact: true }).selectOption(first.session_id);
  await page
    .getByLabel("验收场景", { exact: true })
    .selectOption("missing_required");
  await page.getByLabel("输入 JSON", { exact: true }).fill("{}");
  const submitted = page.waitForResponse(
    (result) =>
      new URL(result.url()).pathname === path &&
      result.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const response = await submitted;
  assert.equal(response.status(), 201, await response.text());
  const failure = await response.json();
  assert.equal(failure.execution_state, "Failed");
  assert.equal(failure.session_id, first.session_id);
  assert.deepEqual(failure.report.issues, [{ path: [], keyword: "required" }]);
  await page
    .getByRole("region", { name: "运行结果" })
    .getByText("校验失败", { exact: true })
    .waitFor();
  await page.reload();
  await page
    .getByRole("region", { name: "运行结果" })
    .getByText(failure.run_id, { exact: true })
    .waitFor();
  const history = page.getByRole("table", { name: "会话运行记录" });
  const exactRun = history.getByRole("row").filter({
    has: page.getByText(first.run_id, { exact: true }),
  });
  await exactRun.getByRole("link", { name: "打开" }).click();
  await page
    .getByRole("region", { name: "运行结果" })
    .getByText("校验通过", { exact: true })
    .waitFor();
  await page.setViewportSize({ width: 420, height: 720 });
  assert.equal(await columns(), 1);
  const stored = await context.request.get(origin + path);
  assert.equal(stored.status(), 200, await stored.text());
  assert.deepEqual((await stored.json()).items, [failure, first]);

  const directory = await context.request.get(
    `${origin}/api/v1/projects?sort=DEBUG_RUNS_DESC&limit=1`,
  );
  assert.equal(directory.status(), 200, await directory.text());
  const directoryPage = await directory.json();
  assert.equal(directoryPage.items[0].project_id, source.project_id);
  assert.equal(directoryPage.items[0].debug_run_count, "2");
  const nextProject = await context.request.get(
    `${origin}/api/v1/projects?sort=DEBUG_RUNS_DESC&limit=1&cursor=${encodeURIComponent(directoryPage.next_cursor)}`,
  );
  assert.equal(nextProject.status(), 200, await nextProject.text());
  assert.equal((await nextProject.json()).items[0].debug_run_count, null);
  await page.goto(`${origin}/#/D01?sort=runs`);
  await page
    .getByRole("region", { name: "项目目录" })
    .getByText("调试 2 条")
    .waitFor();

  const workflowPath = path.replace(/debug-runs$/, "workflow");
  const modelGraph = await context.request.put(origin + workflowPath, {
    data: {
      mode: "Workflow",
      nodes: [
        { id: "start", kind: "start", title: "接收门店编号", x: 140, y: 140 },
        {
          id: "model",
          kind: "llm",
          title: "模型整理门店信息",
          x: 280,
          y: 140,
          configuration: {
            System: "整理门店信息",
            User: "门店 {{start.store_code}}",
          },
        },
        { id: "end", kind: "end", title: "完成整理", x: 420, y: 140 },
      ],
      edges: [
        {
          id: "start-model",
          source_id: "start",
          target_id: "model",
          condition: "完成",
        },
        {
          id: "model-end",
          source_id: "model",
          target_id: "end",
          condition: "完成",
        },
      ],
    },
    headers: { ...headers, "If-Match": '"2"', "Idempotency-Key": randomUUID() },
  });
  assert.equal(modelGraph.status(), 200, await modelGraph.text());
  const modelGraphRevision = (await modelGraph.json()).application_revision;
  const modelWithoutPolicy = await context.request.post(origin + path, {
    data: {
      ...body,
      scope: "workflow",
      application_revision: modelGraphRevision,
      deadline_at: new Date(Date.now() + 120_000).toISOString(),
    },
    headers: { ...headers, "Idempotency-Key": randomUUID() },
  });
  assert.equal(
    modelWithoutPolicy.status(),
    422,
    await modelWithoutPolicy.text(),
  );
  assert.equal(
    (await modelWithoutPolicy.json()).code,
    "DEBUG_WORKFLOW_MODEL_POLICY_REQUIRED",
  );
  const unchangedDebugHistory = await context.request.get(origin + path);
  assert.deepEqual((await unchangedDebugHistory.json()).items, [
    failure,
    first,
  ]);
  const graph = {
    mode: "Workflow",
    nodes: [
      { id: "start", kind: "start", title: "接收门店参数", x: 140, y: 140 },
      {
        id: "end",
        kind: "end",
        title: "交付门店合计",
        x: 380,
        y: 140,
        configuration: { 输出变量: "total={{start.total}}" },
      },
    ],
    edges: [
      { id: "path", source_id: "start", target_id: "end", condition: "完成" },
    ],
  };
  const saved = await context.request.put(origin + workflowPath, {
    data: graph,
    headers: {
      ...headers,
      "If-Match": `"${modelGraphRevision}"`,
      "Idempotency-Key": randomUUID(),
    },
  });
  assert.equal(saved.status(), 200, await saved.text());
  const fixed = await saved.json();
  const workflowBody = {
    ...body,
    scope: "workflow",
    session_id: first.session_id,
    application_revision: fixed.application_revision,
    input: { store_code: "SIMULATED-S01", total: 42 },
  };
  const workflowKey = { ...headers, "Idempotency-Key": randomUUID() };
  const startedWorkflow = await context.request.post(origin + path, {
    data: workflowBody,
    headers: workflowKey,
  });
  assert.equal(startedWorkflow.status(), 201, await startedWorkflow.text());
  const executed = await startedWorkflow.json();
  assert.equal(executed.execution_state, "Succeeded");
  assert.equal(
    executed.report.workflow.revision_ref,
    fixed.workflow_revision_ref,
  );
  assert.equal(executed.report.workflow.checksum, fixed.checksum);
  assert.equal(executed.report.workflow.output_schema_ref, source.output_ref);
  assert.deepEqual(executed.report.workflow.output, { total: 42 });
  assert.deepEqual(
    executed.report.workflow.steps.map(({ node_id, state }) => [
      node_id,
      state,
    ]),
    [
      ["start", "Succeeded"],
      ["end", "Succeeded"],
    ],
  );
  const workflowReplay = await context.request.post(origin + path, {
    data: workflowBody,
    headers: workflowKey,
  });
  assert.equal(workflowReplay.status(), 201, await workflowReplay.text());
  assert.deepEqual(await workflowReplay.json(), executed);

  await page.goto(
    origin +
      "/#/D03?project=" +
      source.project_id +
      "&application=" +
      source.application_id,
  );
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page.getByLabel("会话", { exact: true }).selectOption(first.session_id);
  await page
    .getByLabel("输入 JSON", { exact: true })
    .fill(JSON.stringify({ ...workflowBody.input, total: "无效合计" }));
  const workflowFailure = page.waitForResponse(
    (result) =>
      new URL(result.url()).pathname === path &&
      result.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const invalidOutput = await workflowFailure;
  assert.equal(invalidOutput.status(), 201, await invalidOutput.text());
  const bad = await invalidOutput.json();
  assert.equal(bad.execution_state, "Failed");
  assert.equal(bad.report.workflow.failed_at, "output");
  assert.deepEqual(bad.report.issues, [{ path: ["total"], keyword: "type" }]);
  await page.reload();
  await page
    .getByRole("region", { name: "节点执行与变量" })
    .getByRole("button", { name: "交付门店合计", exact: true })
    .waitFor();

  const rejectedInput = await context.request.post(origin + path, {
    data: { ...workflowBody, input: {}, scenario: "missing_required" },
    headers: { ...headers, "Idempotency-Key": randomUUID() },
  });
  assert.equal(rejectedInput.status(), 201, await rejectedInput.text());
  const invalidInput = await rejectedInput.json();
  assert.equal(invalidInput.execution_state, "Failed");
  assert.equal(invalidInput.report.workflow.failed_at, "input");
  assert.deepEqual(
    invalidInput.report.workflow.steps.map(({ state, result_ref }) => [
      state,
      Boolean(result_ref),
    ]),
    [
      ["Failed", true],
      ["Pending", false],
    ],
  );
  const unsupportedGraph = await context.request.put(origin + workflowPath, {
    data: {
      ...graph,
      nodes: [
        graph.nodes[0],
        { id: "agent", kind: "agent", title: "生成结果", x: 260, y: 140 },
        graph.nodes[1],
      ],
      edges: [
        { ...graph.edges[0], target_id: "agent" },
        {
          id: "finish",
          source_id: "agent",
          target_id: "end",
          condition: "完成",
        },
      ],
    },
    headers: {
      ...headers,
      "If-Match": `"${fixed.application_revision}"`,
      "Idempotency-Key": randomUUID(),
    },
  });
  assert.equal(unsupportedGraph.status(), 200, await unsupportedGraph.text());
  const changed = await unsupportedGraph.json();
  const unsupportedRun = await context.request.post(origin + path, {
    data: {
      ...workflowBody,
      application_revision: changed.application_revision,
    },
    headers: { ...headers, "Idempotency-Key": randomUUID() },
  });
  assert.equal(unsupportedRun.status(), 422, await unsupportedRun.text());
  assert.equal(
    (await unsupportedRun.json()).code,
    "DEBUG_WORKFLOW_UNSUPPORTED",
  );
  const continued = await context.request.get(origin + path);
  assert.equal(continued.status(), 200, await continued.text());
  assert.deepEqual((await continued.json()).items, [
    invalidInput,
    bad,
    executed,
    failure,
    first,
  ]);

  const templateNode = (id, title, y, template) => ({
    id,
    kind: "template-transform",
    title,
    x: 270,
    y,
    configuration: { 模板: template },
  });
  const connect = (source_id, target_id) => ({
    id: `${source_id}-${target_id}`,
    source_id,
    target_id,
    condition: "完成",
  });
  const combined = {
    mode: "Workflow",
    nodes: [
      graph.nodes[0],
      templateNode("amount", "提取合计", 110, "{{start.total}}"),
      templateNode(
        "summary",
        "生成门店说明",
        270,
        "门店 {{store_code}} · {{start.period}}",
      ),
      {
        ...graph.nodes[1],
        configuration: {
          输出变量: "total={{amount.text}},note={{summary.text}}",
        },
      },
    ],
    edges: [
      connect("start", "amount"),
      connect("start", "summary"),
      connect("amount", "end"),
      connect("summary", "end"),
    ],
  };
  const saveGraph = (data, revision) =>
    context.request.put(origin + workflowPath, {
      data,
      headers: {
        ...headers,
        "If-Match": `"${revision}"`,
        "Idempotency-Key": randomUUID(),
      },
    });
  const savedCombined = await saveGraph(combined, changed.application_revision);
  assert.equal(savedCombined.status(), 200, await savedCombined.text());
  const combinedVersion = (await savedCombined.json()).application_revision;
  const runGraph = (application_revision, input) =>
    context.request.post(origin + path, {
      data: {
        ...workflowBody,
        application_revision,
        input,
        deadline_at: new Date(Date.now() + 120_000).toISOString(),
      },
      headers: { ...headers, "Idempotency-Key": randomUUID() },
    });
  const businessInput = { ...workflowBody.input, period: "day" };
  const combinedResult = await runGraph(combinedVersion, businessInput);
  assert.equal(combinedResult.status(), 201, await combinedResult.text());
  const composed = await combinedResult.json();
  assert.equal(composed.execution_state, "Succeeded");
  assert.deepEqual(composed.report.workflow.output, {
    total: 42,
    note: "门店 SIMULATED-S01 · day",
  });
  assert.deepEqual(
    Object.fromEntries(
      composed.report.workflow.steps.map((step) => [step.node_id, step.state]),
    ),
    {
      start: "Succeeded",
      amount: "Succeeded",
      summary: "Succeeded",
      end: "Succeeded",
    },
  );
  const summaryStep = composed.report.workflow.steps.find(
    (step) => step.node_id === "summary",
  );
  assert.deepEqual(summaryStep.output, { text: "门店 SIMULATED-S01 · day" });
  assert.deepEqual(summaryStep.input, {
    store_code: "SIMULATED-S01",
    "start.period": "day",
  });

  const unknownVariable = await runGraph(combinedVersion, workflowBody.input);
  assert.equal(unknownVariable.status(), 201, await unknownVariable.text());
  const missing = await unknownVariable.json();
  assert.equal(missing.execution_state, "Failed");
  assert.equal(missing.report.workflow.failed_at, "node");
  assert.deepEqual(missing.report.issues, [
    { path: ["summary", "start.period"], keyword: "reference" },
  ]);
  assert.equal(
    missing.report.workflow.steps.find((step) => step.node_id === "end").state,
    "Pending",
  );

  const siblingRef = {
    ...combined,
    nodes: combined.nodes.map((node) =>
      node.id === "summary"
        ? { ...node, configuration: { 模板: "{{amount.text}}" } }
        : node,
    ),
  };
  const invalidGraph = await saveGraph(siblingRef, combinedVersion);
  assert.equal(invalidGraph.status(), 200, await invalidGraph.text());
  const invalidVersion = (await invalidGraph.json()).application_revision;
  const forbiddenReference = await runGraph(invalidVersion, businessInput);
  assert.equal(
    forbiddenReference.status(),
    422,
    await forbiddenReference.text(),
  );
  assert.equal(
    (await forbiddenReference.json()).code,
    "DEBUG_WORKFLOW_REFERENCE_INVALID",
  );
  await page.goto(
    origin +
      "/#/D03?project=" +
      source.project_id +
      "&application=" +
      source.application_id +
      "&devrun=" +
      composed.run_id,
  );
  const summaryTrace = page.getByRole("region", { name: "节点执行与变量" });
  await summaryTrace.getByRole("button", { name: "生成门店说明" }).click();
  await summaryTrace
    .getByText('"start.period": "day"', { exact: false })
    .waitFor();

  const listGraph = {
    mode: "Workflow",
    nodes: [
      graph.nodes[0],
      {
        id: "list",
        kind: "list-operator",
        title: "筛选门店记录",
        x: 260,
        y: 140,
        configuration: {
          输入: "{{start.records}}",
          过滤条件: "status = 正常",
          排序字段: "sales",
          排序方向: "降序",
          提取字段: "store_id,sales",
          取前数量: "1",
        },
      },
      {
        ...graph.nodes[1],
        configuration: {
          输出变量: "total={{start.total}},records={{list.items}}",
        },
      },
    ],
    edges: [connect("start", "list"), connect("list", "end")],
  };
  const listSaved = await saveGraph(listGraph, invalidVersion);
  assert.equal(listSaved.status(), 200, await listSaved.text());
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(
    `${origin}/#/F02?project=${source.project_id}&application=${source.application_id}`,
  );
  await page
    .getByRole("group", { name: "画布缩略图" })
    .getByRole("button", { name: "筛选门店记录", exact: true })
    .click();
  const listConfig = page.getByRole("complementary", { name: "节点配置" });
  await listConfig.getByLabel("取前数量", { exact: true }).fill("2");
  await listConfig.getByRole("button", { name: "应用配置" }).click();
  const writingList = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === workflowPath &&
      response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const writtenList = await writingList;
  assert.equal(writtenList.status(), 200, await writtenList.text());
  const listVersion = (await writtenList.json()).application_revision;
  const listInput = {
    ...businessInput,
    records: [
      { store_id: "SIMULATED-B", sales: 18, status: "正常" },
      { store_id: "SIMULATED-X", sales: 900, status: "停用" },
      { store_id: "SIMULATED-A", sales: 110, status: "正常" },
      { store_id: "SIMULATED-D", sales: 110, status: "正常" },
      { store_id: "SIMULATED-C", sales: 5, status: "正常" },
    ],
  };
  await page.getByRole("link", { name: "运行调试", exact: true }).click();
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page
    .getByLabel("输入 JSON", { exact: true })
    .fill(JSON.stringify(listInput));
  const runningList = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === path &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const listSubmitted = await runningList;
  assert.equal(listSubmitted.status(), 201, await listSubmitted.text());
  const ranked = await listSubmitted.json();
  assert.equal(ranked.execution_state, "Succeeded");
  const items = [
    { sales: 110, store_id: "SIMULATED-A" },
    { sales: 110, store_id: "SIMULATED-D" },
  ];
  assert.deepEqual(ranked.report.workflow.output, {
    total: 42,
    records: items,
  });
  const listStep = ranked.report.workflow.steps.find(
    ({ node_id }) => node_id === "list",
  );
  assert.deepEqual(listStep.input, { "start.records": listInput.records });
  assert.deepEqual(listStep.output, { items });
  const badList = await runGraph(listVersion, { ...listInput, records: {} });
  assert.equal(badList.status(), 201, await badList.text());
  const rejectedList = await badList.json();
  assert.equal(rejectedList.execution_state, "Failed");
  assert.deepEqual(rejectedList.report.issues, [
    { path: ["list", "items"], keyword: "type" },
  ]);
  assert.equal(
    rejectedList.report.workflow.steps.find(({ node_id }) => node_id === "end")
      .state,
    "Pending",
  );
  const invalidSort = await runGraph(listVersion, {
    ...listInput,
    records: [...listInput.records, { ...listInput.records[0], sales: "未知" }],
  });
  assert.equal(invalidSort.status(), 201, await invalidSort.text());
  assert.deepEqual((await invalidSort.json()).report.issues, [
    { path: ["list", "items", "5", "sales"], keyword: "type" },
  ]);
  const noMatchingRecords = await runGraph(listVersion, {
    ...listInput,
    records: [{ store_id: "SIMULATED-X", sales: 900, status: "停用" }],
  });
  assert.equal(noMatchingRecords.status(), 201, await noMatchingRecords.text());
  assert.deepEqual((await noMatchingRecords.json()).report.workflow.output, {
    total: 42,
    records: [],
  });
  const listUrl = `${origin}/#/D03?project=${source.project_id}&application=${source.application_id}&devrun=${ranked.run_id}`;
  await page.goto(listUrl);
  const listTrace = page.getByRole("region", { name: "节点执行与变量" });
  await listTrace
    .getByRole("button", { name: "筛选门店记录", exact: true })
    .click();
  await listTrace
    .locator(".dev4-node-detail pre")
    .last()
    .filter({ hasText: '"sales": 110' })
    .waitFor();

  const invalidFilter = await saveGraph(
    {
      ...listGraph,
      nodes: listGraph.nodes.map((node) =>
        node.id === "list"
          ? {
              ...node,
              configuration: {
                ...node.configuration,
                过滤条件: "sales < 未知",
              },
            }
          : node,
      ),
    },
    listVersion,
  );
  assert.equal(invalidFilter.status(), 200, await invalidFilter.text());
  const invalidListVersion = (await invalidFilter.json()).application_revision;
  const invalidListConfig = await runGraph(invalidListVersion, listInput);
  assert.equal(invalidListConfig.status(), 422, await invalidListConfig.text());
  assert.equal(
    (await invalidListConfig.json()).code,
    "DEBUG_WORKFLOW_LIST_INVALID",
  );

  const applicationPath = path.replace(/\/debug-runs$/, "");
  const currentApp = await context.request.get(origin + applicationPath);
  assert.equal(currentApp.status(), 200, await currentApp.text());
  const currentDefinition = (await currentApp.json()).definition;
  const configuredReply = await context.request.patch(
    origin + applicationPath,
    {
      data: {
        definition: {
          ...currentDefinition,
          output_schema_ref: source.reply_ref,
        },
      },
      headers: {
        ...headers,
        "If-Match": `"${invalidListVersion}"`,
        "Idempotency-Key": randomUUID(),
      },
    },
  );
  assert.equal(configuredReply.status(), 200, await configuredReply.text());
  const replyGraph = {
    mode: "Chatflow",
    nodes: [
      graph.nodes[0],
      combined.nodes[2],
      {
        ...graph.nodes[1],
        kind: "answer",
        title: "回复门店",
        configuration: { 回复模板: "{{summary.text}}" },
      },
    ],
    edges: [combined.edges[1], combined.edges[3]],
  };
  const replySaved = await saveGraph(
    replyGraph,
    (await configuredReply.json()).revision,
  );
  assert.equal(replySaved.status(), 200, await replySaved.text());
  const replyResult = await runGraph(
    (await replySaved.json()).application_revision,
    businessInput,
  );
  assert.equal(replyResult.status(), 201, await replyResult.text());
  const reply = await replyResult.json();
  assert.equal(reply.execution_state, "Succeeded");
  assert.equal(reply.report.workflow.output_schema_ref, source.reply_ref);
  assert.deepEqual(reply.report.workflow.output, {
    text: "门店 SIMULATED-S01 · day",
  });

  const branchGraph = {
    ...replyGraph,
    nodes: [
      replyGraph.nodes[0],
      {
        id: "condition",
        kind: "if-else",
        title: "检查门店合计",
        x: 240,
        y: 240,
        configuration: {
          变量: "{{start.total}}",
          运算符: "大于等于",
          比较值: "40",
        },
      },
      templateNode("high", "门店高值", 130, "{{start.details}}"),
      templateNode("low", "门店常规", 280, "{{store_code}}"),
      {
        ...replyGraph.nodes[2],
        configuration: {
          回复模板: "门店 {{store_code}} · {{condition.branch}}",
        },
      },
    ],
    edges: [
      connect("start", "condition"),
      { ...connect("condition", "high"), condition: "IF" },
      { ...connect("condition", "low"), condition: "ELSE" },
      connect("high", "end"),
      connect("low", "end"),
    ],
  };
  const branchSaved = await saveGraph(
    branchGraph,
    (await replySaved.json()).application_revision,
  );
  assert.equal(branchSaved.status(), 200, await branchSaved.text());
  const branchRevision = (await branchSaved.json()).application_revision;
  for (const [direction, active, inactive, input] of [
    ["IF", "high", "low", { ...businessInput, total: 40, details: "验收门店" }],
    ["ELSE", "low", "high", { ...businessInput, total: 39 }],
  ]) {
    const response = await runGraph(branchRevision, input);
    assert.equal(response.status(), 201, await response.text());
    const run = await response.json();
    assert.equal(run.execution_state, "Succeeded");
    const workflow = run.report.workflow;
    const steps = Object.fromEntries(
      workflow.steps.map((step) => [step.node_id, step]),
    );
    assert.deepEqual(workflow.output, {
      text: `门店 SIMULATED-S01 · ${direction}`,
    });
    assert.equal(steps.condition.output.branch, direction);
    assert.equal(steps[active].state, "Succeeded");
    assert.equal(steps[inactive].state, "Skipped");
    assert.equal(steps[inactive].result_ref, null);
    assert.equal(steps[inactive].elapsed_ms, null);
    const routes = Object.fromEntries(
      workflow.edges.map((edge) => [edge.edge_id, edge.state]),
    );
    assert.equal(routes[`condition-${active}`], "Selected");
    assert.equal(routes[`condition-${inactive}`], "Skipped");
    assert.equal(routes[`${inactive}-end`], "Skipped");
    if (direction === "ELSE") {
      const history = await context.request.get(origin + path);
      assert.equal(history.status(), 200, await history.text());
      assert.deepEqual((await history.json()).items[0], run);
      await page.goto(
        origin +
          "/#/D03?project=" +
          source.project_id +
          "&application=" +
          source.application_id +
          "&devrun=" +
          run.run_id,
      );
      await page
        .getByRole("button", { name: "门店高值" })
        .getByText("未选中", { exact: true })
        .waitFor();
    }
  }
  const invalidOperand = await runGraph(branchRevision, {
    ...businessInput,
    total: "不适用",
  });
  assert.equal(invalidOperand.status(), 201, await invalidOperand.text());
  const invalidBranch = await invalidOperand.json();
  assert.equal(invalidBranch.execution_state, "Failed");
  assert.deepEqual(invalidBranch.report.issues, [
    { path: ["condition", "value"], keyword: "comparison" },
  ]);
  assert.equal(
    invalidBranch.report.workflow.edges.find(
      (edge) => edge.edge_id === "condition-low",
    ).state,
    "Pending",
  );

  const invalidConditionGraph = {
    ...branchGraph,
    nodes: branchGraph.nodes.map((node) =>
      node.id === "condition"
        ? {
            ...node,
            configuration: { ...node.configuration, 比较值: "待核实" },
          }
        : node,
    ),
  };
  const invalidCondition = await saveGraph(
    invalidConditionGraph,
    branchRevision,
  );
  assert.equal(invalidCondition.status(), 200, await invalidCondition.text());
  const refused = await runGraph(
    (await invalidCondition.json()).application_revision,
    businessInput,
  );
  assert.equal(refused.status(), 422, await refused.text());
  assert.equal((await refused.json()).code, "DEBUG_WORKFLOW_CONDITION_INVALID");
  const branchHistory = await context.request.get(origin + path);
  assert.equal(branchHistory.status(), 200, await branchHistory.text());
  assert.deepEqual((await branchHistory.json()).items[0], invalidBranch);

  const humanGraph = {
    ...replyGraph,
    nodes: [
      replyGraph.nodes[0],
      {
        id: "confirm",
        kind: "human-input",
        title: "复核门店参数",
        x: 230,
        y: 180,
        configuration: {
          送达方式: "Web 应用",
          接收人: first.initiator_id,
          表单: "请确认门店 {{store_code}} 的调试参数",
          处理动作: "批准:approve,退回:reject",
          等待小时: "1",
        },
      },
      {
        ...replyGraph.nodes[2],
        configuration: {
          回复模板: "门店 {{store_code}} · {{confirm.decision}}",
        },
      },
    ],
    edges: [connect("start", "confirm"), connect("confirm", "end")],
  };
  const savedHuman = await saveGraph(
    humanGraph,
    (await invalidCondition.json()).application_revision,
  );
  assert.equal(savedHuman.status(), 200, await savedHuman.text());
  let humanRevision = (await savedHuman.json()).application_revision;
  const reviews = [];
  for (const kind of ["APPROVE", "REJECT"]) {
    let waitingResponse;
    if (kind === "APPROVE") {
      await page.goto(
        `${origin}/#/D03?project=${source.project_id}&application=${source.application_id}&revision=${humanRevision}`,
      );
      await page.reload();
      await page
        .getByLabel("执行范围", { exact: true })
        .selectOption("service");
      await page
        .getByLabel("输入 JSON", { exact: true })
        .fill(JSON.stringify(businessInput));
      const submitted = page.waitForResponse(
        (response) =>
          new URL(response.url()).pathname === path &&
          response.request().method() === "POST",
      );
      await page.getByRole("button", { name: "运行调试", exact: true }).click();
      waitingResponse = await submitted;
      assert.ok(
        Date.parse(waitingResponse.request().postDataJSON().deadline_at) >
          Date.now() + 3_600_000,
      );
    } else {
      waitingResponse = await runGraph(humanRevision, businessInput);
    }
    assert.equal(waitingResponse.status(), 201, await waitingResponse.text());
    const waiting = await waitingResponse.json();
    assert.equal(waiting.execution_state, "WaitingHuman");
    const human = waiting.report.workflow.steps.find(
      (step) => step.node_id === "confirm",
    );
    assert.equal(human.state, "WaitingHuman");
    assert.ok(human.wait_id);
    assert.equal(
      waiting.report.workflow.steps.find((step) => step.node_id === "end")
        .state,
      "Pending",
    );
    const decisionPath = `/api/v1/waits/${human.wait_id}/decisions`;
    const noAuthority = await context.request.post(origin + decisionPath, {
      data: {
        decision: { kind },
        parameter_hash: "0".repeat(64),
        expected_version: "1",
        evidence_refs: [],
      },
      headers: { ...headers, "Idempotency-Key": randomUUID() },
    });
    assert.equal(noAuthority.status(), 403, await noAuthority.text());
    if (kind === "APPROVE") {
      const updated = await saveGraph(
        {
          ...humanGraph,
          nodes: humanGraph.nodes.map((node) =>
            node.id === "end"
              ? { ...node, configuration: { 回复模板: "采用当前应用草稿" } }
              : node,
          ),
        },
        humanRevision,
      );
      assert.equal(updated.status(), 200, await updated.text());
      humanRevision = (await updated.json()).application_revision;
    }
    reviews.push({ kind, waiting, human, decisionPath });
  }
  for (const { human } of reviews) {
    const grant = await globalThis.fetch(backend + "/__simulation/control", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Simulation-Control": fixture.control_secret,
      },
      body: JSON.stringify({
        operation: "grant_workflow_debug_wait",
        text: human.wait_id,
      }),
    });
    assert.equal(grant.status, 200, await grant.text());
  }
  await selectWorkspace();
  for (const { kind, waiting, human, decisionPath } of reviews) {
    const waitList = await context.request.get(
      `${origin}/api/v1/runs/${waiting.run_id}/waits`,
    );
    assert.equal(waitList.status(), 200, await waitList.text());
    const wait = (await waitList.json()).items.find(
      (item) => item.wait_id === human.wait_id,
    );
    assert.equal(wait.question, "请确认门店 SIMULATED-S01 的调试参数");
    const waitingHistory = await context.request.get(origin + path);
    assert.equal(waitingHistory.status(), 200, await waitingHistory.text());
    assert.deepEqual(
      (await waitingHistory.json()).items.find(
        (run) => run.run_id === waiting.run_id,
      ),
      waiting,
    );
    const debugUrl = `${origin}/#/D03?project=${source.project_id}&application=${source.application_id}&devrun=${waiting.run_id}`;
    await page.goto(debugUrl);
    await page.reload();
    await page
      .getByRole("heading", { name: "调试工作台", exact: true })
      .waitFor();
    await page.getByRole("link", { name: "处理任务", exact: true }).click();
    await page
      .getByLabel("处理方式")
      .selectOption(kind === "APPROVE" ? "continue" : "reject");
    const requested = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === decisionPath &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "确认处理", exact: true }).click();
    const decision = await requested;
    assert.equal(decision.status(), 201, await decision.text());
    const receipt = await decision.json();
    await page.getByText(receipt.decision_id, { exact: true }).waitFor();
    const replay = await context.request.post(origin + decisionPath, {
      data: decision.request().postDataJSON(),
      headers: {
        ...headers,
        "Idempotency-Key": decision.request().headers()["idempotency-key"],
      },
    });
    assert.equal(replay.status(), 201, await replay.text());
    assert.deepEqual(await replay.json(), receipt);
    const runHistory = await context.request.get(origin + path);
    assert.equal(runHistory.status(), 200, await runHistory.text());
    const resolved = (await runHistory.json()).items.find(
      (run) => run.run_id === waiting.run_id,
    );
    assert.equal(
      resolved.execution_state,
      kind === "APPROVE" ? "Succeeded" : "Rejected",
    );
    assert.equal(
      resolved.report.workflow.steps.find((step) => step.node_id === "confirm")
        .decision_ref,
      receipt.decision_id,
    );
    assert.deepEqual(
      resolved.report.workflow.output,
      kind === "APPROVE" ? { text: "门店 SIMULATED-S01 · APPROVE" } : null,
    );
  }
});
