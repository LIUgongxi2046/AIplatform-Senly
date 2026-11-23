import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import process from "node:process";
import test from "node:test";
import { URL, URLSearchParams } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("F11 创建独立副本并保留来源草稿", { timeout: 120_000 }, async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const { cookies } = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const scope = JSON.parse(process.env.SENLY_F11_COPY_SCOPE);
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
  const source = `/api/v1/applications/${scope.application_id}`;
  const before = await (
    await page.request.get(`${origin}${source}/workflow`)
  ).json();
  await page.goto(
    `${origin}/#/F11?${new URLSearchParams({
      project: scope.project_id,
      application: scope.application_id,
    })}`,
  );
  await page.getByRole("textbox", { name: "应用包 YAML" }).waitFor();
  await page.getByRole("button", { name: "导入 DSL", exact: true }).click();
  const confirmation = page.getByRole("dialog", { name: "检查流程应用包" });
  await confirmation.getByLabel("导入方式").selectOption("copy");
  await confirmation.getByLabel("副本名称").fill("SIMULATED 浏览器独立副本");
  await confirmation.getByRole("checkbox").check();
  const created = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `${source}/copy-workflow-package` &&
      response.request().method() === "POST",
  );
  await confirmation.getByRole("button", { name: "确认导入" }).click();
  const response = await created;
  assert.equal(response.status(), 201, await response.text());
  const copy = await response.json();
  assert.equal(copy.project_id, scope.project_id);
  assert.equal(copy.revision, "1");
  assert.notEqual(copy.application_id, scope.application_id);
  const receipt = page.getByRole("dialog", { name: "独立副本已创建" });
  await receipt.getByText(copy.application_id, { exact: true }).waitFor();
  await receipt.getByRole("button", { name: "打开副本编排" }).click();
  await receipt.getByText("打开副本需要该应用的读取权限").waitFor();
  const after = await (
    await page.request.get(`${origin}${source}/workflow`)
  ).json();
  assert.deepEqual(after, before);

  if (!process.env.SENLY_F11_LEGACY_SOURCE) return;
  await receipt.getByRole("button", { name: "关闭窗口" }).click();
  const editor = page.getByRole("textbox", { name: "应用包 YAML" });
  const imported = page.getByRole("button", { name: "导入 DSL", exact: true });
  await editor.fill(process.env.SENLY_F11_LEGACY_SOURCE);
  await imported.click();
  await confirmation.getByRole("region", { name: "旧版依赖绑定" }).waitFor();
  await confirmation.getByText(/登记待匹配的依赖版本/).waitFor();
  assert.equal(
    await confirmation.getByRole("button", { name: "确认导入" }).count(),
    0,
  );
  await confirmation.getByRole("button", { name: "关闭窗口" }).click();

  const legacyFeatures = `应用类型: Workflow
开场白: SIMULATED 旧版门店助手
建议问题: |-
  查询门店库存
  生成经营日报
后续问题: 开启
语音输入: 关闭
语音输出: 关闭
文件上传: 允许
文件类型: PDF,DOCX
文件数量: "5"
引用显示: 开启
内容审核: 关键词
审核提示: 当前内容需要人工复核
标注回复: 开启
匹配阈值: "0.9"
生成备选答案: 关闭`;
  const legacyTrigger = `触发器名称: SIMULATED 旧版计划
触发类型: 定时触发
Cron: "15 9 * * 1-5"
时区: Asia/Shanghai
Webhook路径: /hooks/daily-report
插件: 企业微信
事件: 审批完成
认证: 签名凭证 HOOK-01
状态: 停用`;
  await editor.fill(`kind: senly-workflow
version: "1.0"
app:
  id: WF-970c412a
  name: SIMULATED 门店回执
  mode: Workflow
workflow:
  graph:
    nodes:
      - id: start
        type: rect
        x: 120
        y: 140
        text: { value: 门店数据, x: 120, y: 140 }
        properties: { kind: start, timeout: 45 }
      - id: end
        type: rect
        x: 420
        y: 140
        text: 输出回执
        properties:
          kind: end
          config:
            输出变量: total={{start.total}}
    edges:
      - { id: first, type: polyline, sourceNodeId: start, targetNodeId: end }
  input_variables:
    - { name: store_code, value: 模拟门店, required: true }
    - { name: total, value: 0 }
  system_variables:
    - { name: sys.user_id, scope: 系统变量, type: string, value: SIMULATED-OLD-EMPLOYEE }
  dependencies: []
  triggers:
    - id: rev-9c4dd3c7
      name: SIMULATED 旧版计划
      type: 定时触发
      cron: "15 9 * * 1-5"
      timeZone: Asia/Shanghai
      webhookPath: /hooks/daily-report
      credential_ref: 签名凭证 HOOK-01
      enabled: false
      fields:
${legacyTrigger.replace(/^/gm, "        ")}
  features:
${legacyFeatures.replace(/^/gm, "    ")}
  settings:
    F08:
      fields:
${legacyTrigger.replace(/^/gm, "        ")}
    F12:
      rows: []
      fields:
${legacyFeatures.replace(/^/gm, "        ")}
`);
  await imported.click();
  await confirmation.getByText("包含 Workflow 的应用功能配置").waitFor();
  await confirmation.getByText("包含 1 项触发器草稿配置").waitFor();
  await confirmation.getByLabel("导入方式").selectOption("replace");
  await confirmation.getByRole("checkbox").check();
  const replacing = page.waitForResponse(
    (reply) =>
      new URL(reply.url()).pathname === `${source}/workflow-package` &&
      reply.request().method() === "PUT",
  );
  await confirmation.getByRole("button", { name: "确认导入" }).click();
  const replacement = await replacing;
  assert.equal(replacement.status(), 200, await replacement.text());
  const draft = await replacement.json();
  assert.equal(draft.workflow.nodes[0].timeout_seconds, 45);
  assert.equal(
    draft.workflow.variables.find((item) => item.name === "total")
      .default_value,
    0,
  );
  await page.waitForURL((url) => url.hash.startsWith("#/F02?"));
  await page.getByRole("link", { name: "调试", exact: true }).click();
  await page.getByLabel("执行范围", { exact: true }).selectOption("service");
  await page.getByLabel("输入 JSON", { exact: true }).fill("{}");
  const running = page.waitForResponse(
    (reply) =>
      new URL(reply.url()).pathname === `${source}/debug-runs` &&
      reply.request().method() === "POST",
  );
  await page.getByRole("button", { name: "运行调试", exact: true }).click();
  const execution = await running;
  assert.equal(execution.status(), 201, await execution.text());
  const run = await execution.json();
  assert.equal(run.execution_state, "Succeeded");
  assert.equal(run.report.application_revision, draft.application_revision);
  assert.equal(run.report.workflow.output.total, 0);

  const featuresPage = await context.newPage();
  await featuresPage.goto(
    `${origin}/#/F12?${new URLSearchParams({
      project: scope.project_id,
      application: scope.application_id,
    })}`,
  );
  const greeting = featuresPage.getByLabel("开场白", { exact: true });
  let settingsVisible = false;
  try {
    await greeting.waitFor({ timeout: 15_000 });
    settingsVisible = true;
  } finally {
    if (!settingsVisible) {
      t.diagnostic(await featuresPage.locator("#content").innerText());
    }
  }
  assert.equal(await greeting.inputValue(), "SIMULATED 旧版门店助手");
  const incoming = "SIMULATED 核查当前门店库存";
  await greeting.fill(incoming);
  await featuresPage
    .getByLabel("应用类型", { exact: true })
    .selectOption("Chatflow");
  await featuresPage.getByLabel("文件数量", { exact: true }).fill("3");
  const saving = featuresPage.waitForResponse(
    (reply) =>
      new URL(reply.url()).pathname === source &&
      reply.request().method() === "PATCH",
  );
  await featuresPage.getByRole("button", { name: "保存应用功能" }).click();
  const featureResponse = await saving;
  assert.equal(featureResponse.status(), 200, await featureResponse.text());
  const config = await featureResponse.json();
  assert.equal(config.definition.kind, "Chatflow");
  assert.equal(config.definition.chatflow_features.max_files, 3);
  await featuresPage
    .getByText(`已保存至应用版本 ${config.version}`, { exact: true })
    .waitFor();
  await featuresPage.reload();
  await greeting.waitFor();
  assert.equal(await greeting.inputValue(), incoming);
  await featuresPage
    .getByRole("link", { name: "导入与导出", exact: true })
    .click();
  await featuresPage.getByRole("textbox", { name: "应用包 YAML" }).waitFor();
  const portable = await featuresPage.request.get(
    `${origin}${source}/workflow-package`,
  );
  assert.equal(portable.status(), 200, await portable.text());
  const packaged = await portable.json();
  assert.equal(packaged.app.mode, "Chatflow");
  assert.equal(packaged.workflow.features.opening_message, incoming);
  await featuresPage
    .getByRole("navigation", { name: "当前项目功能" })
    .getByRole("link", { name: "Chatflow功能", exact: true })
    .click();
  await greeting.waitFor();
  assert.equal(await greeting.inputValue(), incoming);

  await featuresPage
    .getByRole("navigation", { name: "当前项目功能" })
    .getByRole("link", { name: "触发器", exact: true })
    .click();
  const triggerName = "SIMULATED 门店定时任务";
  await featuresPage
    .getByRole("button", { name: "SIMULATED 旧版计划" })
    .waitFor();
  const nameField = featuresPage.getByLabel("触发器名称", { exact: true });
  await nameField.fill(triggerName);
  const cron = featuresPage.getByLabel("Cron", { exact: true });
  const saveTrigger = featuresPage.getByRole("button", { name: "保存触发器" });
  const patch = (reply) =>
    new URL(reply.url()).pathname === source &&
    reply.request().method() === "PATCH";
  await cron.fill("99 9 * * 1-5");
  const invalid = featuresPage.waitForResponse(patch);
  await saveTrigger.click();
  const invalidReply = await invalid;
  assert.equal(invalidReply.status(), 422, await invalidReply.text());
  assert.equal(
    (await invalidReply.json()).code,
    "CATALOG_TRIGGER_CRON_INVALID",
  );
  await cron.fill("20 9 * * 1-5");
  const saved = featuresPage.waitForResponse(patch);
  await saveTrigger.click();
  const savedReply = await saved;
  assert.equal(savedReply.status(), 200, await savedReply.text());
  const savedDefinition = (await savedReply.json()).definition;
  assert.deepEqual(savedDefinition.workflow_triggers[0], {
    name: "SIMULATED 旧版计划",
    kind: "SCHEDULE",
    enabled: false,
    cron: "15 9 * * 1-5",
    timezone: "Asia/Shanghai",
  });
  assert.deepEqual(savedDefinition.workflow_triggers[1], {
    name: triggerName,
    kind: "SCHEDULE",
    enabled: true,
    cron: "20 9 * * 1-5",
    timezone: "Asia/Shanghai",
  });
  const trigger = featuresPage.getByRole("button", {
    name: triggerName,
    exact: true,
  });
  await trigger.waitFor();
  await featuresPage.reload();
  await trigger.click();
  assert.equal(await nameField.inputValue(), triggerName);
  assert.equal(await cron.inputValue(), "20 9 * * 1-5");
  await featuresPage
    .getByRole("link", { name: "导入与导出", exact: true })
    .click();
  await featuresPage.getByRole("textbox", { name: "应用包 YAML" }).waitFor();
  const packageWithTrigger = await featuresPage.request.get(
    `${origin}${source}/workflow-package`,
  );
  assert.equal(
    packageWithTrigger.status(),
    200,
    await packageWithTrigger.text(),
  );
  assert.deepEqual(
    (await packageWithTrigger.json()).workflow.triggers,
    savedDefinition.workflow_triggers,
  );
  assert.ok(!(await packageWithTrigger.text()).includes("HOOK-01"));
});
