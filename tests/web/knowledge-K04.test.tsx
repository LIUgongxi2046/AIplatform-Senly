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

test("K04 知识正文读取文档、版本、分段与索引并保存草稿", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K04",
    defaultHandler,
    { document: "40000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /知识正文/));
  assert.ok(view.container.querySelector(".vault-layout"));
  assert.match(text(view.container), /门店运营手册/);
  assert.match(text(view.container), /每日工作时间表/);
  assert.ok(
    view.calls.some(
      (call) =>
        call.url ===
        "/api/v1/knowledge/documents/40000000-0000-4000-8000-000000000001/versions",
    ),
  );
  assert.ok(
    view.calls.some((call) => call.url.includes("/chunks")) &&
      view.calls.some((call) => call.url.includes("/index")),
  );

  const save = [...view.container.querySelectorAll("button")].find(
    (button) => button.textContent?.trim() === "保存草稿版本",
  )!;
  fireEvent.click(save);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "PATCH" &&
          call.url ===
            "/api/v1/knowledge/documents/40000000-0000-4000-8000-000000000001",
      ),
    ),
  );
});

test("K04 只读资料不提供保存操作", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen(
    "K04",
    (request) =>
      request.url.includes("/documents/")
        ? {
            body: {
              ...defaultHandler(request).body,
              can_edit: false,
              status: "Published",
            },
          }
        : defaultHandler(request),
    { document: "40000000-0000-4000-8000-000000000001" },
  );
  await waitFor(() => assert.match(text(view.container), /只读/));
  const save = [...view.container.querySelectorAll("button")].find(
    (button) => button.textContent?.trim() === "保存草稿版本",
  )!;
  assert.equal(save.hasAttribute("disabled"), true);
});
