import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { InventoryCasePage } from "../../apps/web/src/features/operations/InventoryCasePage";
import {
  CASE_ID,
  errorEnvelope,
  installFetch,
  inventoryView,
  props,
  recommendationView,
  renderPage,
} from "./operations-harness.tsx";

const SEARCH = `case=${CASE_ID}`;

test("I03 读取异常详情并按快照计算建议", async () => {
  const calls = installFetch((call) => {
    if (call.method === "GET" && call.path.startsWith("/api/v1/inventory/exceptions/")) {
      return { body: inventoryView() };
    }
    if (call.method === "POST" && call.path.endsWith("/recommendations")) {
      return { status: 201, body: recommendationView() };
    }
    return undefined;
  });
  await renderPage(<InventoryCasePage {...props(SEARCH)} />, "/I03");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("维生素C片 盒")));
  assert.match(calls[0]?.path ?? "", /^\/api\/v1\/inventory\/exceptions\//);
  assert.ok(screen.getByText("LOT-261005"));
  assert.ok(screen.getByText("24 盒"));
  assert.ok(screen.getByText("80 盒"));
  assert.ok(screen.getByText("WMS / ERP"));
  assert.ok(screen.getByText("计算处置建议"));
  fireEvent.click(screen.getByRole("button", { name: "计算建议" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path === `/api/v1/inventory/exceptions/${CASE_ID}/recommendations`,
      ),
    ),
  );
  const create = calls.find((call) => call.method === "POST");
  assert.equal(
    (create?.body as Record<string, unknown>).reason,
    "按当前库存快照计算",
  );
});

test("I03 已有建议时直接打开建议版本", async () => {
  const calls = installFetch(() => ({
    body: inventoryView({
      latest_recommendation_id: "58000000-0000-4000-8000-000000000248",
      status: "PendingApproval",
      status_label: "待审批",
      next_step: "查看审批",
    }),
  }));
  await renderPage(<InventoryCasePage {...props(SEARCH)} />, "/I03");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("button", { name: "查看处置建议" })),
  );
  assert.equal(
    calls.filter((call) => call.method === "POST").length,
    0,
  );
  const link = screen.getByRole("link", { name: "处置建议" });
  assert.match(link.getAttribute("href") ?? "", /recommendation=58000000/);
});

test("I03 计算失败显示服务端阻止条件", async () => {
  installFetch((call) => {
    if (call.method === "GET") return { body: inventoryView() };
    return {
      status: 409,
      body: errorEnvelope(
        "INVENTORY_SHORTAGE_RESOLVED",
        "当前库存已达到安全库存，不需要补货建议",
      ),
    };
  });
  await renderPage(<InventoryCasePage {...props(SEARCH)} />, "/I03");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() =>
    assert.ok(screen.getByRole("button", { name: "计算建议" })),
  );
  fireEvent.click(screen.getByRole("button", { name: "计算建议" }));
  await waitFor(() =>
    assert.ok(
      screen.getByText("当前库存已达到安全库存，不需要补货建议"),
    ),
  );
});
