import assert from "node:assert/strict";
import test from "node:test";
import {
  cleanup,
  defaultHandler,
  documentView,
  renderKnowledgeScreen,
  text,
  waitFor,
} from "./knowledge-harness";

test("K08 历史版本与引用读取版本、审核轨迹和引用授权状态", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K08",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /历史版本与引用/));
  assert.ok(
    view.calls.some(
      (call) => call.url.endsWith("/versions") && call.method === "GET",
    ),
  );
  assert.ok(view.calls.some((call) => call.url.endsWith("/references")));
  assert.match(text(view.container), /审核轨迹/);
  assert.match(text(view.container), /当前可访问/);
  assert.match(text(view.container), /第 1–6 行/);
});

test("K08 引用读取被拒绝时显示无权限", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K08",
    (request) =>
      request.url.endsWith("/references")
        ? {
            status: 403,
            body: {
              code: "KNOWLEDGE_DENIED",
              request_id: "90000000-0000-4000-8000-000000000001",
              message: "当前主体没有引用查看权限",
              recovery_action: "READ_CURRENT",
              retryable: false,
              related_refs: [],
            },
          }
        : defaultHandler(request),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /当前没有访问权限/));
});
