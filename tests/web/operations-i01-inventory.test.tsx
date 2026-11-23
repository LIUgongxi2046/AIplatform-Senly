import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import {
  InventoryExceptionsPage,
  InventoryPage,
} from "../../apps/web/src/features/operations/InventoryListPage";
import {
  errorEnvelope,
  installFetch,
  inventoryPage,
  inventoryView,
  props,
  renderPage,
  summaryView,
} from "./operations-harness.tsx";

test("I01 读取库存异常与真实汇总并打开异常详情", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/inventory/exceptions/summary")) {
      return { body: summaryView() };
    }
    if (call.path.startsWith("/api/v1/inventory/exceptions?")) {
      return { body: inventoryPage([inventoryView()], 24) };
    }
    return undefined;
  });
  await renderPage(<InventoryPage {...props()} />, "/I01");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("维生素C片")));
  assert.ok(calls.some((call) => call.path.includes("/summary")));
  const listCall = calls.find((call) =>
    call.path.startsWith("/api/v1/inventory/exceptions?"),
  );
  assert.match(listCall?.path ?? "", /limit=8/);
  assert.doesNotMatch(listCall?.path ?? "", /status=/);
  assert.ok(screen.getByText("待处理异常"));
  assert.ok(screen.getAllByText("24").length > 0);
  assert.ok(screen.getByText("广州天河体育西店"));
  assert.ok(screen.getAllByText("待处理").length > 0);
  assert.ok(screen.getByRole("button", { name: "查看异常" }));
});

test("I01 状态筛选与搜索按服务端参数重新请求", async () => {
  const calls = installFetch((call) => {
    if (call.path.includes("/summary")) return { body: summaryView() };
    return { body: inventoryPage([inventoryView()], 1) };
  });
  await renderPage(<InventoryPage {...props()} />, "/I01");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("维生素C片")));
  fireEvent.click(screen.getByRole("tab", { name: "待审批" }));
  await waitFor(() =>
    assert.ok(calls.some((call) => call.path.includes("status=PendingApproval"))),
  );
  const search = screen.getByLabelText("搜索记录") as HTMLInputElement;
  fireEvent.change(search, { target: { value: "维生素" } });
  await waitFor(() =>
    assert.ok(
      calls.some((call) =>
        call.path.includes(`query=${encodeURIComponent("维生素")}`),
      ),
    ),
  );
});

test("I01 空白与无权限分别显示可恢复状态", async () => {
  installFetch((call) => {
    if (call.path.includes("/summary"))
      return { body: summaryView({ counts: {}, total: 0 }) };
    return { body: inventoryPage([], 0) };
  });
  const empty = await renderPage(<InventoryPage {...props()} />, "/I01");
  const { screen, waitFor, cleanup } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByText("没有找到相关记录")),
  );
  empty.unmount();
  cleanup();
  installFetch(() => ({
    status: 403,
    body: errorEnvelope("OPERATIONS_SCOPE_DENIED", "当前请求超出授权动作"),
  }));
  await renderPage(<InventoryPage {...props()} />, "/I01");
  await waitFor(() => assert.ok(screen.getByText("当前没有访问权限")));
});

test("I02 不读取汇总接口并保留库存异常栏目", async () => {
  const calls = installFetch(() => ({
    body: inventoryPage([inventoryView({ status: "PendingApproval", status_label: "待审批" })], 1),
  }));
  await renderPage(<InventoryExceptionsPage {...props()} />, "/I02");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("heading", { name: "库存异常" })),
  );
  assert.equal(
    calls.filter((call) => call.path.includes("/summary")).length,
    0,
  );
  assert.ok(screen.getAllByText("待审批").length > 0);
  assert.ok(screen.getByRole("link", { name: "返回库存供应链" }));
});
