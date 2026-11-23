import assert from "node:assert/strict";
import test from "node:test";
import SearchPage from "../../apps/web/src/features/chat/SearchPage";
import {
  ids,
  renderChatPage,
  respond,
  startChatServer,
} from "./chat-harness";

test("BDD-FR01-UI02 L03全局搜索打开页面、知识与会话目标", async (t) => {
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/search")
      return respond(response, 200, {
        query: "门店",
        items: [
          {
            kind: "Knowledge",
            object_id: ids.document,
            title: "门店运营手册",
            detail: "制度与流程 · v2",
            href: `/K10?document=${ids.document}`,
          },
          {
            kind: "Thread",
            object_id: ids.thread,
            title: "门店制度查询",
            detail: "会话 · 知识查询",
            href: `/W03?thread=${ids.thread}`,
          },
        ],
        as_of: "2026-11-17T10:00:00Z",
      });
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const page = await renderChatPage(
    t,
    SearchPage,
    "L03",
    new URLSearchParams(),
    origin,
  );
  page.fireEvent.change(
    page.getByRole("searchbox", { name: "全局搜索" }),
    { target: { value: "门店" } },
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findAllByRole(
    "link",
    { name: /门店运营手册/ },
    { timeout: 15000 },
  );
  await page.findAllByRole(
    "link",
    { name: /门店制度查询/ },
    { timeout: 15000 },
  );
  const knowledgeLinks = page.getAllByRole("link", { name: /门店运营手册/ });
  assert.ok(
    knowledgeLinks[0]?.getAttribute("href")?.startsWith("/K10?document="),
  );
  const threadLinks = page.getAllByRole("link", { name: /门店制度查询/ });
  assert.ok(
    threadLinks[0]?.getAttribute("href")?.startsWith("/W03?thread="),
  );
  await page.waitFor(() =>
    assert.ok(
      requests.some(
        (item) =>
          item.path === "/api/v1/conversation/search" &&
          new URLSearchParams(item.search).get("q") === "门店",
      ),
    ),
  );
});
