import assert from "node:assert/strict";
import test from "node:test";
import RunDetailPage from "../../apps/web/src/features/runtime/RunDetailPage";
import {
  run_id,
  runView,
  snapshot,
  stepView,
  waitView,
} from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";
import type { Fixture } from "./runtime-page-harness";
import { artifactView } from "./assets-harness";

test("FR12 R02 任务详情读取快照、步骤与等待", async (t) => {
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/artifacts",
      response: { items: [], next_cursor: null, as_of: "2026-11-17T02:00:03Z" },
    },
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: { items: [stepView()], as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: `/api/v1/runs/${run_id}/waits`,
      response: {
        items: [waitView()],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      },
    },
  ]);
  page.renderPage(RunDetailPage, {
    screen_id: "R02",
    params: { run: run_id },
  });
  await page.screen.findByRole(
    "heading",
    { name: "任务详情" },
    { timeout: 5000 },
  );
  const runLabels = await page.screen.findAllByText(
    run_id,
    {},
    { timeout: 5000 },
  );
  assert.equal(runLabels.length, 2);
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/snapshot`,
    ),
  );
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/steps`,
    ),
  );
  assert.ok(page.screen.getByText("SIMULATED人工复核"));
  assert.ok(
    page.screen
      .getByRole("link", { name: "处理任务" })
      .getAttribute("href")
      ?.includes("R03"),
  );
});

test("FR12 R02关联成果按原任务分页并保留成果版本", async (t) => {
  const page = await setupRuntimePage(t, [
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: { items: [], as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: `/api/v1/runs/${run_id}/waits`,
      response: { items: [], next_cursor: null, as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: "/api/v1/artifacts",
      response: (url: URL) => ({
        items: [
          artifactView({
            environment_id: "00000000-0000-4000-8000-000000000005",
            organization_id: "00000000-0000-4000-8000-000000000002",
            source_run_id: run_id,
            artifact_version: url.searchParams.has("cursor") ? "2" : "1",
            purpose: url.searchParams.has("cursor")
              ? "SIMULATED第二页成果"
              : "SIMULATED第一页成果",
          }),
        ],
        next_cursor: url.searchParams.has("cursor") ? null : "SIMULATED-next",
        as_of: "2026-11-17T02:00:03Z",
      }),
    },
  ]);
  page.renderPage(RunDetailPage, { screen_id: "R02", params: { run: run_id } });
  await page.screen.findByText("SIMULATED第一页成果");
  page.fireEvent.click(page.screen.getByRole("button", { name: "下一页成果" }));
  await page.screen.findByText("SIMULATED第二页成果");
  const request = page.requests.find((item) =>
    item.url.searchParams.has("cursor"),
  );
  assert.equal(request?.url.searchParams.get("source_run_id"), run_id);
  assert.equal(request?.url.searchParams.get("cursor"), "SIMULATED-next");
  const href = page.screen
    .getByRole("link", { name: "查看当前成果" })
    .getAttribute("href");
  assert.ok(href?.startsWith("#W13?artifact="));
  assert.ok(href?.includes("version=2"));
  assert.equal(
    page.screen
      .getByRole("button", { name: "下一页成果" })
      .hasAttribute("disabled"),
    true,
  );
});

test("FR12 R02成果读取被拒绝时继续显示原任务信息", async (t) => {
  const page = await setupRuntimePage(t, [
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: { items: [], as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: `/api/v1/runs/${run_id}/waits`,
      response: { items: [], next_cursor: null, as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: "/api/v1/artifacts",
      status: 403,
      response: {
        code: "RESOURCE_ACCESS_DENIED",
        request_id: run_id,
        message: "SIMULATED成果授权已经撤销",
        recovery_action: "READ_CURRENT",
        retryable: false,
        related_refs: [],
      },
    },
  ]);
  page.renderPage(RunDetailPage, { screen_id: "R02", params: { run: run_id } });
  await page.screen.findByText("SIMULATED成果授权已经撤销");
  assert.ok(page.screen.getByRole("heading", { name: "任务信息" }));
  assert.ok(page.screen.getByRole("heading", { name: "处理进度" }));
  assert.equal(page.screen.queryByRole("link", { name: "查看当前成果" }), null);
});

test("FR12 R02成果读取失败后由员工明确重新读取", async (t) => {
  const artifacts: Fixture = {
    path: "/api/v1/artifacts",
    status: 503,
    response: {
      code: "RESOURCE_UNAVAILABLE",
      request_id: run_id,
      message: "SIMULATED成果服务暂不可用",
      recovery_action: "READ_CURRENT",
      retryable: false,
      related_refs: [],
    },
  };
  const page = await setupRuntimePage(t, [
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: { items: [], as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: `/api/v1/runs/${run_id}/waits`,
      response: { items: [], next_cursor: null, as_of: "2026-11-17T02:00:03Z" },
    },
    artifacts,
  ]);
  page.renderPage(RunDetailPage, { screen_id: "R02", params: { run: run_id } });
  await page.screen.findByText("SIMULATED成果服务暂不可用");
  assert.equal(
    page.requests.filter((item) => item.path === artifacts.path).length,
    1,
  );
  artifacts.status = 200;
  artifacts.response = {
    items: [],
    next_cursor: null,
    as_of: "2026-11-17T02:00:03Z",
  };
  page.fireEvent.click(
    page.screen.getByRole("button", { name: "重新读取成果" }),
  );
  await page.screen.findByText("当前任务尚未生成可交付成果。");
  assert.equal(
    page.requests.filter((item) => item.path === artifacts.path).length,
    2,
  );
});
