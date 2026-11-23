import assert from "node:assert/strict";
import test from "node:test";
import RunListPage from "../../apps/web/src/features/runtime/RunListPage";
import { run_id, runView } from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";

test("FR12 R01 运行记录读取服务端筛选与搜索", async (t) => {
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/runs",
      response: () => ({
        items: [runView({ run_id })],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      }),
    },
  ]);
  page.renderPage(RunListPage, { screen_id: "R01" });
  await page.screen.findByText(run_id, {}, { timeout: 5000 });
  assert.ok(page.requests.some((request) => request.path === "/api/v1/runs"));
  page.fireEvent.click(page.screen.getByRole("tab", { name: "已完成" }));
  await page.waitFor(() =>
    assert.ok(
      page.requests.some(
        (request) =>
          request.url.searchParams.get("execution_state") === "Succeeded",
      ),
    ),
  );
  page.fireEvent.change(page.screen.getByLabelText("搜索运行"), {
    target: { value: "SIMULATED" },
  });
  await page.waitFor(() =>
    assert.ok(
      page.requests.some(
        (request) => request.url.searchParams.get("search") === "SIMULATED",
      ),
    ),
  );
});

test("FR12 R01拒绝展示其他组织的运行记录", async (t) => {
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/runs",
      response: {
        items: [
          runView({ organization_id: "00000000-0000-4000-8000-000000000777" }),
        ],
        next_cursor: null,
        as_of: "2026-11-17T02:00:03Z",
      },
    },
  ]);
  page.renderPage(RunListPage, { screen_id: "R01" });
  await page.screen.findByText("运行记录与当前范围不一致");
  assert.equal(page.screen.queryByText(run_id), null);
});

test("FR12 R01按原cursor翻页并在筛选变化后回到首项", async (t) => {
  const second_id = "00000000-0000-4000-8000-000000000119";
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/runs",
      response: (url: URL) => ({
        items: [
          runView({
            run_id: url.searchParams.has("cursor") ? second_id : run_id,
          }),
        ],
        next_cursor: url.searchParams.has("cursor")
          ? null
          : "SIMULATED-next-run",
        as_of: "2026-11-17T02:00:03Z",
      }),
    },
  ]);
  page.renderPage(RunListPage, { screen_id: "R01" });
  await page.screen.findByText(run_id);
  page.fireEvent.click(page.screen.getByRole("button", { name: "下一页" }));
  await page.screen.findByText(second_id);
  assert.equal(
    page.requests.at(-1)?.url.searchParams.get("cursor"),
    "SIMULATED-next-run",
  );
  page.fireEvent.click(page.screen.getByRole("tab", { name: "已完成" }));
  await page.screen.findByText(run_id);
  assert.equal(page.requests.at(-1)?.url.searchParams.get("cursor"), null);
  assert.equal(
    page.requests.at(-1)?.url.searchParams.get("execution_state"),
    "Succeeded",
  );
});
