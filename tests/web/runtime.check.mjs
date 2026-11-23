import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";
import { loadRuntimeConfig } from "./runtime-config.mjs";

const { configuration, configuration_sha256, dataset } =
  await loadRuntimeConfig();

async function readBrowserFixture() {
  return JSON.parse(await readFile(configuration.session_path, "utf8"));
}
let fixture = await readBrowserFixture();
assert.equal(dataset.environment_mode, "SIMULATED");
assert.equal(dataset.web_origin, configuration.web_origin);

async function control(operation, input = {}) {
  const response = await fetch(
    `${configuration.backend_origin}/__simulation/control`,
    {
      method: "POST",
      signal: AbortSignal.timeout(120000),
      headers: {
        "Content-Type": "application/json",
        "X-Simulation-Control": fixture.control_secret,
      },
      body: JSON.stringify({
        operation,
        ...input,
      }),
    },
  );
  assert.equal(response.status, 200, `SIMULATED控制操作${operation}`);
  return response.json();
}

async function readMessage(page, run_id) {
  return page.evaluate(async (id) => {
    const snapshotResponse = await fetch(`/api/v1/runs/${id}/snapshot`, {
      signal: AbortSignal.timeout(15000),
    });
    if (!snapshotResponse.ok)
      throw new Error(`快照读取状态${snapshotResponse.status}`);
    const snapshot = await snapshotResponse.json();
    const pointer = snapshot.resources.find(
      (item) => item.resource_type === "message",
    );
    if (!pointer) throw new Error("快照缺少消息资源");
    const resultResponse = await fetch(
      `/api/v1/results/${pointer.result_ref}`,
      { signal: AbortSignal.timeout(15000) },
    );
    if (!resultResponse.ok)
      throw new Error(`元数据读取状态${resultResponse.status}`);
    const result = await resultResponse.json();
    const contentResponse = await fetch(
      `/api/v1/results/${result.content.content_ref}`,
      { signal: AbortSignal.timeout(15000) },
    );
    if (!contentResponse.ok)
      throw new Error(`正文读取状态${contentResponse.status}`);
    const body = await contentResponse.json();
    return { run: snapshot.run, pointer, result, body };
  }, run_id);
}

