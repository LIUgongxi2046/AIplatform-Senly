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

test("K17 个人知识编辑读取个人资料并保存修订", async (t) => {
  t.after(cleanup);
  const personal = { ...documentView, scope: "PERSONAL" as const, status: "Draft" as const };
  const view = await renderKnowledgeScreen(
    "K17",
    (request) =>
      request.url.endsWith("/versions")
        ? defaultHandler(request)
        : request.url.includes("/documents/")
          ? { body: personal }
          : defaultHandler(request),
    { personal: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /个人知识/));
  assert.ok(view.calls.some((call) => call.url.includes("/documents/")));
  assert.match(text(view.container), /修订记录/);
  const title = view.container.querySelector<HTMLInputElement>('input[name="title"]')!;
  fireEvent.change(title, { target: { value: "经营日报人工补录要点 · 修订" } });
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "PATCH" &&
          (call.body as { title: string }).title.includes("修订"),
      ),
    ),
  );
});
