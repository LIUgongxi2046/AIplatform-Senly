import assert from "node:assert/strict";
import test from "node:test";
import CancelResumePage from "../../apps/web/src/features/runtime/CancelResumePage";
import { run_id, runView, snapshot } from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";

test("FR12 R04 取消等待回执并显示终态", async (t) => {
  const page = await setupRuntimePage(t, [
    { path: `/api/v1/runs/${run_id}/snapshot`, response: snapshot(runView()) },
    {
      method: "POST",
      path: `/api/v1/runs/${run_id}/cancel`,
      response: {
        run: runView({ execution_state: "Cancelled", version: "4" }),
        changed: true,
      },
      status: 202,
    },
    { path: `/api/v1/runs/${run_id}/continuations`, response: null },
  ]);
  page.renderPage(CancelResumePage, {
    screen_id: "R04",
    params: { run: run_id },
  });
  await page.screen.findByRole("heading", { name: "取消与恢复" });
  const reason = await page.screen.findByLabelText("处理依据");
  page.fireEvent.change(reason, {
    target: { value: "保留原结果并停止余项" },
  });
  page.fireEvent.click(page.screen.getByRole("button", { name: "确认处理" }));
  await page.screen.findAllByText(/任务已经取消/, {}, { timeout: 5000 });
  const request = page.requests.find(
    (item) => item.method === "POST" && item.path.endsWith("/cancel"),
  );
  assert.ok(request);
  assert.equal(request.url.pathname, `/api/v1/runs/${run_id}/cancel`);
});
