import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { URL } from "node:url";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

test("FR12 正式 R02 与 R03 人工决定", async (t) => {
  const { configuration } = await loadRuntimeConfig();
  const { web_origin: origin } = configuration;
  const fixture = JSON.parse(
    await readFile(configuration.session_path, "utf8"),
  );
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  await context.addCookies(fixture.cookies);
  const page = await context.newPage();
  const control = async (operation) => {
    const cookies = await context.cookies(origin);
    const csrf = cookies.find(({ name }) => name === "senly_csrf");
    assert.ok(csrf);
    const result = await globalThis.fetch(
      `${configuration.backend_origin}/__simulation/control`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Cookie: cookies
            .map(({ name, value }) => `${name}=${value}`)
            .join("; "),
          Origin: origin,
          "X-CSRF-Token": csrf.value,
          "X-Simulation-Control": fixture.control_secret,
        },
        body: JSON.stringify({ operation }),
        signal: globalThis.AbortSignal.timeout(30000),
      },
    );
    assert.equal(result.status, 200, operation);
    return result.json();
  };
  const read = async (path) => {
    const response = await context.request.get(`${origin}${path}`);
    assert.equal(response.status(), 200, path);
    return response.json();
  };

  const operations = [
    {
      choice: "continue",
      decision: "APPROVE",
      wait: "Resolved",
      run: "Running",
    },
    { choice: "reject", decision: "REJECT", wait: "Rejected", run: "Rejected" },
  ];
  const cases = [];
  for (const operation of operations) {
    const created = await control("new_run");
    const { wait_id: waitId } = await control("create_human_wait");
    cases.push({ operation, created, waitId });
  }
  await page.goto(`${origin}/#/L02`, { waitUntil: "domcontentloaded" });
  for (const label of ["授权组织", "当前环境", "当前任职", "访问用途"]) {
    const select = page.getByLabel(label);
    const option = select.locator("option").nth(1);
    await option.waitFor({ state: "attached" });
    await select.selectOption(await option.getAttribute("value"));
  }
  await page.getByRole("button", { name: "进入工作空间" }).click();
  await page.waitForURL(/#\/(H01|W01)/);
  for (const { operation, created, waitId } of cases) {
    await t.test(operation.decision, async () => {
      const runPath = `/api/v1/runs/${created.run_id}`;
      const waits = () => read(`${runPath}/waits`);
      const snapshot = () => read(`${runPath}/snapshot`);
      const before = (await waits()).items.find(
        (item) => item.wait_id === waitId,
      );
      assert.equal(before.status, "Pending");
      assert.equal((await snapshot()).run.execution_state, "WaitingHuman");
      await page.goto(`${origin}/#/R02?run=${created.run_id}`);
      await page.getByRole("link", { name: "处理任务", exact: true }).click();
      await page
        .getByRole("heading", { name: "任务处理", exact: true })
        .waitFor();
      const layout = page.locator(".configuration.section-space");
      for (const viewport of [
        { width: 1440, height: 1000, columns: 2 },
        { width: 420, height: 720, columns: 1 },
      ]) {
        await page.setViewportSize({
          width: viewport.width,
          height: viewport.height,
        });
        const columns = await layout.evaluate(
          (element) =>
            element.ownerDocument.defaultView
              .getComputedStyle(element)
              .gridTemplateColumns.split(" ").length,
        );
        assert.equal(columns, viewport.columns);
      }
      await page.setViewportSize({ width: 1440, height: 1000 });
      await page.getByLabel("处理方式").selectOption(operation.choice);
      await page.getByLabel("处理依据").fill(before.step_id);
      const path = `/api/v1/waits/${waitId}/decisions`;
      const requests = [];
      const record = (request) => {
        if (
          request.method() === "POST" &&
          new URL(request.url()).pathname === path
        )
          requests.push(request);
      };
      page.on("request", record);
      const response = page.waitForResponse(
        (result) =>
          result.request().method() === "POST" &&
          new URL(result.url()).pathname === path,
      );
      await page
        .getByRole("button", { name: "确认处理", exact: true })
        .evaluate((button) => {
          button.click();
          button.click();
        });
      const receipt = await response;
      assert.equal(receipt.status(), 201);
      const decision = await receipt.json();
      await page.getByText(decision.decision_id, { exact: true }).waitFor();
      page.off("request", record);
      assert.equal(requests.length, 1);
      assert.deepEqual(requests[0].postDataJSON(), {
        decision: { kind: operation.decision },
        expected_version: before.version,
        parameter_hash: before.parameter_hash,
        evidence_refs: [before.step_id],
      });
      const after = (await waits()).items.find(
        (item) => item.wait_id === waitId,
      );
      assert.equal(after.status, operation.wait);
      assert.equal(after.version, decision.version);
      assert.equal(after.decision_ref, decision.decision_id);
      assert.equal(after.step_id, before.step_id);
      assert.ok(after.resolved_at);
      const updated = (await snapshot()).run;
      assert.equal(updated.run_id, created.run_id);
      assert.equal(updated.execution_state, operation.run);
      await page.reload();
      await page.getByText(decision.decision_id, { exact: true }).waitFor();
      const back = page.getByRole("link", {
        name: "返回任务详情",
        exact: true,
      });
      await back.waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: "确认处理", exact: true })
          .count(),
        0,
      );
      await back.click();
      await page
        .getByRole("heading", { name: "任务详情", exact: true })
        .waitFor();
      assert.equal(new URL(page.url()).hash.includes(created.run_id), true);
    });
  }
});
