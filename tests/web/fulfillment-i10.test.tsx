import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { FulfillmentListPage } from "../../apps/web/src/features/fulfillment/FulfillmentListPage";
import {
  fulfillmentPage,
  fulfillmentView,
  installFetch,
  props,
  renderPage,
} from "./fulfillment-harness.tsx";

test("I10 读取履约记录列表并按状态筛选", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/fulfillments?")) {
      return { body: fulfillmentPage([fulfillmentView()], 1) };
    }
    return undefined;
  });
  await renderPage(<FulfillmentListPage {...props()} />, "/I10");
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "履约记录" })));
  assert.ok(
    calls.some((call) => call.path.startsWith("/api/v1/fulfillment/fulfillments?limit=8")),
  );
  assert.ok(screen.getByText("DO-1107-0248"));
  assert.ok(screen.getByText("维生素C片"));
  assert.ok(screen.getByText("广州天河体育西店"));
  assert.ok(screen.getAllByText("部分签收").length > 0);

  fireEvent.click(screen.getByRole("tab", { name: "部分签收" }));
  await waitFor(() =>
    assert.ok(
      calls.some((call) => call.path.includes("status=PartiallyReceived")),
    ),
  );
});

test("I10 无记录时显示空状态", async () => {
  installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/fulfillments?")) {
      return { body: fulfillmentPage([], 0) };
    }
    return undefined;
  });
  await renderPage(<FulfillmentListPage {...props()} />, "/I10");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("没有找到相关记录")));
});
