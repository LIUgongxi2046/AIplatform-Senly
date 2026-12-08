import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import test from "node:test";
import { chromium } from "playwright";

const runtime = process.env.SENLY_V10_RUNTIME_OUTPUT;

async function readJson(file) {
  return JSON.parse(await readFile(resolve(runtime, file), "utf8"));
}

async function logIn(browser, origin, name, password, workbench) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1000 },
  });
  const page = await context.newPage();
  await page.goto(`${origin}/api/v1/auth/login`);
  await page.getByLabel("账号", { exact: true }).fill(name);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.waitForURL(url => url.origin === origin && url.pathname === "/");
  await page.goto(`${origin}/#/L02`);
  for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const field = page.getByLabel(label);
    const option = field.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await field.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  const switcher = page.getByLabel("工作台", { exact: true });
  if (await switcher.count()) await switcher.selectOption(workbench);
  return page;
}

const governancePages = [
  ["J09", "harness/profiles", "HarnessProfile 版本目录"],
  ["J10", "harness/hooks", "6 挂载点声明式 Hook 策略"],
  ["J11", "harness/sandboxes", "OSS07 隔离沙箱 Profile"],
  ["J12", "harness/trajectories", "当前范围没有可查看的轨迹快照"],
  ["J13", "harness/online-evals", "OnlineEvalRule 在线抽样与每日预算上限"],
  ["N17", "ontology/types", "强类型本体对象与兼容目录"],
  ["N18", "ontology/markings", "SecurityMarking 规则矩阵"],
  ["N19", "ontology/lineage", "全链路血缘与变更阻断画布（LogicFlow 拓扑）"],
  ["N20", "ontology/proposals", "ActionProposal 暂存写回队列"],
  ["T15", "plugins/market", "SIMULATED 库存异常处置"],
  ["T16", "plugins/market", "PluginManifest 打包与静态安全扫描"],
  ["T17", "plugins/installations", "插件安装灰度与全域紧急熔断控制台"],
  ["T18", "plugins/mcp-drifts", "当前范围没有 MCP 能力变更记录。"],
  ["T19", "plugins/credentials", "CredentialBrokerBinding（OAuth 2.1 On-Behalf-Of）"],
];

test("正式工作台的 14 个治理页面读取业务接口并渲染对应组件", async t => {
  assert.ok(runtime);
  const { web_origin: origin } = await readJson("joint-state.json");
  const passwords = await readJson("private/test-accounts.json");
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const account = "senly.governance";
  const page = await logIn(browser, origin, account, passwords[account], "governance");
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  for (const [screen, path, businessText] of governancePages) {
    await t.test(screen, async () => {
      const api = page.waitForResponse(response => {
        const url = new URL(response.url());
        return url.pathname === `/api/v1/${path}` && response.request().method() === "GET";
      });
      const observations = screen === "T19" ? page.waitForResponse(response =>
        new URL(response.url()).pathname === "/api/v1/plugins/observability"
        && response.request().method() === "GET") : null;
      await page.goto(`${origin}/#/${screen}`);
      const response = await api;
      assert.equal(response.status(), 200, `${screen} ${path}`);
      const content = page.getByText(businessText, { exact: true }).first();
      await content.waitFor({ state: "visible" });
      if (observations) {
        assert.equal((await observations).status(), 200);
        await page.getByRole("heading", { name: "插件维度运行观测与熔断状态" }).waitFor();
      }
      await page.setViewportSize({ width: 420, height: 720 });
      assert.equal(await content.isVisible(), true);
      await page.setViewportSize({ width: 1440, height: 1000 });
    });
  }
  assert.deepEqual(pageErrors, []);
});

test("一键导入的三域版本经正式会话回读", async t => {
  assert.ok(runtime);
  const { web_origin: origin } = await readJson("joint-state.json");
  const fixture = await readJson("domain-fixture.json");
  const passwords = await readJson("private/test-accounts.json");
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const account = "senly.governance";
  const page = await logIn(browser, origin, account, passwords[account], "governance");
  const request = page.context().request;
  async function read(path) {
    const response = await request.get(`${origin}/api/v1/${path}`);
    assert.equal(response.status(), 200, path);
    return response.json();
  }
  const [pack, types, profiles, market] = await Promise.all([
    read("ontology/packs/starter"), read("ontology/types"),
    read("harness/profiles"), read("plugins/market"),
  ]);
  assert.equal(pack.pack_id, fixture.ontology_pack_id);
  assert.equal(pack.version, fixture.ontology_pack_version);
  assert.equal(types.filter(item => item.status === "Published").length, pack.object_types.length);
  const profile = profiles.find(item => item.profile_id === fixture.harness_profile_id);
  assert.equal(profile?.revision, fixture.harness_profile_revision);
  assert.equal(profile?.offline_gate_status, "Passed");
  const plugin = market.find(item => item.plugin_id === fixture.plugin_id);
  assert.equal(plugin?.manifest.version, fixture.plugin_version);
  assert.equal(plugin?.status, "Published");
  assert.notEqual(plugin?.submitted_by, plugin?.reviewed_by);
  const csrf = (await page.context().cookies(origin)).find(cookie => cookie.name === "senly_csrf");
  assert.ok(csrf);
  const fixturePath = `${origin}/api/v1/harness/profiles/${profile.profile_id}`;
  const key = randomUUID();
  const revision = `verify-${key}`;
  const denied = await request.post(`${fixturePath}/clone`, {
    headers: { Origin: origin, "Idempotency-Key": key },
    data: { revision },
  });
  assert.equal(denied.status(), 403);
  const headers = { Origin: origin, "X-CSRF-Token": csrf.value, "Idempotency-Key": key };
  const created = await request.post(`${fixturePath}/clone`, { headers, data: { revision } });
  assert.equal(created.status(), 201, await created.text());
  const draft = await created.json();
  assert.equal(draft.revision, revision);
  assert.equal(draft.offline_gate_status, "Pending");
  const replay = await request.post(`${fixturePath}/clone`, { headers, data: { revision } });
  assert.equal(replay.status(), 201);
  assert.equal((await replay.json()).profile_id, draft.profile_id);
  const invalidGate = await request.post(`${origin}/api/v1/harness/profiles/${draft.profile_id}/validate`, {
    headers: { ...headers, "Idempotency-Key": randomUUID(), "If-Match": `"${draft.version}"` },
    data: { evaluation_id: randomUUID() },
  });
  assert.equal(invalidGate.status(), 422);
  assert.equal((await invalidGate.json()).code, "PROFILE_EVALUATION_REQUIRED");
  const selfApproval = await request.post(`${origin}/api/v1/harness/profiles/${draft.profile_id}/publish`, {
    headers: { ...headers, "Idempotency-Key": randomUUID(), "If-Match": `"${draft.version}"` },
  });
  assert.equal(selfApproval.status(), 403);
  assert.equal((await selfApproval.json()).code, "SELF_APPROVAL_DENIED");
});
