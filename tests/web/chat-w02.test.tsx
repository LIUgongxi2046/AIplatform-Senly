import assert from "node:assert/strict";
import test from "node:test";
import ChatPage from "../../apps/web/src/features/chat/ChatPage";
import {
  ids,
  message,
  renderChatPage,
  respond,
  startChatServer,
  thread,
  turnResult,
  type RecordedRequest,
} from "./chat-harness";

function responsePage() {
  return { items: [], next_cursor: null, as_of: "2026-11-17T10:00:00Z" };
}

test("BDD-FR01-UI01 W02创建会话并发送真实问题", async (t) => {
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/threads" && request.method === "GET")
      return respond(response, 200, responsePage());
    if (request.path === "/api/v1/conversation/threads/first-turn" && request.method === "POST")
      return respond(response, 201, turnResult());
    if (request.path === `/api/v1/conversation/threads/${ids.thread}`)
      return respond(response, 200, {
        thread: thread(),
        messages: [message("User"), message("Assistant")],
      });
    if (request.path === `/api/v1/conversation/retrievals/${ids.retrieval}`)
      return respond(response, 200, turnResult().retrieval);
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const params = new URLSearchParams();
  const page = await renderChatPage(t, ChatPage, "W02", params, origin);
  await page.findByText("和 Senly 开始一项工作");
  page.fireEvent.change(page.getByLabelText("问题"), {
    target: { value: "门店经营日报需要由谁复核？" },
  });
  page.fireEvent.click(page.getByRole("button", { name: "发送问题" }));
  await page.waitFor(
    () => {
      assert.ok(
        requests.some(
          (item) =>
            item.path === "/api/v1/conversation/threads/first-turn" &&
            item.method === "POST",
        ),
      );
    },
    { timeout: 15000 },
  );
  assert.equal(requests.filter(item => item.method === "POST").length, 1);
  const turn = requests.find((item) =>
    item.path === "/api/v1/conversation/threads/first-turn",
  ) as RecordedRequest;
  assert.equal(JSON.parse(turn.body).capability, "自动选择能力");
  assert.equal(JSON.parse(turn.body).question, "门店经营日报需要由谁复核？");
  assert.equal(JSON.parse(turn.body).top_k, 5);
  assert.equal(JSON.parse(turn.body).expected_thread_version, "1");
});
