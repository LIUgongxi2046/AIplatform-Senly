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

test("K02 资料导入读取最近导入并在未选文件时明确失败", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K02", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /导入知识资料/));
  assert.ok(view.calls.some((call) => call.url === "/api/v1/knowledge/imports"));
  assert.match(text(view.container), /最近导入/);

  const form = view.container.querySelector("form")!;
  fireEvent.submit(form);
  await waitFor(() => assert.match(text(view.container), /请选择资料文件/));
});

test("K02 选择 Markdown 文件后创建导入记录并跳转解析页", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K02", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /导入知识资料/));
  const input = view.container.querySelector<HTMLInputElement>("#k2-source-files")!;
  const file = new File(["# 门店运营手册\n\n责任人：周敏"], "门店运营手册.md", {
    type: "text/markdown",
  });
  fireEvent.change(input, { target: { files: [file] } });
  await waitFor(() => assert.match(text(view.container), /门店运营手册.md/));
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) => call.url === "/api/v1/knowledge/imports" && call.method === "POST",
      ),
      text(view.container),
    ),
  );
  const call = view.calls.find(
    (item) => item.url === "/api/v1/knowledge/imports" && item.method === "POST",
  )!;
  assert.equal((call.body as { file_name: string }).file_name, "门店运营手册.md");
  assert.ok(call.key);
});
