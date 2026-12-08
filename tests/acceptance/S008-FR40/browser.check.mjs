import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createServer } from "vite";

const organization = process.env.SENLY_FR40_BROWSER_ORG;
const api = process.env.SENLY_FR40_BROWSER_API;
const profile = process.env.SENLY_FR40_BROWSER_PROFILE;
const app = await createServer({
  configFile: false,
  cacheDir: ".research_work/verification/S008-FR40/vite-cache",
  server: { host: "127.0.0.1", port: 0, proxy: { "/api/v1/harness": api } },
});
await app.listen();
const address = app.httpServer.address();
const browser = await chromium.launchPersistentContext(
  ".research_work/verification/S008-FR40/chrome-profile",
  { channel: "chrome", headless: true },
);

try {
  const page = await browser.newPage();
  const open = (screen, role = "governance") => page.goto(
    `http://127.0.0.1:${address.port}/tests/acceptance/S008-FR40/browser.html?organization=${organization}&role=${role}#/${screen}`
  );
  await page.setExtraHTTPHeaders({ Authorization: process.env.SENLY_FR40_BROWSER_AUTH });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await open(`J09?record=${profile}`);
  const turns = page.getByLabel("最大推理轮次");
  await turns.fill("7");
  const bumped = await page.request.patch(`${api}/api/v1/harness/profiles/${profile}`, {
    headers: { Authorization: process.env.SENLY_FR40_BROWSER_AUTH, "If-Match": '"1"' },
    data: { expected_version: "1", max_turns: 8 },
  });
  assert.equal(bumped.status(), 200);
  await page.getByRole("button", { name: "保存配置" }).click();
  await page.getByRole("heading", { name: "配置版本已更新" }).waitFor();
  assert.equal(await turns.inputValue(), "7");
  await page.getByRole("button", { name: "保留输入并使用当前版本" }).click();
  const save = page.waitForResponse(response => response.request().method() === "PATCH" && response.status() === 200);
  await page.getByRole("button", { name: "保存配置" }).click();
  await save;
  await page.reload();
  await turns.waitFor();
  assert.equal(await turns.inputValue(), "7");
  console.log("J09 quoted If-Match conflict retains edits, save and refresh");

  for (const width of [1440, 1280, 1100, 960, 760, 600, 420, 375]) {
    await page.setViewportSize({ width, height: width === 1440 ? 1000 : 720 });
    await page.locator(".gov-split").waitFor();
    const layout = await page.locator(".gov-split").evaluate(node => ({
      columns: getComputedStyle(node).gridTemplateColumns.split(" ").length,
      pageWidth: document.documentElement.clientWidth,
      scrollWidth: document.documentElement.scrollWidth,
    }));
    assert.equal(layout.columns, width > 960 ? 2 : 1, `J09 columns at ${width}`);
    assert.ok(layout.scrollWidth <= layout.pageWidth, `J09 overflow at ${width}`);
  }
  console.log("J09 computed grid and viewport width across eight breakpoints");

  await open("J10", "developer");
  await page.getByRole("tab", { name: "PreToolUse" }).waitFor();
  assert.equal(await page.getByRole("tab").count(), 6);
  await page.getByRole("tab", { name: "PreToolUse" }).click();
  await page.getByText("企业强制底线", { exact: true }).waitFor();
  assert.ok(await page.getByRole("button", { name: "已启用" }).isDisabled());
  await page.getByRole("cell", { name: "POLICY_MATCH", exact: true }).waitFor();
  const auditLink = page.locator('a[href^="#/J12?run="]');
  await auditLink.click();
  await page.getByText("联系门店 [REDACTED] 核对库存", { exact: true }).waitFor();
  console.log("J10 six mount points, mandatory rule restriction and audit link to J12");

  await open("J11");
  await page.getByText("OSS07_GVISOR_PY312", { exact: true }).waitFor();
  await page.getByRole("heading", { name: "沙箱执行与销毁清理台账" }).waitFor();
  await page.getByRole("cell", { name: "Cleaned", exact: true }).waitFor();
  assert.equal(await page.getByRole("cell", { name: "0", exact: true }).count(), 1);
  console.log("J11 profile, process exit and cleanup receipt retrieved from PostgreSQL");

  await open("J12");
  await page.getByRole("heading", { name: "TrajectorySnapshot 时间线" }).waitFor();
  await page.getByText("联系门店 [REDACTED] 核对库存", { exact: true }).waitFor();
  assert.equal(await page.getByText("13800138000").count(), 0);
  console.log("J12 terminal trajectory retrieved with redacted contact");

  await open("J13");
  await page.getByRole("heading", { name: /OnlineEvalRule 在线抽样/ }).waitFor();
  await page.getByRole("button", { name: "暂停抽样" }).click();
  await page.getByRole("button", { name: "恢复抽样" }).waitFor();
  await page.reload();
  await page.getByRole("button", { name: "恢复抽样" }).waitFor();
  console.log("J13 online-rule pause persisted and read on refresh");

  await open("J09", "employee");
  await page.getByRole("alert").getByText("当前没有访问权限", { exact: true }).waitFor();
  console.log("J09 employee denied");
} finally {
  await browser.close();
  await app.close();
}
