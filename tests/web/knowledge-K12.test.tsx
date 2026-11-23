import assert from "node:assert/strict";
import test from "node:test";
import {
  compilationView,
  cleanup,
  defaultHandler,
  documentView,
  fireEvent,
  renderKnowledgeScreen,
  text,
  waitFor,
} from "./knowledge-harness";

test("K12 知识编译产物读取生成记录并编译当前版本", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K12",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /知识编译产物/));
  assert.ok(view.calls.some((call) => call.url.endsWith("/compilations")));
  assert.match(text(view.container), /生成记录/);
  fireEvent.click(
    [...view.container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "编译当前版本",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "POST" &&
          call.url.endsWith("/compile") &&
          (call.body as { format: string }).format === "Wiki",
      ),
    ),
  );
  assert.match(text(view.container), new RegExp(compilationView.compilation_id));
});
