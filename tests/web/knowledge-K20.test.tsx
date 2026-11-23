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

test("K20 企业知识审核读取审核队列并进入审核详情", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K20", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /待审核/));
  assert.match(text(view.container), /企业知识审核/);
  assert.ok(view.calls.some((call) => call.url.startsWith("/api/v1/knowledge/review-queue")));
  assert.ok(view.container.querySelector('a[href^="#K21?submission="]'));
  fireEvent.click(
    [...view.container.querySelectorAll("button.tab")].find(
      (button) => button.textContent?.trim() === "已入库",
    )!,
  );
  await waitFor(() =>
    assert.ok(view.calls.some((call) => call.url.includes("status=approved"))),
  );
});