test("AC-C05 仓库FR12与PostgreSQL身份的SIMULATED同源浏览器集成", async (t) => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  console.log(
    JSON.stringify({
      environment: "SIMULATED",
      browser: browser.version(),
      origin: dataset.web_origin,
      backend_origin: configuration.backend_origin,
      configuration_sha256,
      started_at: new Date().toISOString(),
    }),
  );
  let context;
  let page;
  let traffic;
  let streamRequests;
  let receivedEvents;
  let contextModules;
  let pageErrors;
  t.beforeEach(async () => {
    await context?.close();
    fixture = await readBrowserFixture();
    context = await browser.newContext({ ignoreHTTPSErrors: true });
    await context.addCookies(fixture.cookies);
    page = await context.newPage();
    const configurationResponse = await context.request.get(
      `${configuration.web_origin}/__simulated-c05-config`,
    );
    assert.equal(configurationResponse.status(), 200);
    assert.deepEqual(await configurationResponse.json(), {
      environment: "SIMULATED",
      configuration_sha256,
    });
    traffic = [];
    streamRequests = [];
    receivedEvents = [];
    contextModules = new Set();
    pageErrors = [];
    const devtools = await context.newCDPSession(page);
    await devtools.send("Network.enable");
    devtools.on("Network.eventSourceMessageReceived", (message) => {
      const event = JSON.parse(message.data);
      receivedEvents.push({
        event_id: event.event_id,
        sequence: event.sequence,
        event_type: event.event_type,
      });
    });
    page.on("pageerror", (error) => pageErrors.push(error.message));
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (url.pathname.endsWith("/events"))
        streamRequests.push({
          path: url.pathname,
          requested_at: new Date().toISOString(),
        });
    });
    page.on("response", (response) => {
      const url = new URL(response.url());
      if (url.pathname.endsWith("/src/app/context.ts"))
        contextModules.add(url.href);
      if (url.pathname.startsWith("/api/v1/"))
        traffic.push({
          path: url.pathname,
          method: response.request().method(),
          status: response.status(),
          received_at: new Date().toISOString(),
        });
    });
  });
  t.afterEach(async () => {
    console.log(
      JSON.stringify({
        scenario_observation: true,
        traffic,
        stream_requests: streamRequests,
        received_events: receivedEvents,
        context_modules: [...contextModules],
        connection: await page
          .locator('section[aria-label="任务运行记录"] > [role="status"]')
          .allTextContents(),
        page_errors: pageErrors,
      }),
    );
    assert.deepEqual(pageErrors, []);
  });
  t.after(() => context?.close());

  const openRun = async (run) => {
    const opened_at = new Date().toISOString();
    const params = new URLSearchParams({
      run: run.run_id,
      environment_id: dataset.environment_id,
      organization_id: dataset.organization_id,
    });
    await page.goto(`${dataset.web_origin}/#/L07?${params}`);
    await page
      .getByLabel("任务消息", { exact: true })
      .getByText("SIMULATED同源累计正文", { exact: true })
      .waitFor({ timeout: 15000 });
    await page
      .getByText("连接状态 streaming", { exact: true })
      .waitFor({ timeout: 30000 });
    assert.ok(
      traffic.some(
        (item) => item.path.endsWith("/events") && item.status === 200,
      ),
    );
    console.log(
      JSON.stringify({
        scenario: "initial-stream",
        run_id: run.run_id,
        opened_at,
        streaming_at: new Date().toISOString(),
        requests: streamRequests,
        responses: traffic.filter((item) => item.path.endsWith("/events")),
      }),
    );
  };

  await t.test(
    "完整HTTP结果接收、中文增量及当前版本取消保留Interrupted正文",
    async () => {
      const run = await control("new_run");
      await openRun(run);
      const initial = await readMessage(page, run.run_id);
      assert.equal(
        initial.result.schema_id,
        "urn:senly:lld:shared:1.0.0#/$defs/MessageResult",
      );
      assert.equal(
        initial.body.schema_id,
        "urn:senly:lld:shared:1.0.0#/$defs/MessageContent",
      );
      assert.equal(
        initial.body.content.message_version,
        initial.pointer.version,
      );
      assert.equal(initial.body.content.environment_id, dataset.environment_id);
      assert.equal(
        initial.body.content.organization_id,
        dataset.organization_id,
      );
      assert.equal(initial.body.content.run_id, run.run_id);
      assert.equal(initial.body.content.message_id, run.message_id);
      assert.equal(
        initial.body.content.next_part_index,
        initial.result.content.next_part_index,
      );
      assert.ok(
        traffic.some(
          (item) =>
            item.path === `/api/v1/results/${initial.pointer.result_ref}` &&
            item.status === 200,
        ),
      );
      assert.ok(
        traffic.some(
          (item) =>
            item.path ===
              `/api/v1/results/${initial.result.content.content_ref}` &&
            item.status === 200,
        ),
      );
      await control("append", { text: "，SIMULATED实际中文增量🙂" });
      const expected = "SIMULATED同源累计正文，SIMULATED实际中文增量🙂";
      await page
        .getByLabel("任务消息", { exact: true })
        .getByText(expected, { exact: true })
        .waitFor();
      const cancelled = page.waitForResponse(
        (response) =>
          response.url().endsWith(`/api/v1/runs/${run.run_id}/cancel`) &&
          response.request().method() === "POST",
      );
      await page
        .getByRole("button", { name: "取消任务执行", exact: true })
        .click();
      assert.equal((await cancelled).status(), 200);
      await page.getByText("任务已经取消", { exact: true }).waitFor();
      const final = await readMessage(page, run.run_id);
      assert.equal(final.run.execution_state, "Cancelled");
      assert.equal(final.result.content.status, "Interrupted");
      assert.equal(final.result.content.verified, false);
      assert.equal(final.body.content.text, expected);
      assert.equal(final.body.content.message_version, final.pointer.version);
      assert.equal(final.body.content.next_part_index, 2);
      await page.getByText("内容尚未完成", { exact: true }).waitFor();
      assert.equal(
        await page
          .getByLabel("任务消息", { exact: true })
          .getByText(expected, { exact: true })
          .count(),
        1,
      );
      assert.equal(
        traffic.filter(
          (item) => item.method === "POST" && item.path.endsWith("/cancel"),
        ).length,
        1,
      );
      console.log(
        JSON.stringify({
          scenario: "receive-append-cancel",
          run_id: run.run_id,
          message_id: run.message_id,
          final_version: final.run.version,
          message_version: final.pointer.version,
          result_requests: traffic.filter((item) =>
            item.path.startsWith("/api/v1/results/"),
          ),
          passed_at: new Date().toISOString(),
        }),
      );
    },
  );

  await t.test("浏览器连接中断后自动恢复原cursor并接收期间增量", async () => {
    const run = await control("new_run");
    await openRun(run);
    await context.setOffline(true);
    const disconnected = await control("disconnect_streams");
    assert.ok(Number(disconnected.disconnected_streams) > 0);
    await page
      .getByText("连接状态 interrupted", { exact: true })
      .waitFor({ timeout: 10000 });
    await control("append", { text: "，SIMULATED中断期间的累计内容" });
    await context.setOffline(false);
    const expected = "SIMULATED同源累计正文，SIMULATED中断期间的累计内容";
    await page
      .getByLabel("任务消息", { exact: true })
      .getByText(expected, { exact: true })
      .waitFor({ timeout: 15000 });
    await page.getByText("连接状态 streaming", { exact: true }).waitFor();
    assert.ok(streamRequests.length >= 2);
    assert.ok(
      traffic.some(
        (item) => item.path.endsWith("/events/cursor") && item.status === 204,
      ),
    );
    assert.equal(
      traffic.filter(
        (item) =>
          item.method === "POST" && item.path.startsWith("/api/v1/runs"),
      ).length,
      0,
    );
    assert.equal(
      await page
        .getByLabel("任务消息", { exact: true })
        .getByText(expected, { exact: true })
        .count(),
      1,
    );
    console.log(
      JSON.stringify({
        scenario: "automatic-recovery",
        run_id: run.run_id,
        subscriptions: streamRequests.length,
        passed_at: new Date().toISOString(),
      }),
    );
  });

  await t.test("当前身份撤权后停止恢复并拒绝元数据与正文读取", async () => {
    const run = await control("new_run");
    await openRun(run);
    const original = await readMessage(page, run.run_id);
    try {
      await control("revoke");
      await t.waitFor(
        () =>
          assert.ok(
            traffic.some(
              (item) => item.path === "/api/v1/session" && item.status === 403,
            ),
          ),
        { timeout: 15000, interval: 20 },
      );
      await t.waitFor(
        async () =>
          assert.equal(
            await page.getByLabel("任务消息", { exact: true }).count(),
            0,
          ),
        { timeout: 5000, interval: 20 },
      );
      const denied = await page.evaluate(
        async (refs) => {
          const results = [];
          for (const ref of refs) {
            const response = await fetch(`/api/v1/results/${ref}`, {
              signal: AbortSignal.timeout(15000),
            });
            const error = await response.json();
            results.push({ ref, status: response.status, code: error.code });
          }
          return results;
        },
        [original.pointer.result_ref, original.result.content.content_ref],
      );
      assert.ok(
        denied.every(
          (result) => result.status === 403 && typeof result.code === "string",
        ),
      );
      console.log(
        JSON.stringify({
          scenario: "current-revocation",
          environment_id: dataset.environment_id,
          organization_id: dataset.organization_id,
          run_id: run.run_id,
          message_id: run.message_id,
          denied,
          passed_at: new Date().toISOString(),
        }),
      );
    } finally {
      await control("restore");
    }
  });

  await t.test(
    "持久cursor到期后自动处理410并从新快照接收累计正文",
    async () => {
      const run = await control("new_run");
      await openRun(run);
      const short = await control("append_with_short_cursor", {
        text: "，SIMULATED短期游标正文",
      });
      assert.equal(short.cursor_retention_seconds, 12);
      const beforeExpiry = "SIMULATED同源累计正文，SIMULATED短期游标正文";
      await page
        .getByLabel("任务消息", { exact: true })
        .getByText(beforeExpiry, { exact: true })
        .waitFor({ timeout: 20000 });
      await t.waitFor(
        () =>
          assert.ok(
            traffic.some(
              (item) =>
                item.path.endsWith("/events/cursor") && item.status === 410,
            ),
          ),
        { timeout: 25000, interval: 20 },
      );
      await control("append", { text: "，SIMULATED持久cursor到期后内容" });
      const expected = beforeExpiry + "，SIMULATED持久cursor到期后内容";
      await page
        .getByLabel("任务消息", { exact: true })
        .getByText(expected, { exact: true })
        .waitFor({ timeout: 20000 });
      await page.getByText("连接状态 streaming", { exact: true }).waitFor();
      assert.ok(
        traffic.some(
          (item) => item.path.endsWith("/events/cursor") && item.status === 410,
        ),
      );
      assert.ok(
        traffic.filter(
          (item) => item.path.endsWith("/snapshot") && item.status === 200,
        ).length >= 2,
      );
      assert.equal(
        await page
          .getByLabel("任务消息", { exact: true })
          .getByText(expected, { exact: true })
          .count(),
        1,
      );
      assert.equal(
        traffic.filter(
          (item) =>
            item.method === "POST" && item.path.startsWith("/api/v1/runs"),
        ).length,
        0,
      );
      console.log(
        JSON.stringify({
          scenario: "expired-cursor-rebuild",
          run_id: run.run_id,
          cursor_expired: true,
          snapshots: traffic.filter((item) => item.path.endsWith("/snapshot"))
            .length,
          passed_at: new Date().toISOString(),
        }),
      );
    },
  );

  await t.test(
    "有效会话切换主体后清理原范围内容与缓存并读取当前身份",
    async () => {
      const run = await control("new_run");
      await openRun(run);
      assert.equal(contextModules.size, 1);
      const contextModule = [...contextModules][0];
      const cached = await page.evaluate(async (moduleURL) => {
        const { queryClient } = await import(moduleURL);
        return queryClient.getQueryCache().findAll({ queryKey: ["scope"] })
          .length;
      }, contextModule);
      assert.ok(cached > 0);
      try {
        const selected = await control("switch_secondary");
        assert.equal(selected.principal_id, dataset.secondary_principal_id);
        fixture = await readBrowserFixture();
        await context.clearCookies();
        await context.addCookies(fixture.cookies);
        await t.waitFor(
          async () =>
            assert.equal(
              await page.getByLabel("任务消息", { exact: true }).count(),
              0,
            ),
          { timeout: 15000, interval: 20 },
        );
        await page
          .getByRole("button", { name: "模拟第二员工的账户", exact: true })
          .waitFor({ timeout: 10000 });
        const current = await page.evaluate(async (moduleURL) => {
          const { contextStore, queryClient } = await import(moduleURL);
          return {
            principal_id:
              contextStore.store.getState().context?.principal_id ?? null,
            scoped_queries: queryClient
              .getQueryCache()
              .findAll({ queryKey: ["scope"] }).length,
          };
        }, contextModule);
        assert.notEqual(current.principal_id, dataset.principal_id);
        assert.equal(current.scoped_queries, 0);
        console.log(
          JSON.stringify({
            scenario: "principal-switch",
            original_principal_id: dataset.principal_id,
            current_principal_id: selected.principal_id,
            original_run_id: run.run_id,
            scoped_queries: current.scoped_queries,
            passed_at: new Date().toISOString(),
          }),
        );
      } finally {
        await control("switch_primary");
        fixture = await readBrowserFixture();
      }
    },
  );

  await t.test("原始持久事件重复递送后累计正文仅追加一次", async () => {
    const run = await control("new_run");
    await openRun(run);
    const initialSnapshots = traffic.filter((item) =>
      item.path.endsWith("/snapshot"),
    ).length;
    const initialEvents = receivedEvents.length;
    await control("wire_duplicate");
    await control("append", { text: "，SIMULATED重复事件检查" });
    await t.waitFor(
      () => assert.ok(receivedEvents.length >= initialEvents + 2),
      { timeout: 10000, interval: 20 },
    );
    const duplicate = receivedEvents.slice(initialEvents);
    assert.equal(duplicate[0].event_type, "message.delta");
    assert.equal(duplicate[0].event_id, duplicate[1].event_id);
    assert.equal(duplicate[0].sequence, duplicate[1].sequence);
    const expected = "SIMULATED同源累计正文，SIMULATED重复事件检查";
    await page
      .getByLabel("任务消息", { exact: true })
      .getByText(expected, { exact: true })
      .waitFor();
    assert.equal(
      traffic.filter((item) => item.path.endsWith("/snapshot")).length,
      initialSnapshots,
    );
    assert.equal(
      await page
        .getByLabel("任务消息", { exact: true })
        .getByText(expected, { exact: true })
        .count(),
      1,
    );
    console.log(
      JSON.stringify({
        scenario: "original-event-duplicate",
        run_id: run.run_id,
        duplicate,
        snapshots: initialSnapshots,
        passed_at: new Date().toISOString(),
      }),
    );
  });

  await t.test("原始持久事件出现序号缺口后重建同水位累计正文", async () => {
    const run = await control("new_run");
    await openRun(run);
    const initialSnapshots = traffic.filter((item) =>
      item.path.endsWith("/snapshot"),
    ).length;
    await control("wire_gap");
    await control("append", { text: "，SIMULATED第一项持久增量" });
    await control("append", { text: "，SIMULATED第二项持久增量" });
    const expected =
      "SIMULATED同源累计正文，SIMULATED第一项持久增量，SIMULATED第二项持久增量";
    await page
      .getByLabel("任务消息", { exact: true })
      .getByText(expected, { exact: true })
      .waitFor({ timeout: 10000 });
    await page.getByText("连接状态 streaming", { exact: true }).waitFor();
    assert.ok(
      traffic.filter(
        (item) => item.path.endsWith("/snapshot") && item.status === 200,
      ).length > initialSnapshots,
    );
    assert.ok(streamRequests.length >= 2);
    assert.equal(
      await page
        .getByLabel("任务消息", { exact: true })
        .getByText(expected, { exact: true })
        .count(),
      1,
    );
    const current = await readMessage(page, run.run_id);
    assert.equal(current.body.content.next_part_index, 3);
    assert.equal(current.body.content.text, expected);
    assert.equal(current.body.content.message_version, current.pointer.version);
    console.log(
      JSON.stringify({
        scenario: "original-event-gap",
        run_id: run.run_id,
        received_events: receivedEvents,
        snapshot_sequence: current.run.snapshot_sequence,
        message_version: current.pointer.version,
        passed_at: new Date().toISOString(),
      }),
    );
  });

  await t.test(
    "实际StepResult读取期间超过256项排队后重建且旧读取不能覆盖",
    async () => {
      const run = await control("new_run");
      await openRun(run);
      const initialSnapshots = traffic.filter((item) =>
        item.path.endsWith("/snapshot"),
      ).length;
      let held = false;
      let heldRequest;
      let release;
      const gate = new Promise((resolve) => {
        release = resolve;
      });
      const routeResult = async (route) => {
        const response = await route.fetch();
        const payload = await response.json();
        if (
          !held &&
          payload.schema_id ===
            "urn:senly:lld:runtime:1.0.0#/$defs/StepResult" &&
          payload.content.run_id === run.run_id &&
          payload.content.status === "Running"
        ) {
          held = true;
          heldRequest = route.request();
          await gate;
        }
        if (route.request().failure()) await route.abort("aborted");
        else await route.fulfill({ response });
      };
      await page.route("**/api/v1/results/**", routeResult);
      try {
        const running = await control("step_running");
        assert.equal(running.run_id, run.run_id);
        await t.waitFor(() => assert.equal(held, true), {
          timeout: 10000,
          interval: 20,
        });
        const suffix = "，SIMULATED排队增量";
        await control("append_many", { text: suffix, count: 258 });
        await t.waitFor(
          () => {
            assert.ok(
              receivedEvents.filter(
                (event) => event.event_type === "message.delta",
              ).length >= 257,
            );
            assert.ok(
              traffic.filter(
                (item) =>
                  item.path.endsWith("/snapshot") && item.status === 200,
              ).length > initialSnapshots,
            );
          },
          { timeout: 120000, interval: 20 },
        );
        const expected = "SIMULATED同源累计正文" + suffix.repeat(258);
        await page
          .getByLabel("任务消息", { exact: true })
          .getByText(expected, { exact: true })
          .waitFor({ timeout: 30000 });
        await page.getByText("连接状态 streaming", { exact: true }).waitFor();
        assert.ok(
          traffic.filter(
            (item) => item.path.endsWith("/snapshot") && item.status === 200,
          ).length > initialSnapshots,
        );
        assert.ok(streamRequests.length >= 2);
        await t.waitFor(() => assert.ok(heldRequest.failure()), {
          timeout: 10000,
          interval: 20,
        });
        release();
        await page.unrouteAll({ behavior: "wait" });
        const current = await readMessage(page, run.run_id);
        assert.equal(current.body.content.next_part_index, 259);
        assert.equal(current.body.content.text, expected);
        assert.equal(
          await page
            .getByLabel("任务消息", { exact: true })
            .getByText(expected, { exact: true })
            .count(),
          1,
        );
        assert.equal(await page.getByRole("alert").count(), 0);
        console.log(
          JSON.stringify({
            scenario: "persistent-queue-rebuild",
            run_id: run.run_id,
            step_id: running.step_id,
            received_events: receivedEvents.length,
            snapshot_sequence: current.run.snapshot_sequence,
            message_version: current.pointer.version,
            next_part_index: current.body.content.next_part_index,
            passed_at: new Date().toISOString(),
          }),
        );
      } finally {
        release();
        await page.unrouteAll({ behavior: "wait" });
      }
    },
  );
});
