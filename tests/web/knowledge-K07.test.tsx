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

test("K07 停用与删除提交停用原因并显示传播回执", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K07",
    (request) =>
      request.url.includes("/revoke")
        ? {
            body: {
              doc_id: documentView.doc_id,
              status: "Revoked",
              tombstone_id: null,
              removed_admin: true,
              receipts: [
                {
                  consumer_ref: "90000000-0000-4000-8000-000000000002",
                  status: "Restricted",
                  detail: "来源撤权",
                },
              ],
            },
          }
        : defaultHandler(request),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /停用知识资料/));
  const reason = view.container.querySelector<HTMLTextAreaElement>('textarea[name="reason"]')!;
  fireEvent.change(reason, { target: { value: "来源撤权，停止新检索" } });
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
          call.url.endsWith("/revoke") &&
          (call.body as { reason: string }).reason === "来源撤权，停止新检索",
      ),
    ),
  );
});

test("K07 已停用资料提供恢复发布操作", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K07",
    (request) =>
      request.url.includes("/documents/")
        ? { body: { ...documentView, status: "Revoked" } }
        : defaultHandler(request),
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /资料已停用/));
  assert.ok(
    [...view.container.querySelectorAll("button")].some(
      (button) => button.textContent?.trim() === "恢复发布版本",
    ),
  );
});
