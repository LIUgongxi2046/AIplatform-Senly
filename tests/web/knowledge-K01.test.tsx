import assert from "node:assert/strict";
import test from "node:test";
import {
  cleanup,
  defaultHandler,
  fireEvent,
  renderKnowledgeScreen,
  text,
  waitFor,
  type RequestRecord,
} from "./knowledge-harness";

test("K01 我的知识读取个人知识并支持状态筛选与上报入口", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K01", defaultHandler);
  await waitFor(() => assert.match(text(view.container), /我的知识/));
  assert.ok(view.container.querySelector(".k7-access-band"));
  assert.ok(view.container.querySelector("#record-results") === null);
  assert.match(text(view.container), /门店运营手册/);
  assert.ok(
    view.calls.some((call) =>
      call.url.startsWith("/api/v1/knowledge/documents?scope=PERSONAL"),
    ),
  );

  fireEvent.click(
    [...view.container.querySelectorAll("button.tab")].find(
      (button) => button.textContent?.trim() === "审核中",
    )!,
  );
  await waitFor(() =>
    assert.ok(
      view.calls.some(
        (call) =>
          call.url.startsWith("/api/v1/knowledge/documents?scope=PERSONAL") &&
          call.url.includes("status=Submitted"),
      ),
    ),
  );
});

test("K01 无权限时显示拒绝状态", async (t) => {
  t.after(cleanup);
  const view = await renderKnowledgeScreen("K01", (request: RequestRecord) => ({
    status: 403,
    body: {
      code: "KNOWLEDGE_DENIED",
      request_id: "90000000-0000-4000-8000-000000000001",
      message: "当前主体没有知识查询权限",
      recovery_action: "READ_CURRENT",
      retryable: false,
      related_refs: [],
    },
  }));
  await waitFor(() => assert.match(text(view.container), /当前没有访问权限/));
});
