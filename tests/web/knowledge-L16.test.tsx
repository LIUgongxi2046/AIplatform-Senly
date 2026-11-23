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

test("L16 资料索引任务读取索引状态并保存处理记录", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "L16",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /资料索引状态/));
  assert.ok(view.calls.some((call) => call.url.includes("/documents/")));
  assert.ok(view.calls.some((call) => call.url.includes("/index")));
  assert.match(text(view.container), /索引编号/);
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => assert.match(text(view.container), /处理记录已保存/));
});

test("L16 索引建立中显示进度", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "L16",
    (request) =>
      request.url.includes("/index")
        ? {
            body: {
              doc_id: documentView.doc_id,
              doc_version: "2",
              state: "Building",
              manifest_id: null,
              profile_version: "SIMULATED-index-v1",
              chunk_count: 36,
              error_message: null,
              built_at: null,
            },
          }
        : defaultHandler(request),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /资料正在建立索引/));
  assert.ok(view.container.querySelector("progress"));
});
