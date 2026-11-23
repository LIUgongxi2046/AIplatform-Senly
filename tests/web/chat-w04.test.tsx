import assert from "node:assert/strict";
import test from "node:test";
import ReferencePage from "../../apps/web/src/features/chat/ReferencePage";
import {
  errorBody,
  ids,
  renderChatPage,
  respond,
  startChatServer,
} from "./chat-harness";

const reference = {
  environment_id: ids.environment,
  organization_id: ids.organization,
  reference_id: ids.reference,
  doc_id: ids.document,
  doc_version: "2",
  version: "2",
  title: "门店运营手册",
  category: "制度与流程",
  source_name: "门店运营手册",
  source_version: "v3.2",
  source_locator: "第 12 页，第三章",
  section_path: ["第三章 · 经营日报"],
  locator: { line_start: 12, line_end: 14 },
  locator_label: "第三章 · 经营日报 · 第 12—14 行",
  excerpt: "次日经营日报由运营主管复核。",
  body: "每日营业结束后，门店应核对销售、退货、客流与库存记录。次日经营日报由运营主管复核，异常事项应明确责任人与处理期限。",
  acl_version: "2",
  retrieved_at: "2026-11-17T10:00:00Z",
  effective_from: "2026-10-18T00:00:00Z",
  effective_until: "2027-11-17T00:00:00Z",
  download_available: true,
  status: "Valid",
};

test("BDD-FR01-UI01 W04读取固定版本原文并提供独立下载入口", async (t) => {
  const { origin, requests } = await startChatServer(t, (request, response) => {
    if (request.path === `/api/v1/conversation/references/${ids.reference}`)
      return respond(response, 200, reference);
    return respond(response, 404, errorBody("SIMULATED_UNKNOWN", "不存在"));
  });
  const page = await renderChatPage(
    t,
    ReferencePage,
    "W04",
    new URLSearchParams({ reference: ids.reference, thread: ids.thread }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  const headings = await page.findAllByRole(
    "heading",
    { name: "门店运营手册" },
    { timeout: 15000 },
  );
  assert.ok(headings.length >= 2);
  assert.ok(page.getByText(/每日营业结束后/));
  assert.ok(page.getByText(/引用位置：.*第 12—14 行/));
  const download = page.getByRole("link", { name: "下载原文" });
  assert.equal(
    download.getAttribute("href"),
    `/api/v1/conversation/references/${ids.reference}/download`,
  );
  assert.ok(
    requests.some(
      (item) =>
        item.path === `/api/v1/conversation/references/${ids.reference}`,
    ),
  );
  assert.ok(page.getByRole("link", { name: "返回知识回答" }));
});

test("W04访问撤权结果显示拒绝状态并保留返回入口", async (t) => {
  const { origin } = await startChatServer(t, (request, response) => {
    if (request.path.startsWith("/api/v1/conversation/references/"))
      return respond(
        response,
        403,
        errorBody("CONVERSATION_REFERENCE_DENIED", "当前岗位不能读取该引用原件"),
      );
    return respond(response, 404, errorBody("SIMULATED_UNKNOWN", "不存在"));
  });
  const page = await renderChatPage(
    t,
    ReferencePage,
    "W04",
    new URLSearchParams({ reference: ids.reference }),
    origin,
  );
  await page.act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  await page.findByText(
    "当前没有访问权限",
    {},
    { timeout: 15000 },
  );
  assert.ok(page.getByText("当前岗位不能读取该引用原件"));
});
