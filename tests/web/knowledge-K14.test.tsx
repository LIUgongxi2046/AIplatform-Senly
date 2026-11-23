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

test("K14 知识处理流水线读取配置、阶段并保存新版本", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K14",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /知识处理流水线/));
  assert.ok(view.calls.some((call) => call.url.endsWith("/pipeline")));
  assert.match(text(view.container), /解析器/);
  const size = view.container.querySelector<HTMLInputElement>('input[name="chunk_size"]')!;
  assert.equal(size.value, "650");
  fireEvent.change(size, { target: { value: "500" } });
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "POST" &&
          call.url.endsWith("/pipeline") &&
          (call.body as { config: { chunk_size: number } }).config.chunk_size === 500,
      ),
    ),
  );
});
