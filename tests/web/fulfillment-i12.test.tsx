import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { FulfillmentReceiptPage } from "../../apps/web/src/features/fulfillment/FulfillmentReceiptPage";
import {
  fulfillmentPage,
  fulfillmentView,
  installFetch,
  props,
  renderPage,
} from "./fulfillment-harness.tsx";

test("I12 读取差异与撤销表单并提交差异申请", async () => {
  const calls = installFetch((call) => {
    if (call.path.startsWith("/api/v1/fulfillment/fulfillments?")) {
      return { body: fulfillmentPage([fulfillmentView()]) };
    }
    if (call.path === `/api/v1/fulfillment/fulfillments/${"43000000-0000-4000-8000-000000000001"}/differences`) {
      return { body: fulfillmentView(), status: 201 };
    }
    return undefined;
  });
  await renderPage(
    <FulfillmentReceiptPage {...props("fulfillment=DO-1107-0248")} />,
    "/I12",
  );
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "差异与撤销申请" })));
  assert.ok(screen.getByText("保存收货核对"));
  fireEvent.click(screen.getByRole("button", { name: "提交差异申请" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path.endsWith("/differences"),
      ),
    ),
  );
});

test("I12 缺少履约单号时显示错误状态", async () => {
  await renderPage(<FulfillmentReceiptPage {...props("")} />, "/I12");
  const { screen, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("缺少履约单号")));
});
