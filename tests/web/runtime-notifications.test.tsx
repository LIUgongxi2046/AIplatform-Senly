import assert from "node:assert/strict";
import test from "node:test";
import NotificationsPage from "../../apps/web/src/features/runtime/NotificationsPage";
import { notificationView, principal_id, run_id } from "./runtime-fixtures";
import { setupRuntimePage } from "./runtime-page-harness";
import type { Fixture } from "./runtime-page-harness";

test("FR12 L04读取持久通知分页并在阅读回执确认后打开原事项", async (t) => {
  const first = Array.from({ length: 8 }, (_, index) =>
    notificationView({
      resource_id: `00000000-0000-4000-8000-${String(200 + index).padStart(12, "0")}`,
      title: `SIMULATED通知${index + 1}`,
    }),
  );
  const second = notificationView({
    resource_id: "00000000-0000-4000-8000-000000000208",
    source_kind: "CASE",
    source_resource_id: "00000000-0000-4000-8000-000000000300",
    source_run_id: null,
    title: "SIMULATED事项交接",
  });
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/notifications",
      response: (url: URL) => ({
        items: url.searchParams.has("cursor") ? [second] : first,
        next_cursor: url.searchParams.has("cursor") ? null : "SIMULATED-next",
        total_count: "9",
        as_of: "2026-11-17T02:00:03Z",
      }),
    },
    {
      method: "POST",
      path: `/api/v1/notifications/${second.resource_id}/acknowledge`,
      response: {
        ...second,
        version: "2",
        read_state: "READ",
        read_receipt_ref: "00000000-0000-4000-8000-000000000400",
        read_by: principal_id,
        read_at: "2026-11-17T02:01:00Z",
      },
    },
  ]);
  page.renderPage(NotificationsPage, { screen_id: "L04" });
  await page.screen.findByText("SIMULATED通知1");
  const unread = page.screen.getAllByText("未读", { selector: ".pill" });
  assert.equal(unread.length, 8);
  assert.equal(unread[0]?.className, "pill blue");
  assert.equal(unread[0]?.parentElement?.title, "待发送");
  assert.equal(page.requests[0]?.url.searchParams.get("kind"), "NOTIFICATION");
  assert.equal(page.requests[0]?.url.searchParams.get("limit"), "8");
  page.fireEvent.click(page.screen.getByRole("button", { name: "下一页" }));
  await page.screen.findByText("SIMULATED事项交接");
  assert.ok(
    page.requests.some(
      (item) => item.url.searchParams.get("cursor") === "SIMULATED-next",
    ),
  );
  const open = page.screen.getByRole("button", { name: "SIMULATED事项交接" });
  page.fireEvent.click(open);
  page.fireEvent.click(open);
  await page.waitFor(() =>
    assert.equal(
      window.location.hash,
      `#C11?case=${second.source_resource_id}`,
    ),
  );
  const writes = page.requests.filter((item) => item.method === "POST");
  assert.equal(writes.length, 1);
  assert.equal(writes[0]?.if_match, '"1"');
  assert.equal(typeof writes[0]?.request_key, "string");
  assert.deepEqual(writes[0]?.body, {
    version: "1",
    source_ref: second.event_id,
    reason: "查看通知并打开关联对象",
    displayed_revision: "1",
  });
});

test("FR12 L04向服务端提交阅读筛选和标题搜索", async (t) => {
  const message = notificationView();
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/notifications",
      response: (url: URL) => ({
        items:
          url.searchParams.has("read_state") || url.searchParams.has("search")
            ? []
            : [message],
        next_cursor: null,
        total_count:
          url.searchParams.has("read_state") || url.searchParams.has("search")
            ? "0"
            : "1",
        as_of: "2026-11-17T02:00:03Z",
      }),
    },
  ]);
  page.renderPage(NotificationsPage, { screen_id: "L04" });
  await page.screen.findByText(message.title);
  page.fireEvent.click(page.screen.getByRole("tab", { name: "已读" }));
  await page.screen.findByRole("heading", { name: "没有找到相关记录" });
  assert.ok(page.screen.getByText("调整筛选条件后重新查询"));
  assert.ok(
    page.screen.getByRole<HTMLButtonElement>("button", {
      name: "打开关联任务",
    }).disabled,
  );
  assert.ok(
    page.requests.some(
      (item) => item.url.searchParams.get("read_state") === "READ",
    ),
  );
  page.fireEvent.change(
    page.screen.getByRole("searchbox", { name: "搜索记录" }),
    {
      target: { value: "SIMULATED不存在的通知" },
    },
  );
  await page.waitFor(() =>
    assert.ok(
      page.requests.some(
        (item) =>
          item.url.searchParams.get("search") === "SIMULATED不存在的通知",
      ),
    ),
  );
  page.fireEvent.click(page.screen.getByRole("button", { name: "清除筛选" }));
  await page.screen.findByText(message.title);
  assert.equal(
    page.screen
      .getByRole("tab", { name: "全部" })
      .getAttribute("aria-selected"),
    "true",
  );
  const search = page.screen.getByRole<HTMLInputElement>("searchbox", {
    name: "搜索记录",
  });
  assert.equal(search.value, "");
  const latest = page.requests.at(-1);
  assert.equal(latest?.url.searchParams.has("read_state"), false);
  assert.equal(latest?.url.searchParams.has("search"), false);
});

test("FR12 L04阅读版本冲突后明确重读并提交新版本", async (t) => {
  const message = notificationView();
  let version = "1";
  const write: Fixture = {
    method: "POST",
    path: `/api/v1/notifications/${message.resource_id}/acknowledge`,
    status: 409,
    response: {
      code: "RESOURCE_VERSION_CONFLICT",
      request_id: run_id,
      message: "SIMULATED通知版本已经变化",
      recovery_action: "READ_CURRENT",
      retryable: false,
      related_refs: [],
    },
  };
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/notifications",
      response: () => ({
        items: [{ ...message, version }],
        next_cursor: null,
        total_count: "1",
      }),
    },
    write,
  ]);
  page.renderPage(NotificationsPage, { screen_id: "L04" });
  page.fireEvent.click(
    await page.screen.findByRole("button", { name: message.title }),
  );
  await page.screen.findByText("SIMULATED通知版本已经变化");
  assert.equal(window.location.hash, "#R01");
  version = "2";
  write.status = 200;
  write.response = {
    ...message,
    version: "3",
    read_state: "READ",
    read_by: principal_id,
    read_at: "2026-11-17T02:01:00Z",
    read_receipt_ref: "00000000-0000-4000-8000-000000000400",
  };
  page.fireEvent.click(
    page.screen.getByRole("button", { name: "重新读取通知" }),
  );
  page.fireEvent.click(
    await page.screen.findByRole("button", { name: message.title }),
  );
  await page.waitFor(() =>
    assert.equal(window.location.hash, `#R02?run=${run_id}`),
  );
  const writes = page.requests.filter((item) => item.method === "POST");
  assert.equal(writes.length, 2);
  assert.notEqual(writes[0]?.request_key, writes[1]?.request_key);
  assert.equal((writes[1]?.body as { version: string }).version, "2");
});

test("FR12 L04拒绝展示其他组织的通知", async (t) => {
  const page = await setupRuntimePage(t, [
    {
      path: "/api/v1/notifications",
      response: {
        items: [notificationView({ organization_id: run_id })],
        next_cursor: null,
      },
    },
  ]);
  page.renderPage(NotificationsPage, { screen_id: "L04" });
  await page.screen.findByText("通知结果与当前范围不一致");
  assert.equal(page.screen.queryByText("SIMULATED人工复核"), null);
});
