import assert from "node:assert/strict";
import test from "node:test";
import HandoffPage from "../../apps/web/src/features/chat/HandoffPage";
import {
  handoff,
  ids,
  renderChatPage,
  respond,
  retrieval,
  startChatServer,
} from "./chat-harness";

function emptyPage() {
  return { items: [], next_cursor: null, as_of: "2026-11-17T10:00:00Z" };
}

test("BDD-FR01-UI01 W05从检索记录创建可接收的服务转交", async (t) => {
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === `/api/v1/conversation/retrievals/${ids.retrieval}`)
      return respond(response, 200, retrieval());
    if (request.path === "/api/v1/conversation/handoff-recipients")
      return respond(response, 200, {
        items: [
          {
            principal_id: ids.receiver,
            display_name: "模拟接收岗位",
            position_id: null,
            membership_id: "00000000-0000-4000-8000-000000000014",
          },
        ],
        as_of: "2026-11-17T10:00:00Z",
      });
    if (request.path === "/api/v1/conversation/handoffs" && request.method === "GET")
      return respond(response, 200, emptyPage());
    if (request.path === "/api/v1/conversation/handoffs" && request.method === "POST")
      return respond(response, 201, handoff());
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const page = await renderChatPage(
    t,
    HandoffPage,
    "W05",
    new URLSearchParams({ thread: ids.thread, retrieval: ids.retrieval }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByText("转交当前任务", {}, { timeout: 15000 });
  await page.findByRole(
    "option",
    { name: "模拟接收岗位" },
    { timeout: 15000 },
  );
  page.fireEvent.change(page.getByLabelText("接收岗位"), {
    target: { value: ids.receiver },
  });
  page.fireEvent.change(page.getByLabelText("接收岗位名称"), {
    target: { value: "内容负责人" },
  });
  page.fireEvent.change(page.getByLabelText("需要接收人处理的事项"), {
    target: { value: "需要内容负责人复核资料版本" },
  });
  page.fireEvent.click(page.getByRole("button", { name: "创建交接事项" }));
  await page.findByText(
    "交接已创建，等待接收人确认",
    {},
    { timeout: 15000 },
  );
  const request = requests.find(
    (item) =>
      item.path === "/api/v1/conversation/handoffs" &&
      item.method === "POST",
  );
  assert.ok(request);
  const body = JSON.parse(request.body);
  assert.equal(body.retrieval_id, ids.retrieval);
  assert.equal(body.receiver_id, ids.receiver);
  assert.equal(body.receiver_role, "内容负责人");
  assert.equal(body.reason, "需要内容负责人复核资料版本");
});

test("W05接收人确认交接并提交接收回执", async (t) => {
  const assigned = handoff({
    receiver_id: ids.principal,
    receiver_name: "模拟员工",
  });
  const accepted = handoff({
    receiver_id: ids.principal,
    receiver_name: "模拟员工",
    status: "Accepted",
    accepted_at: "2026-11-17T10:05:00Z",
    version: "2",
  });
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === `/api/v1/conversation/handoffs/${ids.handoff}`)
      return respond(response, 200, assigned);
    if (request.path === "/api/v1/conversation/handoff-recipients")
      return respond(response, 200, {
        items: [],
        as_of: "2026-11-17T10:00:00Z",
      });
    if (request.path === "/api/v1/conversation/handoffs" && request.method === "GET")
      return respond(response, 200, {
        items: [assigned],
        next_cursor: null,
        as_of: "2026-11-17T10:00:00Z",
      });
    if (
      request.path ===
        `/api/v1/conversation/handoffs/${ids.handoff}/accept` &&
      request.method === "POST"
    )
      return respond(response, 200, accepted);
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const page = await renderChatPage(
    t,
    HandoffPage,
    "W05",
    new URLSearchParams({ handoff: ids.handoff }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findAllByText(
    "需要内容负责人复核资料版本",
    {},
    { timeout: 15000 },
  );
  page.fireEvent.click(page.getByRole("button", { name: "确认接收" }));
  await page.waitFor(() => {
    assert.ok(
      requests.some(
        (item) =>
          item.path ===
            `/api/v1/conversation/handoffs/${ids.handoff}/accept` &&
          item.method === "POST",
      ),
    );
  });
  const request = requests.find((item) => item.path.endsWith("/accept"));
  assert.ok(request);
  assert.equal(JSON.parse(request.body).expected_version, "1");
  assert.deepEqual(JSON.parse(request.body), {
    expected_version: "1",
    reason: "接收当前交接事项并开始处理",
  });
});
