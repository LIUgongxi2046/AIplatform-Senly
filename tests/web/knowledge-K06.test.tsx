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

test("K06 审核发布在草稿状态提交固定版本", async (t) => {
  t.after(cleanup);
  const draft = {
    ...documentView,
    status: "Draft",
    review_state: "Draft",
    published_version: null,
    published_at: null,
    doc_version: "1",
  };
  const view = await renderKnowledgeScreen(
    "K06",
    (request) =>
      request.url.includes("/submit")
        ? { status: 202, body: { submission_id: "50000000-0000-4000-8000-000000000001" } }
        : request.url.includes("/documents/")
          ? { body: draft }
          : defaultHandler(request),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /本次审核对象/));
  assert.match(text(view.container), /正文预览/);
  const checkbox = view.container.querySelector<HTMLInputElement>(
    'form input[type="checkbox"]',
  )!;
  fireEvent.click(checkbox);
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "POST" &&
          call.url.endsWith("/submit") &&
          (call.body as { doc_version: string }).doc_version === "1",
      ),
    ),
  );
});

test("K06 已提交版本显示等待审核并链接提交快照", async (t) => {
  t.after(cleanup);
  const submitted = {
    ...documentView,
    status: "Submitted",
    review_state: "PendingReview",
    submission_id: "50000000-0000-4000-8000-000000000001",
    doc_version: "1",
  };
  const view = await renderKnowledgeScreen(
    "K06",
    (request) => (request.url.includes("/documents/") ? { body: submitted } : defaultHandler(request)),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /等待知识审核人核对/));
  assert.ok(view.container.querySelector('a[href^="#K21"]'));
});
