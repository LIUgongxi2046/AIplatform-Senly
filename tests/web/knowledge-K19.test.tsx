import assert from "node:assert/strict";
import test from "node:test";
import {
  cleanup,
  defaultHandler,
  documentView,
  fireEvent,
  renderKnowledgeScreen,
  text,
  waitFor,
} from "./knowledge-harness";

test("K19 企业知识详情读取发布正文和版本并收藏", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K19",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /发布正文/));
  assert.ok(view.calls.some((call) => call.url.includes("/documents/")));
  assert.ok(view.calls.some((call) => call.url.endsWith("/versions")));
  assert.match(text(view.container), /版本与来源/);
  assert.match(text(view.container), /可查阅版本/);
  fireEvent.click(
    [...view.container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "收藏",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) => call.method === "POST" && call.url === "/api/v1/knowledge/favorites",
      ),
    ),
  );
});
