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

test("L09 版本冲突处理读取冲突并保留草稿", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("L09", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /资料存在更新版本/));
  assert.ok(view.calls.some((call) => call.url === "/api/v1/knowledge/conflicts"));
  assert.match(text(view.container), /本地版本/);
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.method === "POST" &&
          call.url.endsWith("/resolve") &&
          (call.body as { resolution: string }).resolution === "DraftKept",
      ),
    ),
  );
});

test("L09 没有冲突记录时显示空白状态", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("L09", (request) =>
    request.url === "/api/v1/knowledge/conflicts"
      ? { body: { items: [], as_of: "2026-11-08T02:00:00Z" } }
      : defaultHandler(request),
  );
  await waitFor(() => assert.match(text(view.container), /当前没有版本冲突记录/));
});
