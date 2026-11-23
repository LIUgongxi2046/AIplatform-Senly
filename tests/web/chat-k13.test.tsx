import assert from "node:assert/strict";
import test from "node:test";
import RetrievalTracePage from "../../apps/web/src/features/chat/RetrievalTracePage";
import {
  ids,
  renderChatPage,
  respond,
  retrieval,
  startChatServer,
} from "./chat-harness";

test("BDD-FR01-UI02 K13保留多轮检索轨迹与引用来源", async (t) => {
  const second = retrieval({
    retrieval_id: "00000000-0000-4000-8000-000000000015",
    question: "资料版本与适用范围",
    requested_version: "2",
    citations: [],
    results: [],
    status: "NoEvidence",
    evidence_sufficient: false,
    answer: "当前没有找到可用于回答的有效资料。",
  });
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === "/api/v1/conversation/retrievals")
      return respond(response, 200, {
        items: [retrieval(), second],
        next_cursor: null,
        as_of: "2026-11-17T10:00:00Z",
      });
    return respond(response, 404, { code: "SIMULATED_UNKNOWN" });
  });
  const page = await renderChatPage(
    t,
    RetrievalTracePage,
    "K13",
    new URLSearchParams({ project: "inventory", document: ids.document }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByRole(
    "heading",
    { name: "项目检索记录" },
    { timeout: 15000 },
  );
  assert.ok(
    (
      await page.findAllByText(
        /门店经营日报需要由谁复核/,
        {},
        { timeout: 15000 },
      )
    ).length > 0,
  );
  assert.ok(page.getAllByText(/检索完成/).length > 0);
  assert.ok(page.getAllByText(/没有证据/).length > 0);
  const citations = await page.findAllByRole("link", { name: "查看引用" });
  assert.ok(citations.length > 0);
  assert.equal(
    citations[0]!.getAttribute("href"),
    `/W04?reference=${ids.reference}`,
  );
  const run = page.getByRole("link", { name: "运行新的检索" });
  assert.ok(run.getAttribute("href")?.startsWith("/K10?project=inventory"));
  await page.waitFor(() =>
    assert.ok(
      requests.some(
        (item) =>
          item.path === "/api/v1/conversation/retrievals" &&
          new URLSearchParams(item.search).get("document_id") === ids.document,
      ),
    ),
  );
});
