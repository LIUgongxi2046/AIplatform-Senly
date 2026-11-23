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

test("K21 知识审核详情核对提交版本并提交审核决定", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K21",
    defaultHandler,
    { submission: "50000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /审核处理/));
  assert.ok(
    view.calls.some(
      (call) =>
        call.url ===
        "/api/v1/knowledge/review-queue/50000000-0000-4000-8000-000000000001",
    ),
  );
  const reason = view.container.querySelector<HTMLTextAreaElement>('textarea[name="reason"]')!;
  fireEvent.change(reason, { target: { value: "正文、来源与查阅范围核对通过" } });
  fireEvent.click(
    view.container.querySelector<HTMLInputElement>('input[name="confirmed"]')!,
  );
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "POST" &&
          call.url.endsWith("/review") &&
          (call.body as { reason: string }).reason.includes("核对通过"),
      ),
    ),
  );
});
