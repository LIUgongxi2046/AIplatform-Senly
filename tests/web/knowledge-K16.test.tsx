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

test("K16 企业知识读取授权目录并收藏当前资料", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K16", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /企业知识/));
  assert.ok(
    view.calls.some((call) =>
      call.url.startsWith("/api/v1/knowledge/documents?scope=ENTERPRISE"),
    ),
  );
  assert.ok(view.calls.some((call) => call.url.includes("favorites=true")));
  assert.match(text(view.container), /可查阅资料/);
  fireEvent.click(
    [...view.container.querySelectorAll("button")].find(
      (button) => button.textContent?.trim() === "收藏",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) => call.method === "POST" && call.url === "/api/v1/knowledge/favorites",
      ),
    ),
  );
});
