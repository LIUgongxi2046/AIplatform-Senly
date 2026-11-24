import assert from "node:assert/strict";
import test from "node:test";
import ExecutionChainPage from "../../apps/web/src/features/runtime/ExecutionChainPage";
import {
  run_id,
  runView,
  snapshot,
  stepView,
  waitView,
} from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";

test("FR12 R05 执行链路按步骤顺序渲染时间线", async (t) => {
  const page = await setupRuntimePage(t, [
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    { path: `/api/v1/runs/${run_id}/spans`, response: { items: [] } },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: {
        items: [
          stepView(),
          stepView({
            step_id: "00000000-0000-4000-8000-000000000021",
            node_key: "review",
            status: "Waiting",
          }),
        ],
        as_of: "2026-11-17T02:00:03Z",
      },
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
  page.renderPage(ExecutionChainPage, {
    screen_id: "R05",
    params: { run: run_id },
  });
  await page.screen.findByRole("heading", { name: "执行链路" }, { timeout: 5000 });
  await page.screen.findByText(/01 compute/, {}, { timeout: 5000 });
  await page.screen.findByText(/02 review/, {}, { timeout: 5000 });
  assert.ok(
    page.screen
      .getAllByRole("link", { name: "技术运行详情" })[0]
      ?.getAttribute("href")
      ?.includes("R09"),
  );
});
