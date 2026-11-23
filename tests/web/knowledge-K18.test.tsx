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

test("K18 知识上报详情读取固定提交版本并支持撤回", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K18",
    defaultHandler,
    { submission: "50000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /提交正文/));
  assert.ok(
    view.calls.some(
      (call) =>
        call.url ===
        "/api/v1/knowledge/submissions/50000000-0000-4000-8000-000000000001",
    ),
  );
  assert.match(text(view.container), /个人工作副本/);
  fireEvent.click(
    [...view.container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "撤回上报",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) => call.method === "POST" && call.url.endsWith("/withdraw"),
      ),
    ),
  );
});
