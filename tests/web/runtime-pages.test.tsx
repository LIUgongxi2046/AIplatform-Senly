import assert from "node:assert/strict";
import test from "node:test";
import ArtifactsPage from "../../apps/web/src/features/runtime/ArtifactsPage";
import FlowRunRecordsPage from "../../apps/web/src/features/runtime/FlowRunRecordsPage";
import HumanInputTasksPage from "../../apps/web/src/features/runtime/HumanInputTasksPage";
import HumanTaskPage from "../../apps/web/src/features/runtime/HumanTaskPage";
import NodeConfigPage from "../../apps/web/src/features/runtime/NodeConfigPage";
import NodeRunRecordsPage from "../../apps/web/src/features/runtime/NodeRunRecordsPage";
import NotificationsPage from "../../apps/web/src/features/runtime/NotificationsPage";
import PendingItemsPage from "../../apps/web/src/features/runtime/PendingItemsPage";
import TechnicalRunPage from "../../apps/web/src/features/runtime/TechnicalRunPage";
import TriggersPage from "../../apps/web/src/features/runtime/TriggersPage";
import WorkbenchPage from "../../apps/web/src/features/runtime/WorkbenchPage";
import {
  artifactView,
  notificationView,
  result_ref,
  run_id,
  runView,
  snapshot,
  stepView,
  summary,
  technical,
  triggerView,
  waitView,
} from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";

test("FR12 其余页面读取SIMULATED接口并覆盖空白与交互状态", async (t) => {
  const page = await setupRuntimePage(t, [
    { path: "/api/v1/runtime/summary", response: summary() },
    {
      path: "/api/v1/notifications",
      response: {
        items: [notificationView()],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      },
    },
    {
      path: "/api/v1/runs",
      response: {
        items: [runView()],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      },
    },
    {
      path: `/api/v1/runs/${run_id}/technical`,
      response: technical(),
    },
    { path: `/api/v1/runs/${run_id}/spans`, response: { items: [] } },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: { items: [stepView()], as_of: "2026-11-17T02:00:03Z" },
    },
    {
      path: `/api/v1/runs/${run_id}/artifacts`,
      response: {
        items: [artifactView()],
        as_of: "2026-11-17T02:00:03Z",
      },
    },
    {
      path: `/api/v1/results/${result_ref}`,
      response: {
        result_ref,
        schema_id: "urn:senly:lld:runtime:1.0.0#/$defs/StepResult",
        schema_version: "1.0.0",
        content: {},
      },
    },
    {
      path: "/api/v1/triggers",
      response: {
        items: [triggerView()],
        as_of: "2026-11-17T02:00:03Z",
      },
    },
    {
      method: "POST",
      path: "/api/v1/triggers/trigger-schedule/state",
      response: triggerView({ enabled: false }),
      status: 201,
    },
    {
      path: "/api/v1/waits",
      response: {
        items: [waitView(), waitView({ wait_id: "00000000-0000-4000-8000-000000000031", kind: "UNKNOWN_WRITE" })],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      },
    },
    {
      path: `/api/v1/runs/${run_id}/waits`,
      response: {
        items: [waitView({ status: "Resolved" })],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      },
    },
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
  ]);

  page.renderPage(WorkbenchPage, { screen_id: "H01" });
  await page.screen.findByText("当前范围任务", {}, { timeout: 15000 });
  await page.waitFor(() =>
    assert.ok(
      page.requests.some(
        (request) => request.path === "/api/v1/runtime/summary",
      ),
    ),
  );
  page.cleanup();

  page.renderPage(NodeConfigPage, { screen_id: "F03" });
  await page.screen.findAllByRole("heading", { name: "节点配置" }, { timeout: 5000 });
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/technical`,
    ),
  );
  page.cleanup();

  page.renderPage(NodeRunRecordsPage, { screen_id: "F05" });
  await page.screen.findAllByRole(
    "heading",
    { name: "节点运行记录" },
    { timeout: 5000 },
  );
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/steps`,
    ),
  );
  page.cleanup();

  page.renderPage(ArtifactsPage, { screen_id: "D11" });
  await page.screen.findByRole(
    "button",
    { name: `步骤结果 · ${result_ref.slice(0, 8)}` },
    { timeout: 5000 },
  );
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/artifacts`,
    ),
  );
  page.cleanup();

  page.renderPage(TriggersPage, { screen_id: "F08" });
  await page.screen.findAllByText("trigger-schedule", {}, { timeout: 5000 });
  page.fireEvent.click(page.screen.getByRole("button", { name: "停用" }));
  await page.waitFor(() =>
    assert.ok(
      page.requests.some(
        (request) =>
          request.method === "POST" &&
          request.path === "/api/v1/triggers/trigger-schedule/state",
      ),
    ),
  );
  page.cleanup();

  page.renderPage(FlowRunRecordsPage, { screen_id: "F10" });
  await page.screen.findAllByRole(
    "heading",
    { name: "流程运行记录" },
    { timeout: 5000 },
  );
  assert.ok(page.requests.some((request) => request.path === "/api/v1/runs"));
  page.cleanup();

  page.renderPage(HumanInputTasksPage, { screen_id: "F13" });
  await page.screen.findAllByText("SIMULATED人工复核", {}, { timeout: 5000 });
  assert.ok(page.requests.some((request) => request.path === "/api/v1/waits"));
  page.cleanup();

  page.renderPage(NotificationsPage, { screen_id: "L04" });
  await page.screen.findByText("通知中心", {}, { timeout: 5000 });
  assert.ok(
    page.requests.some((request) => request.path === "/api/v1/notifications"),
  );
  page.cleanup();

  page.renderPage(PendingItemsPage, { screen_id: "L17" });
  await page.screen.findAllByText("未知提交结果", {}, { timeout: 5000 });
  assert.ok(
    page.requests.some((request) => request.path === "/api/v1/waits"),
  );
  page.cleanup();

  page.renderPage(TechnicalRunPage, {
    screen_id: "R09",
    params: { run: run_id },
  });
  await page.screen.findByText("执行节点", {}, { timeout: 5000 });
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/technical`,
    ),
  );
  page.cleanup();

  page.renderPage(HumanTaskPage, {
    screen_id: "R03",
    params: { run: run_id, wait: waitView().wait_id },
  });
  await page.screen.findByRole("heading", { name: "人工处理" }, { timeout: 5000 });
  assert.ok(
    page.requests.some(
      (request) => request.path === `/api/v1/runs/${run_id}/waits`,
    ),
  );
});
