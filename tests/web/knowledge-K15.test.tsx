import assert from "node:assert/strict";
import test from "node:test";
import {
  cleanup,
  defaultHandler,
  fireEvent,
  renderKnowledgeScreen,
  text,
  waitFor,
} from "./knowledge-harness";

test("K15 我的上报读取本人提交并切换状态", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K15", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /区域活动资料清单/));
  assert.match(text(view.container), /我的上报/);
  assert.ok(view.calls.some((call) => call.url.startsWith("/api/v1/knowledge/submissions")));
  fireEvent.click(
    [...view.container.querySelectorAll("button.tab")].find(
      (button) => button.textContent?.trim() === "已入库",
    )!,
  );
  await waitFor(() => {
    assert.ok(
      view.calls.some((call) => call.url.includes("status=approved")),
    );
    assert.ok(view.container.querySelector('a[href^="#K18"]'));
  });
});
