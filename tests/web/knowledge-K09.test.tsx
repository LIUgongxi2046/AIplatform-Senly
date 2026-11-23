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

test("K09 知识分段与索引读取分段并重建索引", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K09",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /知识分段与索引/));
  assert.ok(view.calls.some((call) => call.url.includes("/chunks")));
  assert.match(text(view.container), /每日工作时间表/);
  assert.match(text(view.container), /重建当前版本索引/);
  fireEvent.click(
    [...view.container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "重建当前版本索引",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) => call.method === "POST" && call.url.includes("/index"),
      ),
    ),
  );
});

test("K09 索引未建立时提示先发布", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K09",
    (request) =>
      request.url.includes("/index")
        ? {
            body: {
              doc_id: documentView.doc_id,
              doc_version: "1",
              state: "NotStarted",
              manifest_id: null,
              profile_version: null,
              chunk_count: 0,
              error_message: null,
              built_at: null,
            },
          }
        : defaultHandler(request),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /尚未建立索引/));
});
