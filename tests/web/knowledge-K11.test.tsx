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

test("K11 知识工作空间加载编辑器并保存正文", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K11",
    defaultHandler,
    { document: documentView.doc_id },
  );
  await waitFor(() => assert.match(text(view.container), /知识工作空间/));
  const editor = view.container.querySelector<HTMLTextAreaElement>("#note-editor")!;
  assert.ok(editor);
  fireEvent.change(editor, {
    target: { value: "# 门店运营手册\n\n## 新增章节\n\n责任岗位：运营主管。" },
  });
  fireEvent.click(
    [...view.container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "保存草稿版本",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "PATCH" &&
          (call.body as { body: string }).body.includes("新增章节"),
      ),
    ),
  );
});
