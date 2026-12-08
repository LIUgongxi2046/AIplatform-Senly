import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createServer } from "vite";

const organization = process.env.SENLY_FR42_BROWSER_ORGANIZATION;
const inst1 = process.env.SENLY_FR42_BROWSER_INST1;
const drift1 = process.env.SENLY_FR42_BROWSER_DRIFT1;
const inst2 = process.env.SENLY_FR42_BROWSER_INST2;
const drift2a = process.env.SENLY_FR42_BROWSER_DRIFT2A;
const drift2b = process.env.SENLY_FR42_BROWSER_DRIFT2B;

const app = await createServer({
  configFile: false,
  cacheDir: ".research_work/verification/V180-ux-opt/vite-fr42-cache",
  server: {
    host: "127.0.0.1",
    port: 0,
    strictPort: true,
    proxy: { "/api/v1/plugins": process.env.SENLY_FR42_BROWSER_API },
  },
});
await app.listen();
const address = app.httpServer.address();
assert.equal(typeof address, "object");
const browser = await chromium.launch({ channel: "chrome", headless: true });

try {
  const url = (page, role, org = organization) =>
    `http://127.0.0.1:${address.port}/tests/acceptance/S008-FR42/browser.html?org=${org}&role=${role}#/${page}`;

  const devDenied = await browser.newPage({ extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_DEVELOPER } });
  await devDenied.goto(url("T17", "developer"));
  await devDenied.getByRole("alert").waitFor();
  assert.equal(await devDenied.getByRole("button", { name: "停用本组织全部插件调用" }).count(), 0);
  await devDenied.close();

  const dev = await browser.newPage({ extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_OFFICER } });
  await dev.goto(url("T17", "developer"));
  await dev.getByRole("button", { name: "停用本组织全部插件调用" }).waitFor();
  assert.equal(await dev.getByRole("button", { name: "停用本组织全部插件调用" }).isDisabled(), true);
  assert.equal(await dev.getByRole("button", { name: "全域紧急停用" }).isDisabled(), true);
  await dev.close();

  const page = await browser.newPage({ extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_OFFICER } });
  await page.goto(url("T17", "governance"));
  assert.equal(await page.getByRole("button", { name: "单组织停用" }).count(), 0);
  await page.getByRole("button", { name: "停用本组织全部插件调用" }).waitFor();
  await page.getByRole("button", { name: "全域紧急停用" }).waitFor();

  // 1. From second DriftBlocked installation row click 查看阻断
  const row2 = page.getByRole("row").filter({ hasText: inst2 });
  await row2.getByRole("link", { name: "查看阻断" }).click();
  await page.getByRole("heading", { name: "选择待重审的 MCP 阻断记录" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "签核当前发现并恢复" }).count(), 0);
  assert.equal(await page.getByRole("button", { name: "维持阻断并吊销" }).count(), 0);

  // Select second record (drift2b)
  await page.getByRole("row").filter({ hasText: drift2b }).getByRole("button", { name: "选择记录" }).click();
  await page.getByText("SIMULATED Inventory Secondary", { exact: true }).waitFor();
  const syncedUrl = page.url();
  assert.ok(syncedUrl.includes(`installation_id=${inst2}`) && syncedUrl.includes(`record=${drift2b}`));

  // Refresh & reopen copied link
  await page.reload();
  await page.getByText("SIMULATED Inventory Secondary", { exact: true }).waitFor();
  await page.getByText(inst2, { exact: true }).waitFor();
  const reopened = await browser.newPage({ extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_OFFICER } });
  await reopened.goto(syncedUrl);
  await reopened.getByText("SIMULATED Inventory Secondary", { exact: true }).waitFor();
  await reopened.close();

  // Revoke selected record, confirm dialog shows service, installation, drift, and outcome
  await page.getByRole("button", { name: "维持阻断并吊销" }).click();
  const revokeDialog = page.getByRole("dialog", { name: "确认吊销" });
  await revokeDialog.getByText("SIMULATED Inventory Secondary", { exact: true }).waitFor();
  await revokeDialog.getByText(inst2).waitFor();
  await revokeDialog.getByText("维持阻断并吊销该 MCP 服务").waitFor();
  await revokeDialog.getByLabel("吊销原因").fill("UX场景吊销选中记录");
  await revokeDialog.getByRole("button", { name: "确认吊销" }).click();
  await page.getByText("EmergencyDisabled", { exact: true }).waitFor();

  // Verify inst1 still DriftBlocked
  await page.goto(url(`T18?installation_id=${inst1}`, "governance"));
  await page.getByText(drift1, { exact: true }).waitFor();
  await page.getByText("DriftBlocked", { exact: true }).waitFor();

  // 3. Mismatched or missing record must not display other record's actions
  await page.goto(url(`T18?installation_id=${inst2}&record=${drift1}`, "governance"));
  await page.getByRole("heading", { name: "当前阻断记录不可处理" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "签核当前发现并恢复" }).count(), 0);
  assert.equal(await page.getByRole("button", { name: "维持阻断并吊销" }).count(), 0);

  await page.goto(url(`T18?installation_id=${inst2}&record=00000000-0000-0000-0000-000000000099`, "governance"));
  await page.getByRole("heading", { name: "当前阻断记录不可处理" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "维持阻断并吊销" }).count(), 0);

  // 2. Organization disable: check count & cancel sends no request
  await page.goto(url("T17", "governance"));
  let disableRequests = 0;
  await page.route("**/api/v1/plugins/emergency-disable", async (route) => {
    disableRequests += 1;
    await route.continue();
  });
  await page.getByRole("button", { name: "停用本组织全部插件调用" }).click();
  const orgDialog = page.getByRole("dialog", { name: "确认停用本组织全部插件调用" });
  await orgDialog.getByText("SIMULATED 主组织").waitFor();
  await orgDialog.getByText("1 个").waitFor();
  await orgDialog.getByText("确认后，本组织不能发起新的插件调用。").waitFor();
  await orgDialog.getByRole("button", { name: "关闭" }).click();
  assert.equal(disableRequests, 0);

  // Switch organization clears stale confirmation dialog
  await page.getByRole("button", { name: "停用本组织全部插件调用" }).click();
  await orgDialog.waitFor();
  await page.goto(url("T17", "governance", "00000000-0000-0000-0000-000000000002"));
  assert.equal(await page.getByRole("dialog").count(), 0);

  // Impact failure fallback keeps emergency disable capability
  await page.goto(url("T17", "governance"));
  await page.route("**/api/v1/plugins/emergency-disable/impact", (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ code: "IMPACT_UNAVAILABLE" }) }),
  );
  await page.getByRole("button", { name: "停用本组织全部插件调用" }).click();
  await orgDialog.getByText("影响数量暂不可用", { exact: false }).first().waitFor();
  await orgDialog.getByLabel("停用原因").fill("计数失败仍执行组织停用");
  await orgDialog.getByLabel("确认影响范围").check();
  await orgDialog.getByRole("button", { name: "确认停用" }).click();
  await page.getByText("已停用当前组织", { exact: false }).waitFor();
  await page.getByText("范围：ORGANIZATION", { exact: false }).waitFor();
  await page.getByText("审计编号：", { exact: false }).waitFor();
  console.log("UX Opt 1 & 2 browser checks passed");
} finally {
  await browser.close();
  await app.close();
}
