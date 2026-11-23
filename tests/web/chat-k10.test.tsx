import assert from "node:assert/strict";
import test from "node:test";
import RetrievalTestPage from "../../apps/web/src/features/chat/RetrievalTestPage";
import {
  errorBody,
  ids,
  renderChatPage,
  respond,
  retrieval,
  startChatServer,
} from "./chat-harness";

test("BDD-FR01-UI02 K10检索测试返回片段与原文入口", async (t) => {
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/sources")
      return respond(response, 200, {
        items: [
          {
            doc_id: ids.document,
            title: "门店运营手册",
            category: "制度与流程",
            department_label: "广东运营中心",
            published_version: "2",
            source_name: "门店运营手册",
            source_version: "v3.2",
            effective_from: "2026-10-18T00:00:00Z",
            effective_until: "2027-11-17T00:00:00Z",
          },
        ],
        as_of: "2026-11-17T10:00:00Z",
      });
    if (request.path === "/api/v1/conversation/retrievals")
      return respond(response, 201, retrieval());
    return respond(response, 404, errorBody("SIMULATED_UNKNOWN", "不存在"));
  });
  const page = await renderChatPage(
    t,
    RetrievalTestPage,
    "K10",
    new URLSearchParams({ project: "inventory", document: ids.document }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByText(
    "门店运营手册 · v2",
    {},
    { timeout: 15000 },
  );
  page.fireEvent.click(page.getByRole("button", { name: "运行检索" }));
  await page.findByText("检索完成", {}, { timeout: 15000 });
  assert.ok(page.getByText(/词法召回与排序/));
  const links = await page.findAllByRole("link", { name: "查阅企业正文" });
  assert.ok(links.length > 0);
  assert.ok(
    links[0]!.getAttribute("href")?.startsWith(
      `/W04?reference=${ids.reference}`,
    ),
  );
  const request = requests.find(
    (item) =>
      item.path === "/api/v1/conversation/retrievals" &&
      item.method === "POST",
  );
  assert.ok(request);
  const body = JSON.parse(request.body);
  assert.equal(body.document_id, ids.document);
  assert.equal(body.doc_version, "2");
  assert.equal(body.top_k, 5);
});

test("K10来源版本变化显示正式冲突状态", async (t) => {
  const { origin } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/sources")
      return respond(response, 200, {
        items: [
          {
            doc_id: ids.document,
            title: "门店运营手册",
            category: "制度与流程",
            department_label: "广东运营中心",
            published_version: "2",
            source_name: "门店运营手册",
            source_version: "v3.2",
            effective_from: null,
            effective_until: null,
          },
        ],
        as_of: "2026-11-17T10:00:00Z",
      });
    if (request.path === "/api/v1/conversation/retrievals")
      return respond(
        response,
        409,
        errorBody("CONVERSATION_VERSION_CONFLICT", "知识版本已经变化"),
      );
    return respond(response, 404, errorBody("SIMULATED_UNKNOWN", "不存在"));
  });
  const page = await renderChatPage(
    t,
    RetrievalTestPage,
    "K10",
    new URLSearchParams({ document: ids.document }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByText(
    "门店运营手册 · v2",
    {},
    { timeout: 15000 },
  );
  page.fireEvent.click(page.getByRole("button", { name: "运行检索" }));
  await page.findByText("知识版本已经变化", {}, { timeout: 15000 });
});
