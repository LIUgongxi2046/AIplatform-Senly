import assert from "node:assert/strict";
import test from "node:test";
import ChatPage from "../../apps/web/src/features/chat/ChatPage";
import {
  ids,
  message,
  renderChatPage,
  respond,
  retrieval,
  startChatServer,
  thread,
} from "./chat-harness";

const feedback = {
  environment_id: ids.environment,
  organization_id: ids.organization,
  feedback_id: "00000000-0000-4000-8000-000000000013",
  retrieval_id: ids.retrieval,
  message_id: ids.message,
  principal_id: ids.principal,
  decision: "Adopted",
  status: "Open",
  reason: null,
  created_at: "2026-11-17T10:00:00Z",
  closed_at: null,
  closed_by: null,
  close_reason: null,
  version: "1",
};

test("BDD-FR01-UI01 W03显示引用、折叠处理过程并记录反馈", async (t) => {
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/threads")
      return respond(response, 200, {
        items: [thread()],
        next_cursor: null,
        as_of: "2026-11-17T10:00:00Z",
      });
    if (request.path === `/api/v1/conversation/threads/${ids.thread}`)
      return respond(response, 200, {
        thread: thread(),
        messages: [message("User"), message("Assistant")],
      });
    if (request.path === `/api/v1/conversation/retrievals/${ids.retrieval}`)
      return respond(response, 200, retrieval());
    if (request.path === "/api/v1/conversation/feedback")
      return respond(response, 201, feedback);
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const params = new URLSearchParams({ thread: ids.thread });
  const page = await renderChatPage(t, ChatPage, "W03", params, origin);
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByText(
    /次日经营日报由运营主管复核/,
    {},
    { timeout: 15000 },
  );
  const citation = page.getByRole("link", { name: /门店运营手册/ });
  assert.ok(
    citation
      .getAttribute("href")
      ?.startsWith(`/W04?reference=${ids.reference}`),
  );
  const process = page.view.container.querySelector("details.agent-process");
  assert.ok(process);
  assert.equal(process.hasAttribute("open"), false);
  page.fireEvent.click(page.getByText("Agent 处理过程"));
  assert.equal(process.hasAttribute("open"), true);
  await page.findByText(/词法召回与排序/);
  page.fireEvent.click(page.getByRole("button", { name: "有帮助" }));
  await page.findByText("反馈已记录", {}, { timeout: 15000 });
  const request = requests.find(
    (item) => item.path === "/api/v1/conversation/feedback",
  );
  assert.ok(request);
  assert.equal(JSON.parse(request.body).message_id, ids.message);
  assert.equal(JSON.parse(request.body).decision, "Adopted");
});

test("W03停止回答后保留取消状态且不展示成功回答", async (t) => {
  const { origin } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/threads")
      return respond(response, 200, {
        items: [thread({ message_count: 0, version: "1" })],
        next_cursor: null,
        as_of: "2026-11-17T10:00:00Z",
      });
    if (request.path === `/api/v1/conversation/threads/${ids.thread}`)
      return respond(response, 200, {
        thread: thread({ message_count: 0, current_retrieval_id: null }),
        messages: [],
      });
    if (request.path.endsWith("/turns")) {
      response.writeHead(200, { "Content-Type": "application/json" });
      return;
    }
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const page = await renderChatPage(
    t,
    ChatPage,
    "W03",
    new URLSearchParams({ thread: ids.thread }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByText("当前没有可读取的回答");
  page.fireEvent.change(page.getByLabelText("问题"), {
    target: { value: "正在等待的回答" },
  });
  page.fireEvent.click(page.getByRole("button", { name: "发送问题" }));
  await page.findByRole("button", { name: "停止回答" });
  page.fireEvent.click(page.getByRole("button", { name: "停止回答" }));
  await page.findByText("任务已经取消");
});
