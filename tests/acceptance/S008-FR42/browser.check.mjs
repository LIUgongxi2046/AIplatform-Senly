import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { chromium } from "playwright";
import { createServer } from "vite";

const organization = process.env.SENLY_FR42_BROWSER_ORGANIZATION;
const record = process.env.SENLY_FR42_BROWSER_PACKAGE;
const drift = process.env.SENLY_FR42_BROWSER_DRIFT;
const asset = process.env.SENLY_FR42_BROWSER_ASSET;
const app = await createServer({
  configFile: false,
  cacheDir: ".research_work/verification/S008-FR42/vite-cache",
  server: {
    host: "127.0.0.1", port: 0, strictPort: true,
    proxy: { "/api/v1/plugins": process.env.SENLY_FR42_BROWSER_API },
  },
});
await app.listen();
const address = app.httpServer.address();
assert.equal(typeof address, "object");
const browser = await chromium.launch({ channel: "chrome", headless: true });
const secret = randomBytes(30).toString("base64url");
try {
  const url = (page, role) => `http://127.0.0.1:${address.port}/tests/acceptance/S008-FR42/browser.html?org=${organization}&role=${role}#/${page}`;
  const employee = await browser.newPage({ extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_EMPLOYEE } });
  await employee.goto(url("T15", "employee"));
  await employee.getByRole("button", { name: "查看清单" }).first().click();
  assert.equal(await employee.getByRole("link", { name: "按组织安装" }).count(), 0);
  assert.equal(await employee.getByRole("button", { name: "待审核" }).count(), 0);
  await employee.close();

  const developer = await browser.newPage({
    extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_DEVELOPER },
  });
  await developer.goto(url("T16", "developer"));
  await developer.getByRole("button", { name: "创建签名包" }).click();
  await developer.getByLabel("插件名称").fill("浏览器创建库存插件");
  await developer.getByLabel("已发布 Skill 修订 ID").fill(asset);
  await developer.getByLabel("PluginManifest（JSON）").fill(JSON.stringify({
    plugin_code: "inventory-browser", version: "1.0.0", entrypoint: "SKILL.md",
    skill_refs: ["inventory-exception:1"], mcp_tool_refs: ["inventory_status"],
    context_profile_ref: "InventoryContext:1", ontology_deps: ["StockBatch:1"],
    outbound_allowlist: ["https://unlisted.senly.test/inventory"],
  }));
  await developer.getByRole("button", { name: "签名并保存" }).click();
  await developer.getByRole("button", { name: "执行安全扫描" }).click();
  await developer.getByText("ScanFailed", { exact: true }).waitFor();
  assert.equal(await developer.getByRole("button", { name: "独立安全签核上架" }).isDisabled(), true);
  await developer.close();

  const page = await browser.newPage({ extraHTTPHeaders: { Authorization: process.env.SENLY_FR42_BROWSER_OFFICER } });
  await page.goto(url(`T16?record=${record}`, "governance"));
  const published = page.getByRole("button", { name: "已签核上架私有注册中心" });
  await published.waitFor();
  assert.equal(await published.isDisabled(), true);
  for (const width of [1440, 1280, 1100, 960, 760, 600, 420, 375]) {
    await page.setViewportSize({ width, height: width === 1440 ? 1000 : 720 });
    const cols = await page.locator(".gov-split").evaluate((node) =>
      getComputedStyle(node).gridTemplateColumns.split(" ").length);
    assert.equal(cols, width > 960 ? 2 : 1, `T16 grid at ${width}`);
  }

  await page.goto(url(`T17?record=${record}`, "governance"));
  await page.getByRole("button", { name: "按组织安装插件" }).click();
  await page.getByLabel("灰度比例").fill("30");
  await page.getByRole("button", { name: "确认保存" }).click();
  await page.getByRole("cell", { name: "30%" }).waitFor();
  await page.getByRole("button", { name: "全域紧急停用" }).click();
  const disable = page.getByRole("button", { name: "确认停用" });
  assert.equal(await disable.isDisabled(), true);
  await page.getByLabel("停用原因").fill("模拟检查全部组织停用");
  await page.getByLabel("确认影响范围").check();
  await disable.click();
  await page.getByText("已全域停用", { exact: false }).waitFor();
  await page.reload();
  await page.getByRole("row").filter({ hasText: record })
    .getByRole("cell", { name: "EmergencyDisabled" }).waitFor();

  await page.goto(url(`T18?record=${drift}`, "governance"));
  await page.getByText("/tools/inventory_status/description", { exact: false }).waitFor();
  await page.getByRole("button", { name: "维持阻断并吊销" }).click();
  await page.getByLabel("吊销原因").fill("模拟发现结果变化");
  await page.getByRole("button", { name: "确认吊销" }).click();
  await page.getByText("EmergencyDisabled", { exact: true }).waitFor();

  await page.goto(url(`T19?record=${record}`, "governance"));
  await page.getByLabel("IdP Token 端点").fill("https://idp.senly.test/oauth2/token");
  await page.getByLabel("Client ID").fill("inventory-browser");
  await page.getByLabel("委托 Scope（最小权限）").fill("inventory.read");
  await page.getByLabel("Client Secret（仅写入服务端托管）").fill(secret);
  const saved = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/plugins/credentials") && response.request().method() === "PUT");
  await page.getByRole("button", { name: "保存加密凭据引用" }).click();
  const reply = await saved;
  assert.equal(reply.status(), 200);
  assert.equal((await reply.text()).includes(secret), false);
  await page.reload();
  await page.getByText("sec_••••****", { exact: true }).waitFor();
  assert.equal(await page.getByLabel("Client Secret（仅写入服务端托管）").inputValue(), "");
  console.log("T15 权限、T16 签名扫描、只读和八个视口、T17 停用回读、T18 Diff 与吊销、T19 密钥写入和掩码回读通过");
} finally {
  await browser.close();
  await app.close();
}
