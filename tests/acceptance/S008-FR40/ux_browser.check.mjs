import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createServer } from "vite";

const organization = process.env.SENLY_FR40_BROWSER_ORG;
const api = process.env.SENLY_FR40_BROWSER_API;
const profile = process.env.SENLY_FR40_BROWSER_PROFILE;
const authorAuth = process.env.SENLY_FR40_BROWSER_AUTHOR;
const reviewerAuth = process.env.SENLY_FR40_BROWSER_REVIEWER;
const evalPass = process.env.SENLY_FR40_BROWSER_EVAL_PASS;
const appA = process.env.SENLY_FR40_BROWSER_APP_A;

const app = await createServer({
  configFile: false,
  cacheDir: ".research_work/verification/V180-ux-opt/vite-fr40-cache",
  server: { host: "127.0.0.1", port: 0, proxy: { "/api/v1/harness": api } },
});
await app.listen();
const address = app.httpServer.address();
const browser = await chromium.launch({ channel: "chrome", headless: true });

try {
  const open = (screen, role) =>
    `http://127.0.0.1:${address.port}/tests/acceptance/S008-FR40/browser.html?organization=${organization}&role=${role}#/${screen}`;

  const author = await browser.newPage({ extraHTTPHeaders: { Authorization: authorAuth } });
  await author.setViewportSize({ width: 1440, height: 1000 });

  // 3. Read failure displays 重新读取 and recovers when retried
  let failOnce = true;
  await author.route("**/api/v1/harness/offline-evaluations*", async (route) => {
    if (failOnce) {
      failOnce = false;
      await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ code: "UPSTREAM_UNAVAILABLE" }) });
      return;
    }
    await route.continue();
  });
  await author.goto(open(`J09?record=${profile}`, "developer"));
  await author.getByRole("button", { name: "重新读取" }).waitFor();
  await author.getByRole("button", { name: "重新读取" }).click();
  await author.getByText("库存异常处置助手").first().waitFor();

  // 3. Empty search state
  const search = author.getByLabel("检索离线评估");
  await search.fill("绝对不存在的应用名称");
  await author.getByText("未检索到可用离线评估").waitFor();
  assert.equal(await author.getByRole("button", { name: "核验离线门禁" }).isDisabled(), true);

  // 1. Search by full ID and select Passed evaluation without copying IDs
  await search.fill(evalPass);
  const radio = author.locator(`input[type="radio"][value="${evalPass}"]`);
  await radio.waitFor();
  await radio.check();
  await author.getByRole("button", { name: "核验离线门禁" }).click();
  await author.getByText("ReviewPending", { exact: true }).first().waitFor();
  await author.close();

  // Independent reviewer publishes and binds without copying application ID
  const reviewer = await browser.newPage({ extraHTTPHeaders: { Authorization: reviewerAuth } });
  await reviewer.setViewportSize({ width: 1440, height: 1000 });
  await reviewer.goto(open(`J09?record=${profile}`, "governance"));
  await reviewer.getByRole("button", { name: "独立签核发布" }).click();
  await reviewer.getByText("Published", { exact: true }).first().waitFor();
  await reviewer.getByText(`库存异常处置助手（${appA}）`, { exact: false }).waitFor();
  await reviewer.getByText(evalPass).waitFor();
  await reviewer.getByRole("button", { name: "确认绑定应用" }).click();
  await reviewer.getByText("Active", { exact: true }).first().waitFor();
  await reviewer.reload();
  await reviewer.getByText(`生效配置：${profile}`, { exact: false }).waitFor();
  await reviewer.close();
  console.log("UX Opt 4 J09 browser checks passed");
} finally {
  await browser.close();
  await app.close();
}
