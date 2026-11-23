import assert from "node:assert/strict";
import test from "node:test";
import StatusCheckPage from "../../apps/web/src/features/runtime/StatusCheckPage";
import { run_id, statusCheck, stepView } from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";

test("FR12 R08 任务状态核查显示四项状态依据", async (t) => {
  const page = await setupRuntimePage(t, [
    {
      path: `/api/v1/runs/${run_id}/status-check`,
      response: statusCheck(),
    },
    {
      path: `/api/v1/runs/${run_id}/steps`,
      response: { items: [stepView()], as_of: statusCheck().checked_at },
    },
    {
      path: `/api/v1/runs/${run_id}/waits`,
      response: {
        items: [],
        next_cursor: null,
        as_of: statusCheck().checked_at,
      },
    },
    {
      path: "/api/v1/artifacts",
      response: { items: [], next_cursor: null },
    },
  ]);
  page.renderPage(StatusCheckPage, {
    screen_id: "R08",
    params: { run: run_id },
  });
  await page.screen.findByRole(
    "heading",
    { name: "任务状态核查" },
    { timeout: 5000 },
  );
  for (const name of ["运行状态", "业务状态", "计量状态", "审计状态"])
    await page.screen.findByText(
      new RegExp(name + "依据"),
      {},
      { timeout: 5000 },
    );
  await page.screen.findByText("当前快照尚无计量回执");
  await page.screen.findByText("当前快照尚无审计证据");
  for (const name of ["四项状态依据", "关联成果", "处理进度", "关联记录"])
    await page.screen.findByRole("heading", { name, exact: true });
  assert.ok(
    page.screen
      .getByRole("link", { name: "返回任务详情" })
      .getAttribute("href")
      ?.includes(run_id),
  );
});
